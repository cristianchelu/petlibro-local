# MQTT protocol notes

Back to the [README](../README.md). This page lists the MQTT topics and messages Petlibro devices use, for anyone who wants to talk to a device without Home Assistant (for example from openHAB or Node-RED). It is built from what Petlibro Local itself sends and receives, from captures of the real Petlibro cloud, and from other people's published work. It is not official documentation.

How to read it: **observed** means I saw it in a capture of the real cloud or on a real device. **Inferred** means I read it from the data and have not proven it. **Reported** means another project says so and I have not seen it myself. Where a section is thin, the source file named at the end of it has the exact details.

## Connection

- Plain MQTT on port 1883, MQTT 3.1.1, with a username and password. The client id is the device's serial number, which is how the device is identified.
- Two fountains of the same model use the same username and password (observed). I have not shown whether that holds across owners or other models. Treat the login as weak and keep devices on a trusted network.
- The device connects to `mqtt.us.petlibro.com`. Petlibro Local points that name at your own broker with a DNS override; see [Networking](networking.md).

## Topics

Everything is under `dl/<model>/<serial>/device/`, where `<model>` is the MQTT model, not the model printed on the box:

| Device | Serial prefix | MQTT model |
|--------|--------------|------------|
| Dockstream 2 fountain | WF03 | PLWF106 |
| Dockstream fountain, 2.5 L | WF01 | PLWF105 |
| Dockstream 2 Cordless | WF04 | PLWF116 |
| Dockstream RFID fountain | WF02 | PLWF305 |
| One RFID feeder | AF06 | PLAF301 |
| Granary Smart Feeder | AF01 | PLAF103 |
| Polar Wet Food Feeder | AF05 | PLAF109 |
| Granary Smart Camera Feeder (basic support, no video) | AF03 | PLAF203 |
| Air Smart Feeder (beta) | AF04 | PLAF108 |
| Granary 2 Vision (experimental, see below) | not known | PLAF205 |

Each channel has two directions, `post` (the device sends) and `sub` (the cloud, or you, send to the device):

| Channel | Device sends on `.../post` | You send on `.../sub` |
|---------|----------------------------|-----------------------|
| `heart` | `HEARTBEAT` | nothing |
| `event` | events and state pushes | the reply to an event |
| `service` | the reply to a command | commands |
| `ntp` | `NTP` time request | the time answer, `NTP_SYNC` |
| `config`, `system`, `ota` | seen from some models | not used here |

A message is a JSON object. The usual fields are `cmd` (the message type), `ts` (sender's time in milliseconds), `msgId` (a request and its reply carry the same one) and `code` (`0` means accepted). The cloud also adds a `linkId` to what it sends.

## What the server side has to do

A device expects the cloud's part to be played. The minimum, per what Petlibro Local does:

1. **Answer `NTP`.** The device asks for the time on `ntp/post`; answer on `ntp/sub`. See below.
2. **Acknowledge event posts that expect it.** For `DEVICE_START_EVENT` reply on `event/sub` with `{"cmd":"DEVICE_START_EVENT","ts":..,"msgId":"<same>","code":0}`. For `GRAIN_OUTPUT_EVENT` and `WET_GRAIN_OUTPUT_EVENT` do the same and include the `execStep` you received.
3. **Never echo a `service/post` reply.** On the Polar, echoing a command reply made the device run the command again in an endless loop (observed). A good rule is to ignore any message that carries a `linkId`.
4. **Ask for state.** Send `ATTR_GET_SERVICE` on `service/sub` after a device connects and every few minutes; the device answers with its attributes.

The real cloud also echoes `ATTR_PUSH_EVENT` and `GET_FEEDING_PLAN_EVENT` (observed on a Polar). Petlibro Local does not echo `ATTR_PUSH_EVENT` for the feeders and fountains, and they work, so it may not be required there.

## Messages every device uses

**`HEARTBEAT`** (observed): about every 90 to 100 seconds on `heart/post`: `{"cmd":"HEARTBEAT","count":N,"rssi":-48,"wifiType":1,"ts":...}`. The Polar adds `temperature`. `count` restarts after a reboot. The `ts` is the device's own clock, so comparing it with real time shows how far the clock is off.

**`DEVICE_START_EVENT`** (observed): sent on every connect or boot, on `event/post`: `success`, `pid` (the model), `hardwareVersion`, `softwareVersion`, and on some models `restartReason`, `mac` and `uuid`. Acknowledge it as above.

**`NTP`** (observed): the device sends `{"cmd":"NTP","ts":<its clock>}` and the answer on `ntp/sub` is

```json
{"cmd":"NTP","ts":1790000000000,"code":0,"calibrationTag":false,
 "timezone":-6,"timezoneOffsetSeconds":-21600,
 "nextDSTOffsetSeconds":-25200,"nextDSTTransitionTs":1793000000000,
 "secondNextDSTOffsetSeconds":-21600,"secondNextDSTTransitionTs":1805000000000}
```

`timezone` is whole hours, the offsets are seconds, and the two transition fields are the next two daylight saving changes in milliseconds (the real cloud sends the full set). What `calibrationTag` does is not clear to me: the real cloud sends `false` to the Polar, and some One RFID firmware is reported to use it to decide whether to apply the time. A One RFID asks about once a day. A Polar asked twice, 30 minutes apart, in the one capture I have, and stayed within a second of real time while it was answered (inferred).

**`NTP_SYNC`** (observed, One RFID): the cloud can push the same fields without `code` and `calibrationTag`, plus `msgId` and `linkId`, on `ntp/sub`. The device answers on `ntp/post` with `{"cmd":"NTP_SYNC","msgId":"<same>","code":0,"ts":<its new clock>}`.

**`ATTR_GET_SERVICE`** (observed): send `{"cmd":"ATTR_GET_SERVICE","ts":..,"msgId":".."}`. The device answers with its attributes.

**`ATTR_SET_SERVICE`** (observed): send the attributes to change as extra keys, for example `{"cmd":"ATTR_SET_SERVICE","ts":..,"msgId":"..","volume":40}`. The device acks on `service/post` with `code` 0 and reports the new values as `ATTR_PUSH_EVENT` on `event/post`. Some devices only accept a whole group of settings together (the Granary always gets volume, audioUrl, enableAudio, lightSwitch, lightAgingType and disableHardwareButton in one message).

**Times in plans and windows** (observed): plan times are UTC. Sound and light windows carry both the local time and a `...Utc` twin, for example `soundStartTime` and `soundStartTimeUtc`.

## One RFID feeder (PLAF301) and Granary (PLAF103)

Commands, all sent on `service/sub`:

| `cmd` | Fields | Notes |
|-------|--------|-------|
| `MANUAL_FEEDING_SERVICE` | `grainNum` (portions) | Feed now. The device answers on `service/post`, then reports `GRAIN_OUTPUT_EVENT`. |
| `FEEDING_PLAN_SERVICE` | `plans`: list of `{planId, executionTime "HH:MM" UTC, repeatDay [1..7, Monday 1, UTC weekdays], enableAudio, audioTimes, grainNum, syncTime, skipEndTime?}` | Replaces the whole list. An empty list removes all plans. `skipEndTime` (epoch ms) skips that plan until then. The device acks with each `planId` and `syncTime`. `repeatDay` holds the weekdays of `executionTime` in UTC, not local weekdays: a Monday 03:48 UTC plan fed at 8:48 PM Sunday in US Mountain time, and a Sunday 03:45 UTC plan did not feed that evening (One RFID, 2026-11-22). So when a local time and its UTC time fall on different dates, the days move by one (issue #28). |
| `SWITCH_DOOR_SERVICE` | `barnDoorState` true/false | Open or close the lid (One RFID only). |
| `ATTR_SET_SERVICE` | `volume`, `soundSwitch`, `childLockSwitch`, `coverOpenMode`, `coverCloseSpeed`, `closeDoorTimeSec`, `audioUrl`, `enableAudio` | One RFID settings. `audioUrl` is a plain HTTP address the feeder downloads a custom sound from. |
| `ATTR_SET_SERVICE` | `soundSwitch`, `soundAgingType` (1 all day, 2 custom), `soundStartTime`, `soundEndTime` and the `Utc` twins, `soundTimes` | Sound hours. `soundTimes` is end minus start in minutes and goes negative when the window crosses midnight. |
| `ATTR_SET_SERVICE` | `screenDisplaySwitch`, `screenDisplayAgingType`, `screenDisplayStart/EndTime` and `Utc` twins, `screenDisplayInterval` | LED display on/off and hours (One RFID). A change is sent as the switch off then on. |
| `DISPLAY_MATRIX_SERVICE` | `screenDisplayMatrix` (frames), `screenDisplayNumber`, `screenDisplayId`, `screenDisplayInterval`, `displayScene` (`USER_CUSTOM` or `PET_NAME`), `subNum`, `subIndex`, `loopDisplay` | Scrolling text or animation on the LED matrix. Frames go in chunks of 20, up to 140 in total. |

Events the device sends on `event/post`:

| `cmd` | Fields | Meaning |
|-------|--------|---------|
| `GET_FEEDING_PLAN_EVENT` | | The device asks for its plans. Answer with `GET_FEEDING_PLAN_EVENT`, `code` 0 and `plans`. |
| `GRAIN_OUTPUT_EVENT` | `finished`, `actualGrainNum`, `execStep`, `type`, `planId` | Feeding progress. `finished` with a positive `actualGrainNum` is a completed dispense. `type` is 1 for a scheduled feed, 2 for Feed Now and 3 for the button on the feeder (3 seen on a camera Granary). A scheduled feed carries the `planId` of the plan that fired it (One RFID and Granary). |
| `WAREHOUSE_DOOR_EVENT` | `barnDoorState`, `triggerType` | Lid opened or closed. `PET_IDENTIFY` means a pet's tag opened it. |
| `PET_IDENTIFY_EVENT` | `rfid`, `type` NEAR or LEAVE | A pet's tag came into range or left (One RFID). |
| `ERROR_EVENT` | `errorCode` | 2032 is the door being blocked from closing (observed once). Other codes unknown. |
| `ATTR_PUSH_EVENT` | changed attributes | Includes `surplusGrain` (food present), `barnDoorState`, `electricQuantity`, `powerType`, `volume` and the settings above. |

`powerType` is 2 on battery and 3 on AC on the One RFID (confirmed by cutting power). The Granary and Polar only ever showed 1, so do not read it the same way there.

Source: `addon/app/devices.py` (search `send_feeding_plans`, `send_display`, `_handle_message`) and `addon/app/display_matrix.py`.

## Fountains (PLWF105, PLWF106, PLWF116, PLWF305)

Commands on `service/sub`, all `ATTR_SET_SERVICE` unless noted:

| Fields | Meaning |
|--------|---------|
| `waterStopSwitch` | Pump. 0 is on and 1 is off (inverted). |
| `lightSwitch` | Ring light, 1 or 0. |
| `lightAgingType` (1 static, 2 scheduled), `lightingStartTime`, `lightingEndTime`, `lightingStartTimeUtc`, `lightingEndTimeUtc`, `lightingTimes` | Light schedule. To switch it off you must resend the times with `lightAgingType` 1; the flag alone does nothing (observed). |
| `useWaterType`, `useWaterDuration`, `useWaterInterval` | A type of 1 uses the intermittent settings, in minutes. |
| `filterLedSwitch`, `filterNextReplacementTimestamp` (ms) | Filter reminder light and due date. |
| `{"cmd":"WEIGHT_CLR_SERVICE","threshold":550}` | Zero the scale. Replies use `code` values such as 3001, 3003 and 3007; I only have one example of each. |

State the device reports: `currentWeight` (grams on the scale, **including the container**: an empty one read 620 on a PLWF106 and 599 on a PLWF105), `lowWater` (1100 from the cloud on a PLWF106, which appears to include the container; 500 on a PLWF105, which can only be water), `waterStopSwitch`, `lightSwitch`, `filterNextReplacementTimestamp`, `electricQuantity` (cordless only). The RFID fountain also sends `WEIGHT_CHANGE_EVENT` with the pet tags present and the amount of the drop.

**RFID fountain, newer firmware** (observed once, firmware 1.0.16): it never answers `ATTR_GET_SERVICE` and sends no `WEIGHT_CHANGE_EVENT`. Instead it sends `{"cmd":"WATER_CAP_EVENT","msgId":"..","content":[{"weightPercent":100,"weight":2384,"ts":...,"rfid":""}, ...]}` on `event/post` about every 15 seconds, with around 15 samples one second apart. `weight` is grams on the scale and `rfid` is empty unless a pet's tag is near the bowl. With the reservoir lifted off the weight reads 0 and `weightPercent` 10. A drink shows as samples carrying a tag, then a lower steady weight. It still accepts `ATTR_SET_SERVICE` (light on and off worked, with `code` 0 and an `ATTR_PUSH_EVENT`).

**Dockstream 2 Cordless** (observed once, firmware 0.3.61, issue #16): it answers `ATTR_GET_SERVICE` without a weight, and sends `WATER_CAP_EVENT` about every 45 seconds with 45 samples like `{"weightPercent":70,"weight":2285,"radarDetected":false,"ts":...}`. There is no `rfid`; `radarDetected` is true while something is in front of the fountain. The radar flickers during a drink, and the weight keeps falling for 20 to 60 seconds after it goes quiet, so the app counts a drink once the radar has been quiet for 45 seconds and the weight has held still for 10. Short radar blips with no weight change happen all day. `weightPercent` stayed at 70 all day. The state message also carries `batteryState` (`CHARGED`/`CHARGING`), `lowWater`, `radarGain`, `radarSensingThreshold` and `sensingWaterDuration`.

Source: `addon/app/devices.py`, search `_handle_fountain_drink` and `waterStopSwitch`.

## Polar Wet Food Feeder (PLAF109), early beta

Details and what is unconfirmed are in the [device notes](devices.md#polar-wet-food-feeder-early-beta). The messages, on `service/sub` unless noted:

- **Feed now:** `WET_GRAIN_FEEDING_PLAN_SERVICE` with one plan `{"planId":666666666,"executionTime":"HH:MM","executionDay":"YYYY-MM-DD","plate":1,"feedingDuration":N,"feedNowState":true}`, times in local time (observed). One owner reports that without `feedNowState` nothing opens.
- **Progress, on `event/post`:** `WET_GRAIN_OUTPUT_EVENT` with `execStep` of `GRAIN_THAW`, `GRAIN_START`, `OPEN_DOOR`, then `CLOSE_DOOR` and `GRAIN_END` with `finished` true (observed). Echo each one.
- **Stop:** `WET_FOOD_FEED_STOP_SERVICE` with `planId` 666666666 (observed).
- **Move the plate:** `SET_PLATE_POS_SERVICE` with `platePosition` 1, 2 or 3 (observed). A plate outside 1 to 3, including 0, makes the motor run on and on, so never send one.
- **Schedules:** a list of dated plans (`planId`, `executionTime`, `executionDay`, `plate`, `feedingDuration`, no `feedNowState`), at most three. To change anything the app sends an empty list first and then the new one (observed).
- **Pet sensor, on `event/post`:** `PET_DETECT_EVENT` with `type` NEAR or LEAVE, and `MACHINE_INFRARED_EVENT` with `irState` true or false (observed).
- **Open question:** whether `feedingDuration` is in seconds or minutes.

## Air Smart Feeder (PLAF108), beta

Observed once, from a capture of the real cloud talking to one feeder (firmware 2.0.14, hardware 1.0.0), then run against Petlibro Local. Plain MQTT on 1883; the device subscribes to `dl/PLAF108/<serial>/device/+/sub` and the client id is the serial. Most of it is the Granary protocol above (same `MANUAL_FEEDING_SERVICE`, `FEEDING_PLAN_SERVICE`, `GET_FEEDING_PLAN_EVENT`, `GRAIN_OUTPUT_EVENT`). What is specific:

- **Boot:** `NTP`, then `HEARTBEAT` (about every 60 seconds), then `ATTR_PUSH_EVENT`, `GET_FEEDING_PLAN_EVENT` and `DEVICE_START_EVENT` (`success`, `pid` PLAF108, `mac`, `hardwareVersion`, `softwareVersion`). The cloud then sends `DEVICE_CONFIG_SYNC` (the list of servers it uses) and `FEEDING_PLAN_SERVICE`, and the device acknowledges both.
- **State**, `ATTR_PUSH_EVENT`: `powerMode`, `powerType`, `electricQuantity`, `batteryState`, `surplusGrain` (true when there is food), `motorState`, `wifiSsid`, `enableLight`, `lightSwitch`, `lightAgingType`, `powerDownStartTimeUtc` and `powerDownEndTimeUtc`. `powerType` was 2 with `batteryState` `USING` and 100 % at boot; whether that means battery or mains is not known.
- **Feed Now:** `MANUAL_FEEDING_SERVICE` with `grainNum`. The device acks on `service/post`, then sends `GRAIN_OUTPUT_EVENT` on `event/post` with the command's `msgId`: `execStep` `GRAIN_START` with `finished` false, then `GRAIN_END` with `finished` true and `actualGrainNum`. The cloud acknowledges each one with `code` 0 and the same `execStep`.
- **Plans:** the same shape as the Granary (`planId`, `executionTime` UTC, `repeatDay`, `enableAudio`, `audioTimes`, `grainNum`, `syncTime`). A disabled plan is left out of the list. The device acks with `[{planId, syncTime}]` only.
- **Light:** `ATTR_SET_SERVICE` with the fountain's fields, not the Granary's group: `lightSwitch`, `lightAgingType` (1 always, 2 scheduled), `lightingStartTime`, `lightingEndTime` and the `Utc` twins, `lightingTimes` (the window in minutes, only with aging type 2), and `filterLedSwitch` true. The device acks with `code` 0 and reports the new values (and `enableLight`) in `ATTR_PUSH_EVENT`.
- **Not seen:** `volume`, `audioUrl` and `disableHardwareButton` were never sent by the PetLibro app, so this model probably has no volume or button lock.
- **Log reports:** `DEVICE_LOG_REPORT_EVENT` can carry `NET_CONNECT_ERR` entries for connection attempts that failed while the broker was unreachable.

Source: `addon/app/devices.py`, search `_granary_settings_bundle` and `_PREFIX_WIRE_MODELS`.

## Camera feeders (PLAF203)

Petlibro Local has basic support (one owner's capture, nothing else tested), so I can't vouch for most of this. The model is also documented by [rgnv/haos-petlibro-local](https://github.com/rgnv/haos-petlibro-local) and [tannerln7/Petlibro-Home-Assistant](https://github.com/tannerln7/Petlibro-Home-Assistant). One detail from rgnv matters if you build your own server: newer firmware (3.1.49 and later) is reported to wait for a reply to its `BINDING` message, sent on `system/post`, before it sends `DEVICE_START_EVENT`. The reply is `{"cmd":"BINDING","msgId":"<same>","code":0}` on `system/sub`. The video is not carried over MQTT; it uses a separate peer-to-peer connection.

## Granary 2 Vision (PLAF205), experimental

Everything here was read from the feeder's firmware (`af205.bin`), not seen on the wire, so it is neither **observed** nor **reported** in the sense above. Setup notes are in the [device notes](devices.md#granary-2-vision-plaf205-experimental).

- **Connection:** MQTT 3.1.1, client id the serial, keepalive 60 s, clean session, no last will, a username and password from the feeder's setup data. By default over TLS on port 8883 with a client certificate; plain on 1883 once byte `0x10` of its `CERT` setting is 0.
- **Topics:** the usual `dl/PLAF205/<serial>/device/<channel>/post` for `heart`, `config`, `event`, `service`, `system`, `ota` and `ntp`. It subscribes to `dl/PLAF205/<serial>/device/+/sub` and to `dl/PLAF205/device/broadcast/sub` (what arrives on the broadcast topic is not known).
- **Messages:** every message it sends carries `msgId` (the serial plus a counter) and `ts`. It reads the `cmd` of what it receives, whatever the channel, and answers on a `post` topic with the same `msgId` and a `code` (0 is accepted). `HEARTBEAT` carries `rssi`, `wifiType` and `count`, `NTP` asks for the time and expects the usual answer.
- **Commands it understands:** `MANUAL_FEEDING_SERVICE`, `FEEDING_PLAN_SERVICE`, `PAUSE_FREE_FEED_SERVICE`, `SWITCH_DOOR_SERVICE`, `BOWL_WEIGHT_CLEAR_SERVICE`, `ATTR_SET_SERVICE`, `ATTR_GET_SERVICE`, `PET_PROFILE_SERVICE`, `PLAY_VOICE_SERVICE`, `DEVICE_CONFIG_SYNC`, `SERVER_CONFIG_GET`, `SERVER_CONFIG_PUSH`, `NTP`, `NTP_SYNC`, `OTA_UPGRADE`, `DEVICE_REBOOT`, `RESTORE`, `BINDING`, `UNBIND`, `WIFI_CHANGE_SERVICE`, `WIFI_RECONNECT_SERVICE`, `WAKEUP_CAMERA`, `DEVICE_CAMERA_GIMBAL_CONTROL`, `DEVICE_CAMERA_AUDIO_CONTROL`, `DEVICE_CAMERA_VIDEO_CONTROL`, `PTZ_CONTROL_SERVICE`, `DEVICE_FILE_UPLOAD_EVENT`, `DEVICE_HTTP_TOKEN_EVENT`, `CLOUD_STORAGE_SERVICE`, `DEVICE_BENEFITS_EVENT`, `DEVICE_FUNCTION_TEST_SERVICE`, `EMBEDDING_RECALC_SERVICE` and `EXCUTE_SHELL_CMD_SERVICE` (spelled that way). Many of these are probably shared with other camera models.
- **Fields the firmware reads:** `MANUAL_FEEDING_SERVICE` takes `grainNum`, `leftGrainNum` and `rightGrainNum`, and `action` `STOP`. `SWITCH_DOOR_SERVICE` requires `barnDoorState`. `ATTR_SET_SERVICE` takes `feedingMode` (`NONE`, `NORMAL`, `PLAN`, `FREE`, `ANTI_SNATCH` or `SPECIAL_PET`), `petFeedingMode`, `petFeedingModePetId`, and for free feeding `freeDailyMaxNum`, `freePerGrainNum`, `freeWaitSeconds`, `freeLeftoverWeight`, `freeMinValidWeight` and `freePauseTimeoutCount`, among others; the camera settings are `cameraSwitch` (with `cameraAgingType`, `cameraStartTime`, `cameraEndTime`), `petDetectionSwitch`, `resolution` (`P1080`, `P720`), `nightVisionMode` (`AUTO_FULL_COLOR`, `AUTO_BLACK_WHITE`, `MANUAL_BLACK_WHITE`), `nightVisionSensitivity` (`HIGH`, `MEDIUM`, `LOW`), `enableReverseCamera`, `enableMotionTracking`, `videoWatermarkSwitch`, `volume`, `enableFillLight`, `enableAudioRecording` and `fillLightBrightness`, the same names it reports. `PLAY_VOICE_SERVICE` requires `type`: `PET_ATTRACTION_VOICE` (the meal call), `PHOTO_CAPTURE_START_VOICE` or `PHOTO_CAPTURE_COMPLETE_VOICE`. `BOWL_WEIGHT_CLEAR_SERVICE` requires `bowl`: `SINGLE`, `LEFT` or `RIGHT`, and answers once the scale is zeroed. `DEVICE_REBOOT` takes nothing.
- **Binding:** until the feeder is bound (set up in the Petlibro app, or after a `BINDING` it accepted) it drops every command except `NTP`, `NTP_SYNC`, `BINDING` and `WAKEUP_CAMERA`. It accepts a `BINDING` with `code` 0 only when it also carries a non-empty `cameraId`, which it stores over its own when they differ; an optional `bindId` sets its binding count. The feeder's own `BINDING` (`memberId`, `pid`, `mac`, the versions, `barcode`, `bowlMode`) has no `cameraId`; its `DEVICE_START_EVENT` has (with `mac`, `mcuMotorVersion`, `tutkP2pRegion` and `restartReason`). Petlibro Local keeps the `cameraId` from the start event and sends it back in the `BINDING` reply, and the plain reply when it has none yet.
- **Reports (from the feeder):** state changes come as `ATTR_PUSH_EVENT`, told apart by their keys: `remainingGrain`, or `leftRemainingGrain` and `rightRemainingGrain` (grams in the bowl); `maxFeedable`, `leftMaxFeedable`, `rightMaxFeedable` (portions it can still feed); `barcode` with `bowlMode` (`NO_BOWL`, `SINGLE_BOWL`, `DOUBLE_BOWL`, `SPECIAL_PET_SINGLE_BOWL`); `powerType`, `electricQuantity`, `batteryState`, `powerMode`; `surplusGrain`; `grainOutletState`; `portionToGramRatio`; and the full attribute report, the reply to `ATTR_GET_SERVICE`, with the setting names above plus `detModelVersion` and `recModelVersion`. `ERROR_EVENT` carries `errorCode`, `triggerTime`, `isRecovery` (true when it clears) and `firmwareVersion`. `MOTOR_CURRENT_EVENT` reports each motor movement: `motorType` (378 feed, 370 door), `operation` (`FEED_LEFT`, `FEED_RIGHT`, `FEED_MID`, `DOOR_OPEN`, `DOOR_CLOSE`), `durationMs`, `peakCurrentMa`, `avgCurrentMa`, `result` (`SUCCESS`, `TIMEOUT`, `RETRY`, `STALL`) and the current samples. The firmware also sends `PET_EATING_DETECT_EVENT` (`eventType` and `pets` with `id`, `petId`, `position` `Left`/`Right`, scores, box and vector), whose `eventType` values are not known, so Petlibro Local doesn't use it yet; plus `LID_STATE_EVENT`, `ZERO_DRIFT_COMPENSATION_EVENT`, `UPLOAD_RESULT_EVENT`, `DIAG_LOG_REPORT_EVENT`, `OTA_PROGRESS` and `OTA_INFORM`.
- **Feeding plans:** `FEEDING_PLAN_SERVICE` with `ts`, `msgId` and `plans` replaces the whole schedule (up to 140 plans; an empty list clears it). Each plan: `planId` (required), `grainNum` (required, portions), `leftGrainNum` and `rightGrainNum` (optional), `executionTime` `"HH:mm"`, `repeatDay` (weekdays, a repeating plan), `executionDay` `"yyyy-MM-dd"` (a one-off), `skipDay` (up to 14 `"yyyy-MM-dd"` dates) and `syncTime`. Other fields are ignored. The feeder answers at once with `cmd`, `msgId` and `code` 0 once the message is valid, before it checks each plan, and without a list of what it stored, so Petlibro Local takes that `msgId` as the confirmation. Per-bowl plans go out with `grainNum` 0; a skip goes out as `skipDay` dates.
- **Pet recognition:** the feeder runs detection and identification itself and only needs the cloud to tell it who is who.
  - `PET_PROFILE_SERVICE` (to the feeder): `{"pets":[{"id":1,"name":"Misu","embeddings":[[512 floats], ...]}]}`. It replaces the feeder's whole pet table. At most 11 pets, `id` a number above 0, a non-empty `name`, at most 20 vectors per pet. The length of a vector is not checked by the firmware, so always send exactly 512. The feeder answers with `cmd`, `msgId` and `code`: 0 stored, 4000 invalid request, 4001 pet id missing or not above 0, 4002 name missing, 4005 a pet could not be stored. Some malformed lists (no `pets` array, `embeddings` not an array) also come back 0. There is no size limit in the firmware, but the whole message is parsed in memory at once and every message replaces the table, so it can't be split.
  - `EMBEDDING_RECALC_SERVICE` (to the feeder): `{"photos":[{"cropId","fullId","fullUrl","coordinate":[4 numbers],"recModelVersion":"3.8.0","petId"}]}`, at most 220 photos. The feeder answers the request at once with `code` 0 (accepted), -1 (invalid), -2 (queue full) or -3 (still busy with earlier photos). It downloads `fullUrl` (plain `http://` works; `https://` is checked against its own certificate bundle; 15 s to connect, 60 s in all, HTTP errors fail), crops it to `coordinate`, runs its model and answers with `EMBEDDING_RECALC_RESULT_EVENT`: `cropId`, `fullId`, `petId`, the model version and, when it worked, `embedding` (512 floats). Whether `coordinate` is two corners or a corner plus a size is not known; Petlibro Local sends the whole photo as `[0, 0, width-1, height-1]`, which reads the same either way.
  - `PET_RECOGNITION_EVENTS` (from the feeder): `fullId`, `imageType`, `isRecording`, `enableFillLight` and a list of detections, each with `id`, `petId` (left out for a pet it doesn't know), `type`, `detScore`, `reidScore`, `coordinate` and `embedding`. The full image goes to S3. The name of the list's key was not given; Petlibro Local takes the first list of objects in the message. The feeder only sends this while its image "benefits" are on (off by default, set by `DEVICE_BENEFITS_EVENT`, below) and it has an S3 credential; recognition itself runs either way.
  - Neither event expects a reply.
  - `PET_EATING_RECOGNITION_EVENTS` (from the feeder): one at the start and one at the end of each feeding session. It carries `sessionId`, `bowlMode`, `firmwareVersion`, the two model versions, `fullId` and `pets: [{id, position ("left", "right" or null), petId, type ("start_eating" or "end_eating")}]`. No reply. Unlike `PET_RECOGNITION_EVENTS` it needs no S3 credential, only image benefits.
- **Benefits** (the paid-plan switch), `DEVICE_BENEFITS_EVENT`:
  - **From the feeder:** sent on `event/post` on every connect, every 10 s while it has no time window, and when a window closes. It carries `currentImageUploadsCnt`, `currentVideoUploadsCnt`, `benefitsType` and `timeWindows` (only non-empty ones).
  - **To the feeder:** the same `cmd` on any `.../sub` topic, with no reply. It carries `benefitsType` (a label), `key` (a new key resets both counters), and `timeWindows`: `[{start, end ("HH:MM", UTC), isAllDay, imagesLimit, videosLimit}]`. Only the first window counts.
  - **When images are on:** while the window is open and `imagesLimit` is above the image counter. The counter goes up per snapshot reserved, whether or not its upload works, and never resets by itself.
  - **What Petlibro Local sends:** `{"benefitsType":"LOCAL","key":"petlibro-local-v1","timeWindows":[{"start":"00:00","end":"23:59","isAllDay":true,"imagesLimit":1000000000,"videosLimit":0}]}`.

Source: `addon/app/devices.py`, search `send_bowl_feed`, `_ack_binding`, `_plaf205_wire_plan`, `_plan_msg_ack_received`, `plaf205_action`, `plaf205_set_camera`, `_plaf205_view`, `MOTOR_CURRENT_EVENT`, `addon/app/ha_mqtt.py` (`PLAF205_BOWL_SENSORS`), `_handle_vision_message`, `_vision_meal_event` and `vision_set_benefits`, `addon/app/pet_vision.py`, and `tools/af205_tls_flag.py`.

## Contributing

If you see a message that is wrong or missing here, please [open an issue](https://github.com/smcneece/petlibro-local/issues) or email github@mega-city.com. Captures are the most useful thing: `tools/mqtt_proxy.py` records everything between a device and the cloud. Delete the username and password lines from a log before sharing it.

Thanks to rgnv, to gianlucariccobono (whose Polar fork reported the stop, lid and plate commands), and to the Polar owners whose captures confirmed them.
