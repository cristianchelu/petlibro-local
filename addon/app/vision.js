// ── Granary 2 Vision (PLAF205) pet recognition, EXPERIMENTAL ──────────────
// The feeder recognises pets on its own camera; this app plays the cloud's part: it gives
// each linked pet a number and reference vectors and sends the feeder its pet list. A
// reference comes from a photo the feeder downloads and runs its own model on, or from a
// sighting the camera did not recognise, which the owner names here. See pet_vision.py.
let _visionTimer = null;
let _visionKey = "";

// Reply codes from the firmware (PET_PROFILE_SERVICE and EMBEDDING_RECALC_SERVICE).
const _VISION_SYNC_CODES = { 4000: "vision.code_4000", 4001: "vision.code_4001", 4002: "vision.code_4002", 4005: "vision.code_4005" };
const _VISION_LEARN_CODES = { "-1": "vision.code_m1", "-2": "vision.code_m2", "-3": "vision.code_m3" };

function _visionStatusText(v) {
  const s = v.status || {};
  const parts = [];
  if (v.in_sync && s.state === "ok") parts.push(t("vision.sync_ok"));
  else if (s.state === "sent") parts.push(t("vision.sync_sent", { n: s.count ?? 0 }));
  else if (s.state === "refused") parts.push(t("vision.sync_refused", { code: s.code ?? "?" }) +
    (_VISION_SYNC_CODES[s.code] ? ` ${t(_VISION_SYNC_CODES[s.code])}` : ""));
  else if (s.state === "send_failed") parts.push(t("vision.sync_failed"));
  else if (!v.in_sync) parts.push(t("vision.sync_pending"));
  const pet = (v.pets || []).find(p => p.id === s.learn_pet);
  const name = escHtml(pet?.name || t("pet.unnamed"));
  if (s.learn === "ok") parts.push(t("vision.learn_ok", { name }));
  else if (s.learn === "failed") parts.push(t("vision.learn_failed", { name }));
  else if (s.learn === "timeout") parts.push(t("vision.learn_timeout", { name }));
  else if (s.learn === "refused") parts.push(t("vision.learn_refused", { code: s.learn_code ?? "?" }) +
    (_VISION_LEARN_CODES[s.learn_code] ? ` ${t(_VISION_LEARN_CODES[s.learn_code])}` : ""));
  return parts.join(" ");
}

function _visionInner(device) {
  const v = device.vision || {};
  const pets = v.pets || [];
  if (!pets.length) {
    return `<div class="form-hint">${t("vision.no_pets")}</div>`;
  }
  const petRows = pets.map(p => `
    <div class="toggle-row" style="gap:8px;flex-wrap:wrap">
      <span class="toggle-label" style="flex:1;min-width:120px">${escHtml(p.name || t("pet.unnamed"))}
        <span style="color:var(--pl-subtext);font-size:12px;display:block">
          ${p.learning ? t("vision.learning") : t("vision.refs", { n: p.refs })}${p.on_feeder ? "" : p.refs ? ` · ${t("vision.not_sent")}` : ""}
        </span>
      </span>
      <button class="btn-secondary vision-photo" data-pet="${escHtml(p.id)}" ${p.learning ? "disabled" : ""} style="padding:6px 10px">${t("vision.add_photo")}</button>
      ${p.refs ? `<button class="btn-secondary vision-clear" data-pet="${escHtml(p.id)}" style="padding:6px 10px">${t("vision.clear")}</button>` : ""}
    </div>`).join("");
  const options = pets.map(p => `<option value="${escHtml(p.id)}">${escHtml(p.name || t("pet.unnamed"))}</option>`).join("");
  const unknown = (v.unknown || []).map(u => `
    <div class="toggle-row" style="gap:8px;flex-wrap:wrap">
      <span class="toggle-label" style="flex:1;min-width:120px">${escHtml(fmtTime(u.ts * 1000))}
        <span style="color:var(--pl-subtext);font-size:12px">${escHtml(u.type || "")}${u.det != null ? ` · ${t("vision.score", { n: escHtml(u.det) })}` : ""}</span>
      </span>
      <select class="form-input vision-who" data-key="${escHtml(u.key)}" style="width:auto">${options}</select>
      <button class="btn-secondary vision-assign" data-key="${escHtml(u.key)}" style="padding:6px 10px">${t("vision.assign")}</button>
    </div>`).join("");
  const b = v.benefits;
  const benefitsState = !b ? t("vision.benefits_unknown")
    : b.image_on ? t("vision.benefits_on", { n: b.images_counted ?? 0 }) : t("vision.benefits_off");
  return `
    <div class="toggle-list">
      <div class="toggle-row">
        <span class="toggle-label">${t("vision.benefits")}
          <span style="color:var(--pl-subtext);font-size:12px;display:block">${benefitsState}</span>
        </span>
        <button class="toggle-switch ${v.benefits_wanted ? "sw-on" : "sw-off"}" id="vision-benefits"></button>
      </div>
    </div>
    <div class="form-hint" style="margin:4px 0 10px">${t("vision.benefits_hint")}</div>
    <div class="toggle-list">${petRows}</div>
    <div style="display:flex;align-items:center;gap:8px;margin-top:8px;flex-wrap:wrap">
      <span id="vision-status" style="flex:1;font-size:13px;color:var(--pl-subtext);min-width:160px">${_visionStatusText(v)}</span>
      <button class="btn-secondary" id="vision-sync" style="padding:6px 10px">${t("vision.sync")}</button>
    </div>
    ${unknown ? `<div style="font-size:13px;color:var(--pl-subtext);margin:12px 0 4px">${t("vision.unknown_heading")}</div>
    <div class="toggle-list">${unknown}</div>` : ""}
    <div class="form-hint" style="margin-top:8px">${t("vision.hint")}</div>
    <input type="file" id="vision-file" accept="image/*" style="display:none">`;
}

function buildVisionSection(device) {
  _visionKey = JSON.stringify(device.vision || {});
  return `<div style="margin-top:16px">
    <div class="tab-section-heading">${t("vision.heading")}</div>
    <div id="vision-section">${_visionInner(device)}</div>
  </div>`;
}

async function _visionRefresh(serial, force) {
  const el = document.getElementById("vision-section");
  if (!el) { clearInterval(_visionTimer); _visionTimer = null; return; }
  try {
    const list = await api("GET", "/api/devices");
    const fresh = list.find(x => x.serial === serial);
    if (!fresh) return;
    _patchDevice(serial, fresh);
    if (typeof _plaf205Refresh === "function") _plaf205Refresh(fresh);
    const key = JSON.stringify(fresh.vision || {});
    if (!force && key === _visionKey) return;
    // Not while the owner is picking a pet for a sighting.
    if (!force && document.activeElement?.classList?.contains("vision-who")) return;
    _visionKey = key;
    el.innerHTML = _visionInner(fresh);
    _wireVisionButtons(fresh);
  } catch {}
}

// The feeder decodes a JPEG, so the photo is turned into one here, at most 1280 px on its
// long side. The crop sent is the whole photo: one pet, filling most of the picture.
async function _visionJpeg(file) {
  const img = await createImageBitmap(file);
  const scale = Math.min(1, 1280 / Math.max(img.width, img.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(img.width * scale);
  canvas.height = Math.round(img.height * scale);
  canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
  return await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.9));
}

function _wireVisionButtons(d) {
  const serial = d.serial;
  const send = async body => {
    try {
      await api("POST", `/api/devices/${serial}/command`, body);
      setTimeout(() => _visionRefresh(serial, true), 600);
      return true;
    } catch (e) {
      showToast(String(e.message || e).replace(/^\d+\s*/, ""), 5000);
      return false;
    }
  };
  const fileEl = document.getElementById("vision-file");
  let petForPhoto = null;
  document.querySelectorAll(".vision-photo").forEach(btn => {
    btn.onclick = () => { petForPhoto = btn.dataset.pet; fileEl.value = ""; fileEl.click(); };
  });
  if (fileEl) fileEl.onchange = async () => {
    const file = fileEl.files?.[0];
    if (!file || !petForPhoto) return;
    try {
      const jpeg = await _visionJpeg(file);
      const form = new FormData();
      form.append("pet_id", petForPhoto);
      form.append("image", jpeg, "pet.jpg");
      const r = await fetch(`${BASE}/api/devices/${serial}/vision-photo`, { method: "POST", body: form });
      if (!r.ok) throw new Error(await r.text());
      showToast(t("vision.photo_sent"), 4000);
    } catch (e) {
      showToast(String(e.message || e), 6000);
    }
    _visionRefresh(serial, true);
  };
  document.querySelectorAll(".vision-clear").forEach(btn => {
    btn.onclick = async () => {
      const pet = (d.vision?.pets || []).find(p => p.id === btn.dataset.pet);
      if (!await plConfirm({ title: t("vision.clear"), message: t("vision.clear_confirm", { name: pet?.name || "" }),
                             confirmText: t("vision.clear"), cancelText: t("common.cancel") })) return;
      send({ _vision_clear: btn.dataset.pet });
    };
  });
  document.querySelectorAll(".vision-assign").forEach(btn => {
    btn.onclick = () => {
      const sel = document.querySelector(`.vision-who[data-key="${CSS.escape(btn.dataset.key)}"]`);
      if (sel) send({ _vision_assign: { key: btn.dataset.key, pet_id: sel.value } });
    };
  });
  const benefits = document.getElementById("vision-benefits");
  if (benefits) benefits.onclick = () => send({ _vision_benefits: !d.vision?.benefits_wanted });
  const sync = document.getElementById("vision-sync");
  if (sync) sync.onclick = async () => { if (await send({ _vision_sync: true })) showToast(t("vision.sync_started")); };
}

function wireVisionSection(d) {
  if (_visionTimer) clearInterval(_visionTimer);
  _visionTimer = setInterval(() => _visionRefresh(d.serial), 4000);
  _wireVisionButtons(d);
}
