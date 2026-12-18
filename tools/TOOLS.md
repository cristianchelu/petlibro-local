# Tools

Developer and diagnostic scripts. Not required for normal use of Petlibro Local.

Open each script in a text editor — full setup instructions are at the top of the file.

---

## mqtt_proxy.py — Credential and packet capture

Transparent MQTT proxy. Captures your device's MQTT username and password and logs
all traffic between the device and the PetLibro cloud. Used for adding a device
manually and for reverse-engineering new device types.

Requires Python 3.9+, no extra packages.

> **Privacy:** the `mqtt_proxy_<date>_<time>.log` files contain credentials and device data in plain text.
> Do not post it publicly or attach it to GitHub issues.

---

## replay_capture.py — Play a device against your own broker

Plays the device side of a session (a made-up Granary-style one, or the messages from a `mqtt_proxy.py`
log, with a fake serial) against your own broker, prints everything Petlibro Local
sends back and can simulate a finished feed (acknowledgement, then `GRAIN_START` and `GRAIN_END`). For a Granary 2 Vision (`--model PLAF205`) it also answers the pet list and photo requests (it downloads the photo from the app and sends back a made-up reference), and `--recognize N` reports a detection every N seconds, alternating between a known pet and an unknown one. It reports its benefits like the feeder (on connect, then every 10 s while it has none) and stores what the app sends; with image benefits on, `--eat-every N` plays a meal (start, then end `--eat-secs` later) every N seconds. It also sends a made-up `cameraId` in its start event, a `BINDING` without one (like the firmware), and says whether the reply would be accepted; it reports two bowls with their grams and portions left, one error and its recovery, and a stalled feed motor; prints each plan the way the firmware reads it (flagging one without `grainNum`), confirms plans with only `msgId` and `code`, and answers the meal call, scale zeroing, reboot and camera settings. Add the fake
serial as a device in the app first, using a login the broker already knows. Use it to test support for a model without the real feeder. It never talks to the
PetLibro cloud.

Requires Python 3.9+ and aiomqtt (`pip install aiomqtt`).

---

## af205_tls_flag.py — Turn off TLS on a Granary 2 Vision

Shows or changes the byte that makes a Granary 2 Vision (PLAF205) use MQTT over TLS, in a copy of the
feeder's settings database (`/oem/database/device_params_new.db`). With TLS off the feeder uses plain
MQTT on port 1883 like the other models. It never talks to the feeder; you copy the file off and back
yourself, which needs a root shell on the feeder. See [the device notes](../docs/devices.md#granary-2-vision-plaf205-experimental).

Requires Python 3.9+, no extra packages.

---

## feeder_probe.py — Interactive feeder command tool

Connects to your local Mosquitto broker and lets you send MQTT commands to a feeder
interactively. Useful for testing commands on a new device model.

Requires Python 3.9+ and paho-mqtt (`pip install paho-mqtt`).

---

If you capture useful packet logs for a device that is not yet supported,
please open an issue or pull request on the
[Petlibro Local GitHub repository](https://github.com/smcneece/petlibro-local).
