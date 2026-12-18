// ── Granary 2 Vision (PLAF205): actions and camera settings, EXPERIMENTAL ───
// Commands read from the feeder's firmware, never captured: play the meal call, zero a
// bowl scale, reboot, and a few camera settings. See devices.plaf205_action and
// devices.plaf205_set_camera. Refreshed by vision.js's timer (_plaf205Refresh).
let _plaf205Key = "";

const _P205_ACTION_KEYS = { meal_call: "p205.meal_call", zero_scale: "p205.zero_scale", reboot: "p205.reboot" };
const _P205_BOWL_KEYS = { SINGLE: "", LEFT: "overview.bowl_left", RIGHT: "overview.bowl_right" };

function _plaf205Dual(device) {
  return isPlaf205Dual(device);
}

function _plaf205LastText(last) {
  if (!last) return "";
  let what = t(_P205_ACTION_KEYS[last.action] || "p205.reboot");
  if (last.bowl && _P205_BOWL_KEYS[last.bowl]) what += ` (${t(_P205_BOWL_KEYS[last.bowl])})`;
  const when = fmtTime(last.ts * 1000);
  if (last.state === "ok") return t("p205.last_ok", { what, when });
  if (last.state === "failed") return t("p205.last_failed", { what, when, code: last.code ?? "?" });
  return t("p205.last_sent", { what, when });
}

// Food in the bowl(s) and portions left, as the feeder last reported them.
function _plaf205Readings(p) {
  const g = p.grams || {}, f = p.feedable || {};
  const pick = (obj, fmt) => p.dual
    ? (obj.left != null || obj.right != null
      ? `${t("overview.bowl_left")} ${obj.left != null ? fmt(obj.left) : "—"} · ${t("overview.bowl_right")} ${obj.right != null ? fmt(obj.right) : "—"}`
      : null)
    : (obj.single != null ? fmt(obj.single) : null);
  const grams = pick(g, n => `${Math.round(n)} g`);
  const left = pick(f, n => String(n));
  const modes = ["SINGLE_BOWL", "DOUBLE_BOWL", "SPECIAL_PET_SINGLE_BOWL", "NO_BOWL"];
  const mode = !p.bowl_mode ? null : modes.includes(p.bowl_mode) ? t(`p205.bowl_mode_${p.bowl_mode.toLowerCase()}`) : p.bowl_mode;
  const rows = [[t("p205.in_bowl"), grams], [t("p205.portions_left"), left], [t("p205.bowl_type"), mode]]
    .filter(([, v]) => v);
  if (!rows.length) return `<div class="form-hint" style="margin-bottom:10px">${t("p205.no_readings")}</div>`;
  return `<div class="toggle-list" style="margin-bottom:10px">${rows.map(([k, v]) => `<div class="toggle-row">
      <span class="toggle-label">${k}</span><span style="font-size:14px">${escHtml(v)}</span></div>`).join("")}</div>`;
}

function _plaf205Inner(device) {
  const p = device.plaf205 || {};
  const cam = p.camera || {};
  const toggle = (key, label) => {
    const known = typeof cam[key] === "boolean";
    return `<div class="toggle-row">
      <span class="toggle-label">${label}${known ? "" : `<span style="color:var(--pl-subtext);font-size:12px;display:block">${t("p205.not_reported")}</span>`}</span>
      <button class="toggle-switch ${cam[key] ? "sw-on" : "sw-off"} p205-toggle" data-key="${key}" ${known ? "" : "disabled"}></button>
    </div>`;
  };
  const select = (key, label, choices) => `<div class="toggle-row">
      <span class="toggle-label">${label}</span>
      <select class="form-input p205-select" data-key="${key}" style="width:auto" ${cam[key] == null ? "disabled" : ""}>
        ${cam[key] == null ? `<option value="">${t("p205.not_reported")}</option>`
          : choices.some(([v]) => v === cam[key]) ? "" : `<option value="" selected>${escHtml(cam[key])}</option>`}
        ${choices.map(([v, k]) => `<option value="${v}"${cam[key] === v ? " selected" : ""}>${t(k)}</option>`).join("")}
      </select>
    </div>`;
  const zero = _plaf205Dual(device)
    ? `<button class="btn-secondary p205-zero" data-bowl="LEFT" style="flex:1">${t("p205.zero_scale")} · ${t("overview.bowl_left")}</button>
       <button class="btn-secondary p205-zero" data-bowl="RIGHT" style="flex:1">${t("p205.zero_scale")} · ${t("overview.bowl_right")}</button>`
    : `<button class="btn-secondary p205-zero" data-bowl="SINGLE" style="flex:1">${t("p205.zero_scale")}</button>`;
  return `
    ${_plaf205Readings(p)}
    <div style="display:flex;gap:8px;flex-wrap:wrap">
      <button class="btn-secondary" id="p205-meal-call" style="flex:1">${t("p205.meal_call")}</button>
      <button class="btn-secondary" id="p205-reboot" style="flex:1">${t("p205.reboot")}</button>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">${zero}</div>
    <div id="p205-last" style="font-size:13px;color:var(--pl-subtext);margin-top:6px">${escHtml(_plaf205LastText(p.last_action))}</div>
    <div class="toggle-list" style="margin-top:10px">
      ${toggle("cameraSwitch", t("p205.camera"))}
      ${toggle("petDetectionSwitch", t("p205.pet_detection"))}
      ${toggle("enableReverseCamera", t("p205.flip"))}
      ${select("resolution", t("p205.resolution"), [["P1080", "p205.res_1080"], ["P720", "p205.res_720"]])}
      ${select("nightVisionMode", t("p205.night_vision"), [["AUTO_FULL_COLOR", "p205.nv_auto_color"],
        ["AUTO_BLACK_WHITE", "p205.nv_auto_bw"], ["MANUAL_BLACK_WHITE", "p205.nv_bw"]])}
    </div>
    <div class="form-hint" style="margin-top:8px">${t("p205.hint")}</div>`;
}

function buildPlaf205Section(device) {
  _plaf205Key = JSON.stringify(device.plaf205 || {});
  return `<div style="margin-top:16px">
    <div class="tab-section-heading">${t("p205.heading")}</div>
    <div id="p205-section">${_plaf205Inner(device)}</div>
  </div>`;
}

// Called by vision.js's refresh with the device's latest state.
function _plaf205Refresh(fresh, force) {
  const el = document.getElementById("p205-section");
  if (!el) return;
  const key = JSON.stringify(fresh.plaf205 || {});
  if (!force && key === _plaf205Key) return;
  if (!force && document.activeElement?.classList?.contains("p205-select")) return;
  _plaf205Key = key;
  el.innerHTML = _plaf205Inner(fresh);
  wirePlaf205Section(fresh);
}

async function _plaf205Reload(serial) {
  try {
    const list = await api("GET", "/api/devices");
    const fresh = list.find(x => x.serial === serial);
    if (fresh) { _patchDevice(serial, fresh); _plaf205Refresh(fresh, true); }
  } catch {}
}

function wirePlaf205Section(d) {
  const serial = d.serial;
  const send = async body => {
    try {
      await api("POST", `/api/devices/${serial}/command`, body);
      setTimeout(() => _plaf205Reload(serial), 600);
      return true;
    } catch (e) {
      showToast(String(e.message || e).replace(/^\d+\s*/, ""), 5000);
      _plaf205Reload(serial);
      return false;
    }
  };
  const meal = document.getElementById("p205-meal-call");
  if (meal) meal.onclick = () => send({ _plaf205_action: { action: "meal_call" } });
  document.querySelectorAll(".p205-zero").forEach(btn => {
    btn.onclick = async () => {
      if (!await plConfirm({ title: t("p205.zero_scale"), message: t("p205.zero_confirm"),
                             confirmText: t("p205.zero_scale"), cancelText: t("common.cancel") })) return;
      send({ _plaf205_action: { action: "zero_scale", bowl: btn.dataset.bowl } });
    };
  });
  const reboot = document.getElementById("p205-reboot");
  if (reboot) reboot.onclick = async () => {
    if (!await plConfirm({ title: t("p205.reboot"), message: t("p205.reboot_confirm"),
                           confirmText: t("p205.reboot"), cancelText: t("common.cancel"), danger: true })) return;
    send({ _plaf205_action: { action: "reboot" } });
  };
  document.querySelectorAll(".p205-toggle").forEach(btn => {
    btn.onclick = () => {
      const on = !btn.classList.contains("sw-on");
      btn.classList.toggle("sw-on", on);
      btn.classList.toggle("sw-off", !on);
      send({ _plaf205_camera: { [btn.dataset.key]: on } });
    };
  });
  document.querySelectorAll(".p205-select").forEach(sel => {
    sel.onchange = () => { if (sel.value) send({ _plaf205_camera: { [sel.dataset.key]: sel.value } }); };
  });
}
