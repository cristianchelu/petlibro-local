"""Pet recognition on the Granary 2 Vision (PLAF205) -- EXPERIMENTAL.

Everything here was read from the feeder's firmware (af205.bin), not seen on the wire.
The feeder runs its own detection (YOLO) and identity (OSNet) models; the cloud's part
is only to tell it who is who. That part is played here:

- PET_PROFILE_SERVICE (cloud -> feeder) carries {"pets": [{"id", "name", "embeddings"}]}.
  It REPLACES the feeder's whole pet table. At most 11 pets, ids are numbers above 0
  with a non-empty name, at most 20 reference vectors per pet, 512 floats each (the
  firmware does not check the length, so only exact 512-float vectors are ever sent).
- EMBEDDING_RECALC_SERVICE (cloud -> feeder) carries {"photos": [{cropId, fullId,
  fullUrl, coordinate, recModelVersion "3.8.0", petId}]}. The feeder downloads fullUrl,
  crops it to coordinate, runs its own model on the crop and answers with
  EMBEDDING_RECALC_RESULT_EVENT (cropId, fullId, petId, the version, and the 512-float
  embedding when it worked).
- PET_RECOGNITION_EVENTS (feeder -> cloud) lists the pets it detected, each with a crop
  id, petId (left out for a pet it does not know), type, detScore, reidScore,
  coordinate and the embedding it computed, plus fullId, imageType, isRecording and
  enableFillLight. The full image itself goes to S3, which does not exist here.

What this module keeps, in its own file because the vectors are large: a number for
each pet (the feeder's pet id), the reference vectors per pet, recent sightings of pets
the feeder did not know (with their vectors, so the owner can say who it was), a hash of
what each feeder was last sent and acknowledged, and each feeder's own camera id (from
DEVICE_START_EVENT, sent back in the BINDING reply; kept out of the device settings so
the API never shows or changes it).

From a second read of the firmware: recognition, matching and the profile sync run without
Petlibro's subscription, but the feeder only POSTS PET_RECOGNITION_EVENTS while its image
"benefits" flag is on (off by default, set by DEVICE_BENEFITS_EVENT, see
devices.vision_set_benefits) and it has an S3 credential. fullUrl may be plain http (libcurl, no scheme check, 15 s connect, 60 s total,
HTTP errors fail). Neither event expects a reply.
"""
import hashlib
import json
import logging
import math
import os
import time

_LOGGER = logging.getLogger(__name__)

DATA_FILE = "/data/pet_vision.json"
VECTOR_LEN = 512
MAX_PETS = 11            # per profile sync (firmware limit)
# The firmware takes up to 20 vectors per pet, but the whole table travels in one message
# that the feeder parses in full in RAM (no chunking is possible: every sync replaces the
# table), so at most 10 are kept: a full list is then about 0.5 MB instead of 1.1 MB.
MAX_REFS = 10
MAX_UNKNOWN = 20         # unknown sightings kept per feeder
UNKNOWN_MERGE_SECS = 60  # sightings closer together than this are one sighting
MODEL_VERSION = "3.8.0"

_data: dict | None = None


def _load() -> dict:
    global _data
    if _data is None:
        try:
            with open(DATA_FILE) as f:
                _data = json.load(f)
            if not isinstance(_data, dict):
                raise ValueError("not an object")
        except FileNotFoundError:
            _data = {}
        except Exception:
            _LOGGER.exception("Could not read %s, starting empty", DATA_FILE)
            _data = {}
        for key in ("ids", "refs", "unknown", "synced", "camera_ids"):
            if not isinstance(_data.get(key), dict):
                _data[key] = {}
    return _data


def _save() -> None:
    data = _load()
    tmp = DATA_FILE + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, DATA_FILE)
    except Exception:
        _LOGGER.exception("Could not save %s", DATA_FILE)


def clean_vector(vec) -> list | None:
    """The vector as 512 finite floats (rounded to 5 decimals, to keep messages and the file smaller),
    or None if it isn't exactly that."""
    if not isinstance(vec, list) or len(vec) != VECTOR_LEN:
        return None
    out = []
    for x in vec:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
            return None
        out.append(round(float(x), 5))
    return out


# ── Pet numbers ────────────────────────────────────────────────────────────

def vision_id(pet_id: str, create: bool = False) -> int | None:
    """The number the feeder knows this pet by. Numbers are never reused."""
    ids = _load()["ids"]
    if pet_id in ids:
        return ids[pet_id]
    if not create:
        return None
    n = max(ids.values(), default=0) + 1
    ids[pet_id] = n
    _save()
    return n


def pet_for_vision_id(n) -> str | None:
    if isinstance(n, str) and n.isdigit():
        n = int(n)
    for pet_id, num in _load()["ids"].items():
        if num == n:
            return pet_id
    return None


# ── Reference vectors ──────────────────────────────────────────────────────

def ref_count(pet_id: str) -> int:
    return len(_load()["refs"].get(pet_id, []))


def add_ref(pet_id: str, vec, source: str) -> bool:
    """Adds a reference vector for the pet, dropping the oldest past MAX_REFS."""
    clean = clean_vector(vec)
    if clean is None:
        return False
    vision_id(pet_id, create=True)
    refs = _load()["refs"].setdefault(pet_id, [])
    refs.append({"ts": int(time.time()), "source": source, "v": clean})
    del refs[:-MAX_REFS]
    _save()
    return True


def clear_refs(pet_id: str) -> int:
    n = len(_load()["refs"].pop(pet_id, []))
    if n:
        _save()
    return n


# ── Profile sync ───────────────────────────────────────────────────────────

def profile_pets(pets: list[tuple[str, str]]) -> list[dict]:
    """PET_PROFILE_SERVICE "pets" for the given (pet_id, name) pairs: only pets with a
    name and at least one reference vector, lowest numbers first, at most MAX_PETS."""
    refs = _load()["refs"]
    out = []
    for pet_id, name in pets:
        name = (name or "").strip()
        n = vision_id(pet_id)
        if not name or n is None or not refs.get(pet_id):
            continue
        out.append({"id": n, "name": name[:32], "embeddings": [r["v"] for r in refs[pet_id][-MAX_REFS:]]})
    out.sort(key=lambda p: p["id"])
    return out[:MAX_PETS]


def profile_hash(pets: list[dict]) -> str:
    return hashlib.sha256(json.dumps(pets, separators=(",", ":")).encode()).hexdigest()[:16]


def synced_hash(serial: str) -> str | None:
    return _load()["synced"].get(serial)


def set_synced(serial: str, digest: str) -> None:
    _load()["synced"][serial] = digest
    _save()


def forget_device(serial: str) -> None:
    data = _load()
    dropped = [data[k].pop(serial, None) for k in ("synced", "unknown", "camera_ids")]
    if any(d is not None for d in dropped):
        _save()


# ── The feeder's camera id ─────────────────────────────────────────────────

def remember_camera_id(serial: str, camera_id) -> None:
    if not isinstance(camera_id, str) or not camera_id.strip() or len(camera_id) > 63:
        return
    ids = _load()["camera_ids"]
    if ids.get(serial) != camera_id:
        ids[serial] = camera_id
        _save()


def camera_id(serial: str) -> str | None:
    return _load()["camera_ids"].get(serial)


# ── Sightings of pets the feeder did not know ──────────────────────────────

def record_unknown(serial: str, item: dict, now: float | None = None) -> bool:
    """Keeps an unrecognised detection, with its vector, so the owner can say who it was.
    Detections within UNKNOWN_MERGE_SECS of the last one are one sighting: the one with
    the higher detection score is kept."""
    vec = clean_vector(item.get("embedding"))
    if vec is None:
        return False
    now = time.time() if now is None else now
    entry = {
        "key": f"{int(now * 1000)}",
        "ts": int(now),
        "type": str(item.get("type") or "")[:16],
        "det": item.get("detScore") if isinstance(item.get("detScore"), (int, float)) else None,
        "reid": item.get("reidScore") if isinstance(item.get("reidScore"), (int, float)) else None,
        "feeder_pet_id": item.get("petId"),
        "v": vec,
    }
    sightings = _load()["unknown"].setdefault(serial, [])
    if sightings and now - sightings[-1]["ts"] < UNKNOWN_MERGE_SECS:
        if (entry["det"] or 0) <= (sightings[-1].get("det") or 0):
            return False
        entry["key"] = sightings[-1]["key"]
        sightings[-1] = entry
    else:
        sightings.append(entry)
        del sightings[:-MAX_UNKNOWN]
    _save()
    return True


def take_unknown(serial: str, key: str) -> list | None:
    """Removes a sighting and returns its vector."""
    sightings = _load()["unknown"].get(serial, [])
    for i, s in enumerate(sightings):
        if s.get("key") == key:
            sightings.pop(i)
            _save()
            return s.get("v")
    return None


def unknown_sightings(serial: str) -> list[dict]:
    """Newest first, without the vectors."""
    return [{k: v for k, v in s.items() if k != "v"} for s in reversed(_load()["unknown"].get(serial, []))]
