#!/usr/bin/env python3
"""Play the DEVICE side of a PetLibro session against your own broker, so Petlibro Local can be tested
without the real feeder (and without risking a real feed).

Two modes:

  * With --proxy-log (a tools/mqtt_proxy.py log): replays the messages a real device sent, keeping their
    timing. The serial and the model in the topics are rewritten to --serial / --model.
  * Without --proxy-log: plays a small made-up Granary-style session (boot, NTP request, attributes,
    heartbeat, plan request) for the given serial and model.

While it runs it prints everything Petlibro Local sends to the device (the `.../sub` topics) and, with
--simulate-feeder, answers a Feed Now (MANUAL_FEEDING_SERVICE) with an acknowledgement and a finished
GRAIN_OUTPUT_EVENT like a Granary does.

Examples (broker and app running, device login already added to the broker, device added in the app):

    python3 tools/replay_capture.py --serial AF01TEST00001 --model PLAF108 --user USER --password PASS
    python3 tools/replay_capture.py --proxy-log mqtt_proxy_*.log --serial AF01TEST00001 --user USER --password PASS

This talks to the broker you point it at, never to the PetLibro cloud. Requires Python 3.9+ and aiomqtt
(`pip install aiomqtt`, the version the app itself uses is pinned in addon/Dockerfile).
"""
import argparse
import asyncio
import json
import math
import random
import re
import time
import urllib.request
import uuid

_TOPIC = re.compile(r"^dl/([^/]+)/([^/]+)/device/([^/]+)/(post|sub)$")


SIM_CAMERA_ID = "00000000-0000-4000-8000-000000000205"
# The camera fields the PLAF205 reports (DL_MQTT_POST_packCameraInfoAttr), factory-like values.
SIM_CAMERA = {"cameraSwitch": True, "enableCamera": True, "cameraAgingType": 1, "petDetectionSwitch": True,
              "resolution": "P1080", "nightVisionMode": "AUTO_FULL_COLOR", "nightVisionSensitivity": "MEDIUM",
              "enableReverseCamera": False, "enableMotionTracking": False, "videoWatermarkSwitch": True,
              "enableFillLight": False, "enableAudioRecording": True, "fillLightBrightness": 50}


def _now_ms():
    return int(time.time() * 1000)


def _built_in(model):
    ts = _now_ms()
    # Camera feeders send BINDING on system/post first and wait for the reply (reported for
    # PLAF203 firmware 3.1.49+; the PLAF205 firmware has the same handler).
    binding = [(0.0, "system", {"cmd": "BINDING", "ts": ts, "msgId": uuid.uuid4().hex})] \
        if model in ("PLAF203", "PLAF205") else []
    start = {"cmd": "DEVICE_START_EVENT", "ts": ts, "msgId": uuid.uuid4().hex, "success": True,
             "pid": model, "hardwareVersion": "1.0.0", "softwareVersion": "1.0.0"}
    attrs = {"cmd": "ATTR_PUSH_EVENT", "ts": ts, "surplusGrain": True, "grainOutletState": True,
             "electricQuantity": 100, "powerType": 3, "volume": 40}
    extra = []
    if model == "PLAF205":
        # The PLAF205's own BINDING (reportUserId) carries no cameraId; its start event does
        # (spec §14.1). Here the start event comes first, so the app knows the id when the
        # BINDING arrives; on a real feeder the order is not known.
        binding = [(0.2, "system", {"cmd": "BINDING", "ts": ts, "msgId": uuid.uuid4().hex, "memberId": "0",
                                    "pid": model, "mac": "00:00:00:00:00:00", "hardwareVersion": "1.0.0",
                                    "softwareVersion": "1.1.39", "barcode": "SIM", "bowlMode": "DOUBLE_BOWL"})]
        start.update(cameraId=SIM_CAMERA_ID, mac="00:00:00:00:00:00", softwareVersion="1.1.39",
                     restartReason="powerCycle")
        attrs.update(SIM_CAMERA)
        # Bowl reports (spec §14.3): fitted bowl, grams per bowl, portions it can still feed
        extra = [
            (2.5, "event", {"cmd": "ATTR_PUSH_EVENT", "ts": ts, "barcode": "SIM", "bowlMode": "DOUBLE_BOWL"}),
            (3.0, "event", {"cmd": "ATTR_PUSH_EVENT", "ts": ts, "leftRemainingGrain": 12, "rightRemainingGrain": 31}),
            (3.5, "event", {"cmd": "ATTR_PUSH_EVENT", "ts": ts, "maxFeedable": 40, "leftMaxFeedable": 20,
                            "rightMaxFeedable": 20}),
            (4.0, "event", {"cmd": "ERROR_EVENT", "ts": ts, "errorCode": 1001, "triggerTime": ts,
                            "isRecovery": False, "firmwareVersion": "1.1.39"}),
            (4.5, "event", {"cmd": "MOTOR_CURRENT_EVENT", "ts": ts, "motorType": 378, "operation": "FEED_LEFT",
                            "movementId": 1, "durationMs": 3000, "peakCurrentMa": 900, "avgCurrentMa": 600,
                            "result": "STALL", "currentSamples": [500, 900]}),
            (5.0, "event", {"cmd": "MOTOR_CURRENT_EVENT", "ts": ts, "motorType": 378, "operation": "FEED_RIGHT",
                            "movementId": 2, "durationMs": 900, "peakCurrentMa": 300, "avgCurrentMa": 200,
                            "result": "SUCCESS", "currentSamples": [200, 300]}),
            (5.5, "event", {"cmd": "ERROR_EVENT", "ts": ts, "errorCode": 1001, "triggerTime": ts,
                            "isRecovery": True, "firmwareVersion": "1.1.39"}),
        ]
        return [(0.0, "system", start)] + binding + [
            (0.5, "ntp", {"cmd": "NTP", "ts": ts}),
            (1.0, "event", attrs),
            (1.5, "heart", {"cmd": "HEARTBEAT", "count": 1, "rssi": -50, "wifiType": 1, "ts": ts}),
            (2.0, "event", {"cmd": "GET_FEEDING_PLAN_EVENT", "ts": ts, "msgId": uuid.uuid4().hex}),
        ] + extra
    return binding + [
        (0.0, "event", start),
        (0.5, "ntp", {"cmd": "NTP", "ts": ts}),
        (1.0, "event", attrs),
        (1.5, "heart", {"cmd": "HEARTBEAT", "count": 1, "rssi": -50, "wifiType": 1, "ts": ts}),
        (2.0, "event", {"cmd": "GET_FEEDING_PLAN_EVENT", "ts": ts, "msgId": uuid.uuid4().hex}),
    ]


def _fake_embedding(seed):
    """A made-up 512-float unit vector (PLAF205 pet recognition), the same for the same seed."""
    rnd = random.Random(seed)
    v = [rnd.uniform(-1, 1) for _ in range(512)]
    norm = math.sqrt(sum(x * x for x in v))
    return [round(x / norm, 6) for x in v]


def _download_ok(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status == 200 and r.read(3) == b"\xff\xd8\xff"
    except Exception as exc:
        print("DEVICE -> could not download %s: %s" % (url, exc))
        return False


def _rewrite(messages, serial, model):
    """messages: [(seconds, topic, payload)] of what the device sent. Returns the steps to replay."""
    out, orig_serial, orig_model, t0 = [], None, None, None
    for ts, topic, payload in messages:
        m = _TOPIC.match(topic)
        if not m or m.group(4) != "post":
            continue
        orig_model, orig_serial = orig_model or m.group(1), orig_serial or m.group(2)
        t0 = t0 if t0 is not None else ts
        new_topic = "dl/%s/%s/device/%s/post" % (model or m.group(1), serial, m.group(3))
        out.append((ts - t0, new_topic, payload.replace(orig_serial, serial)))
    return out, orig_serial, orig_model


_PROXY_HEADER = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\] device->cloud\s+(dl/\S+)\s*$")
_PROXY_ANY = re.compile(r"^\[\d\d:\d\d:\d\d\] ")


def _from_proxy_log(path, serial, model):
    """Read a tools/mqtt_proxy.py log: a `[HH:MM:SS] device->cloud <topic>` line, then the JSON body."""
    messages, topic, secs, body = [], None, 0, []

    def flush():
        if topic and body:
            try:
                payload = json.dumps(json.loads("\n".join(body)))
            except ValueError:
                return
            messages.append((secs, topic, payload))

    day, last = 0, None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            m = _PROXY_HEADER.match(line)
            if m or _PROXY_ANY.match(line):
                flush()
                topic, body = None, []
                if m:
                    secs = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
                    if last is not None and secs + day < last:
                        day += 86400
                    secs += day
                    last = secs
                    topic = m.group(4)
            elif topic is not None and line.strip():
                body.append(line)
    flush()
    return _rewrite(messages, serial, model)


async def run(args):
    import aiomqtt

    model, serial = args.model, args.serial
    source = args.proxy_log
    if source:
        steps, orig_serial, orig_model = _from_proxy_log(source, serial, model)
        model = model or orig_model
        if not steps:
            raise SystemExit("no device->broker publishes found in " + source)
        print("replaying %d messages from %s (model %s)" % (len(steps), source, model))
    else:
        model = model or "PLAF108"
        steps = [(dt, "dl/%s/%s/device/%s/post" % (model, serial, chan), json.dumps(body))
                 for dt, chan, body in _built_in(model)]

    async with aiomqtt.Client(args.host, args.port, username=args.user, password=args.password,
                              identifier=serial) as client:
        await client.subscribe("dl/%s/%s/device/+/sub" % (model, serial), qos=1)
        print("connected as %s, listening on dl/%s/%s/device/+/sub" % (serial, model, serial))

        async def publish():
            last = 0.0
            for dt, topic, payload in steps:
                wait = min((dt - last) / args.speed if args.speed > 0 else 0, 10)
                last = dt
                if wait > 0:
                    await asyncio.sleep(wait)
                await client.publish(topic, payload, qos=1)
                print("DEVICE -> %s  %s" % (topic.split("/device/")[-1], payload[:300]))
            await asyncio.sleep(args.listen)

        known_pets = []   # ids from the last PET_PROFILE_SERVICE (PLAF205)
        benefits = {"key": "", "windows": [], "images": 0}   # PLAF205 benefits, factory state

        def image_on():
            w = benefits["windows"][0] if benefits["windows"] else {}
            return bool(w.get("start")) and (w.get("imagesLimit") or 0) > benefits["images"]

        async def report_benefits():
            base = "dl/%s/%s/device/" % (model, serial)
            body = {"cmd": "DEVICE_BENEFITS_EVENT", "ts": _now_ms(), "msgId": uuid.uuid4().hex,
                    "currentImageUploadsCnt": benefits["images"], "currentVideoUploadsCnt": 0, "benefitsType": benefits.get("type", ""),
                    "timeWindows": [dict(w, isAllDay=1 if w.get("isAllDay") else 0) for w in benefits["windows"] if w.get("start")]}
            await client.publish(base + "event/post", json.dumps(body), qos=1)

        async def benefits_loop():
            # Like the feeder: on connect, then every 10 s while it has no time window.
            await report_benefits()
            while True:
                await asyncio.sleep(10)
                if not (benefits["windows"] and benefits["windows"][0].get("start")):
                    await report_benefits()

        async def eat():
            # PLAF205 with image benefits on: a meal of the first known pet every --eat-every seconds.
            base = "dl/%s/%s/device/" % (model, serial)
            while True:
                await asyncio.sleep(args.eat_every)
                if not image_on():
                    print("DEVICE -> a pet ate, but image benefits are off: nothing reported")
                    continue
                session, pet = uuid.uuid4().hex[:8], (known_pets[0] if known_pets else None)
                for kind in ("start_eating", "end_eating"):
                    benefits["images"] += 1
                    item = {"id": "%d_1.jpg" % _now_ms(), "position": "left", "type": kind}
                    if pet:
                        item["petId"] = pet
                    body = {"cmd": "PET_EATING_RECOGNITION_EVENTS", "ts": _now_ms(), "msgId": uuid.uuid4().hex,
                            "sessionId": session, "bowlMode": 1, "pets": [item], "fullId": "%d_full.jpg" % _now_ms()}
                    await client.publish(base + "event/post", json.dumps(body), qos=1)
                    print("DEVICE -> %s (pet %s, session %s)" % (kind, pet, session))
                    if kind == "start_eating":
                        await asyncio.sleep(args.eat_secs)

        async def recognize():
            # PLAF205: report a detection every --recognize seconds, alternating between the
            # first known pet and a pet the feeder does not know (no petId).
            n = 0
            base = "dl/%s/%s/device/" % (model, serial)
            while True:
                await asyncio.sleep(args.recognize)
                n += 1
                item = {"id": uuid.uuid4().hex, "type": "cat", "detScore": 80 + n % 15, "reidScore": 70,
                        "coordinate": [100, 120, 500, 700], "embedding": _fake_embedding("unknown%d" % n)}
                if known_pets and n % 2 == 0:
                    item["petId"] = known_pets[0]
                    item["embedding"] = _fake_embedding("pet%s" % known_pets[0])
                body = {"cmd": "PET_RECOGNITION_EVENTS", "ts": _now_ms(), "msgId": uuid.uuid4().hex,
                        "fullId": uuid.uuid4().hex, "imageType": 1, "isRecording": False,
                        "enableFillLight": False, "pets": [item]}
                await client.publish(base + "event/post", json.dumps(body), qos=1)
                print("DEVICE -> recognised %s" % ("pet %s" % item["petId"] if "petId" in item else "an unknown pet"))

        async def receive():
            async for msg in client.messages:
                text = msg.payload.decode("utf-8", "replace")
                print("APP    -> %s  %s" % (str(msg.topic).split("/device/")[-1], text[:300]))
                if not args.simulate_feeder:
                    continue
                try:
                    body = json.loads(text)
                except ValueError:
                    continue
                base = "dl/%s/%s/device/" % (model, serial)
                cmd = body.get("cmd")
                if model == "PLAF205" and cmd == "BINDING":
                    print("DEVICE -> BINDING reply %s" % (
                        "accepted (cameraId matches)" if body.get("code") == 0 and body.get("cameraId") == SIM_CAMERA_ID
                        else "accepted, but its cameraId would replace the feeder's" if body.get("code") == 0 and body.get("cameraId")
                        else "would be REJECTED: code 0 and a cameraId are required"))
                    continue
                if model == "PLAF205" and cmd == "FEEDING_PLAN_SERVICE":
                    # Acked at once with no plans list (DL_MQTT_REC_parseFeedPlan).
                    ack = {"cmd": cmd, "ts": _now_ms(), "msgId": body.get("msgId"), "code": 0}
                    await client.publish(base + "service/post", json.dumps(ack), qos=1)
                    for plan in body.get("plans") or []:
                        bad = "" if "grainNum" in plan else "  REJECTED: no grainNum"
                        print("DEVICE -> plan %s at %s days %s grain %s left %s right %s skip %s%s" % (
                            plan.get("planId"), plan.get("executionTime"), plan.get("repeatDay"), plan.get("grainNum"),
                            plan.get("leftGrainNum", "-"), plan.get("rightGrainNum", "-"), plan.get("skipDay", "-"), bad))
                    continue
                if model == "PLAF205" and cmd == "ATTR_SET_SERVICE":
                    changed = {k: v for k, v in body.items() if k in SIM_CAMERA}
                    SIM_CAMERA.update(changed)
                    ack = {"cmd": cmd, "ts": _now_ms(), "msgId": body.get("msgId"), "code": 0}
                    await client.publish(base + "service/post", json.dumps(ack), qos=1)
                    report = {"cmd": "ATTR_PUSH_EVENT", "ts": _now_ms(), "msgId": uuid.uuid4().hex, **SIM_CAMERA}
                    await client.publish(base + "config/post", json.dumps(report), qos=1)
                    print("DEVICE -> settings applied: %s" % sorted(k for k in body if k not in ("cmd", "ts", "msgId")))
                    continue
                if model == "PLAF205" and cmd in ("PLAY_VOICE_SERVICE", "DEVICE_REBOOT", "BOWL_WEIGHT_CLEAR_SERVICE"):
                    if cmd == "BOWL_WEIGHT_CLEAR_SERVICE":
                        await asyncio.sleep(2)   # the zeroing answers once done
                    code = 0 if cmd != "BOWL_WEIGHT_CLEAR_SERVICE" or body.get("bowl") in ("SINGLE", "LEFT", "RIGHT") else -1
                    ack = {"cmd": cmd, "ts": _now_ms(), "msgId": body.get("msgId"), "code": code}
                    await client.publish(base + "service/post", json.dumps(ack), qos=1)
                    print("DEVICE -> %s %s: code %d" % (cmd, body.get("type") or body.get("bowl") or "", code))
                    continue
                if body.get("cmd") == "DEVICE_BENEFITS_EVENT":
                    # No reply, like the feeder. A new key resets the counters.
                    if body.get("key") is not None and body["key"] != benefits["key"]:
                        benefits["key"], benefits["images"] = body["key"], 0
                    if isinstance(body.get("timeWindows"), list):
                        benefits["windows"] = body["timeWindows"]
                    benefits["type"] = body.get("benefitsType", "")
                    print("DEVICE -> benefits set: images %s" % ("on" if image_on() else "off"))
                    await report_benefits()
                    continue
                if body.get("cmd") == "PET_PROFILE_SERVICE":
                    pets = body.get("pets") or []
                    known_pets[:] = [p.get("id") for p in pets]
                    ack = {"cmd": "PET_PROFILE_SERVICE", "ts": _now_ms(), "msgId": body.get("msgId"), "code": 0}
                    await client.publish(base + "service/post", json.dumps(ack), qos=1)
                    print("DEVICE -> stored %d pet(s): %s" % (len(pets), ", ".join(
                        "%s=%s (%d vectors)" % (p.get("id"), p.get("name"), len(p.get("embeddings") or [])) for p in pets)))
                    continue
                if body.get("cmd") == "EMBEDDING_RECALC_SERVICE":
                    ack = {"cmd": "EMBEDDING_RECALC_SERVICE", "ts": _now_ms(), "msgId": body.get("msgId"),
                           "code": args.refuse_photos}
                    await client.publish(base + "service/post", json.dumps(ack), qos=1)
                    if args.refuse_photos:
                        print("DEVICE -> refused the photo request (code %d)" % args.refuse_photos)
                        continue
                    for photo in body.get("photos") or []:
                        ok = await asyncio.get_running_loop().run_in_executor(None, _download_ok, photo.get("fullUrl"))
                        result = {"cmd": "EMBEDDING_RECALC_RESULT_EVENT", "ts": _now_ms(), "msgId": uuid.uuid4().hex,
                                  "cropId": photo.get("cropId"), "fullId": photo.get("fullId"),
                                  "petId": photo.get("petId"), "recModelVersion": photo.get("recModelVersion"),
                                  "code": 0 if ok else 1}
                        if ok:
                            result["embedding"] = _fake_embedding("pet%s" % photo.get("petId"))
                        await client.publish(base + "event/post", json.dumps(result), qos=1)
                        print("DEVICE -> embedding for pet %s: %s" % (photo.get("petId"), "ok" if ok else "failed"))
                    continue
                if body.get("cmd") == "MANUAL_FEEDING_SERVICE":
                    base = "dl/%s/%s/device/" % (model, serial)
                    # A per-bowl feed (PLAF205) carries leftGrainNum/rightGrainNum instead of grainNum.
                    per_bowl = (body.get("leftGrainNum") or 0) + (body.get("rightGrainNum") or 0)
                    msg_id, grains = body.get("msgId"), body.get("grainNum") or per_bowl or 1
                    ack = {"cmd": "MANUAL_FEEDING_SERVICE", "ts": _now_ms(), "msgId": msg_id, "code": 0}
                    await client.publish(base + "service/post", json.dumps(ack), qos=1)
                    for finished, actual, step in ((False, 0, "GRAIN_START"), (True, grains, "GRAIN_END")):
                        step_msg = {"cmd": "GRAIN_OUTPUT_EVENT", "ts": _now_ms(), "msgId": msg_id,
                                    "finished": finished, "type": 2, "actualGrainNum": actual,
                                    "expectGrainNum": grains, "execStep": step}
                        await client.publish(base + "event/post", json.dumps(step_msg), qos=1)
                        await asyncio.sleep(1)
                    print("DEVICE -> simulated feed of %s portion(s)" % grains)

        publisher = asyncio.ensure_future(publish())
        receiver = asyncio.ensure_future(receive())
        extras = [asyncio.ensure_future(recognize())] if args.recognize > 0 else []
        if model == "PLAF205":
            extras.append(asyncio.ensure_future(benefits_loop()))
            if args.eat_every > 0:
                extras.append(asyncio.ensure_future(eat()))
        await publisher
        receiver.cancel()
        for task in extras:
            task.cancel()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--proxy-log", help="replay the device messages of a tools/mqtt_proxy.py log instead of the "
                    "built-in session (the login in that log is ignored)")
    ap.add_argument("--serial", required=True, help="serial to play (also the MQTT client id); use a fake one")
    ap.add_argument("--model", help="model used in the topics (default: the capture's, or PLAF108)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--user", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--speed", type=float, default=1.0, help="timing factor for --proxy-log (0 = no delays)")
    ap.add_argument("--listen", type=float, default=30.0, help="seconds to keep listening after the replay")
    ap.add_argument("--simulate-feeder", action="store_true",
                    help="answer MANUAL_FEEDING_SERVICE like the real feeders do (acknowledgement, then GRAIN_START and GRAIN_END); "
                    "for a PLAF205 also PET_PROFILE_SERVICE and EMBEDDING_RECALC_SERVICE (downloads the photo, "
                    "answers with a made-up vector)")
    ap.add_argument("--recognize", type=float, default=0,
                    help="PLAF205: send a PET_RECOGNITION_EVENTS every this many seconds (0 = never)")
    ap.add_argument("--eat-every", type=float, default=0,
                    help="PLAF205: a meal (PET_EATING_RECOGNITION_EVENTS start and end) every this many seconds, "
                    "reported only while image benefits are on (0 = never)")
    ap.add_argument("--eat-secs", type=float, default=35, help="PLAF205: how long each simulated meal lasts")
    ap.add_argument("--refuse-photos", type=int, default=0, metavar="CODE",
                    help="PLAF205: answer EMBEDDING_RECALC_SERVICE with this code (-1, -2 or -3) instead of 0")
    args = ap.parse_args()
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
