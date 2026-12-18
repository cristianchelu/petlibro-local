# Supported device notes

Back to the [README](../README.md). The table of supported devices is there; these are the details behind it.

**Granary Smart Feeder:** No RFID and no lid on this model (confirmed via a real MQTT capture, issue #8), so pet-attributed feeding and the "Open Lid"/"Food Door" features don't apply here, only the One RFID Smart Feeder has those. Has an indicator light and a "Buttons Lock" (physical button lock) the One RFID feeder doesn't. With backup batteries fitted it reports power the same way as the One RFID (an owner's unplug tests, issue #23): `powerType` 2 while on battery, 3 on mains, and 1 when no batteries are detected.

## Polar Wet Food Feeder (early beta)

I do not own a Polar, so none of this has been run on real hardware by me. It is built from three public sources: a capture of the real Petlibro cloud talking to a Polar (the `rgnv/haos-petlibro-local` repository, firmware 2.0.32), the `gianlucariccobono/petlibro-local` fork, which reports testing on a real feeder, and tests one Polar owner ran on their own feeder. Please treat it as an experiment, stay near the feeder the first few times, and keep the Stop button handy.

**What it does:** serve plate 1, 2 or 3, stop a feed, open or close the lid, move the plate, and show status, last fed, plate position and the feeder's inside temperature. These are in the device's Overview tab, and as buttons, a select and a number in Home Assistant (see [Home Assistant entities](entities.md)). Feeds are logged in the Log tab.

**What it deliberately does not do:**
- **Feeding plans.** The feeder keeps and runs its own plans. This app neither reads nor writes them, so plans set up in the Petlibro app are left alone. A capture of the Petlibro app from a Polar owner shows how plans work: each plan is one dated occurrence (a day, a time and a bowl), there are at most three, one per bowl, and only one schedule is active at a time. Every change in the app clears the feeder's list and sends the new one. The app sends nothing for "Automatically Repeat Schedule", so my reading is that whatever plays the cloud's part sends the next days' plans. Petlibro Local replaces the cloud, so for repeating schedules it would have to do the same. Until it does, a Polar pointed at this app has nobody sending it new plans, so plans already stored would run once and then run out. I have not seen that happen, so treat it as my reading of the capture and not a result. Writing plans from this app is not built; the one thing still missing is what the feeder reports when a scheduled plan runs (see the note at the top of the [README](../README.md)).
- **Battery and power alerts.** The only values seen so far do not match what the One RFID Feeder's confirmed battery and AC values would say, so I did not guess.
- **Clock correction.** One report has a Polar's clock about 20 minutes slow. The app shows the offset but never changes the clock, because a jump could skip a plan the feeder runs by itself and this app cannot see those plans.
- Cleaning reminders and other maintenance, until someone is using it for real.

**Safety rules built in:**
- A plate number outside 1 to 3, including 0, is refused before anything is sent. On one owner's feeder, a plate outside that range made the plate motor run on and on.
- Only one feed at a time, and plate moves are spaced out and blocked during a feed.
- Commands are never retained and never queued, so a command sent while the feeder is offline is dropped, not replayed later.
- Commands are refused when the feeder is offline.

**The open question, the door time:** the feed command carries a number for how long the door stays open, and the sources disagree on whether it is seconds or minutes (both quote 240 as the Petlibro cloud's own value). Until you choose a unit for your feeder in the Overview tab, Serve sends a test value of 1, which is harmless in either unit. The app times how long the door actually stays open and shows it as "Last feed", so a test feed tells you which unit it is: about 60 seconds means minutes, a few seconds means seconds. It suggests a unit but never applies one by itself. Once you set a unit, the door time is capped at 600 seconds or 240 minutes.

**Other things I could not confirm:** the serial prefix `AF05` is from one owner's feeder (it shows in that capture's topics). Stop and plate position are now seen in a capture of the real Petlibro cloud, but opening and closing the lid with `SWITCH_DOOR_SERVICE` is still only the fork's report: the Petlibro app's own Close Now sends the Stop command, and I did not see it send `SWITCH_DOOR_SERVICE` at all, so treat Open Lid and Close Lid as unverified. On the door time, the app's 4 hour limit per bowl and its default of 240 hint at minutes, but that is a guess and not a result. If something does not work, please [open an issue](https://github.com/smcneece/petlibro-local/issues) with the add-on log (Settings, Help/About) from around the time you tried it.

Thanks to the owners of the repositories above, whose published work made this possible.

**Granary Smart Camera Feeder (PLAF203, serial starting AF03):** Basic support only, from one owner's capture. It talks on MQTT model `PLAF203` and otherwise behaves like the Granary: Feed Now, feeding plans, Last Fed and the clock correction use the same messages, but I have not tested Feed Now or the Light and Buttons Lock switches on one. The camera is not supported, so there is no video. Its many camera settings are stored but not shown, and its camera access token is never stored. Its power readings are inconsistent (three different values in one boot), so no power alerts are built. If you own one, please tell me what works and what doesn't.

## Granary 2 Vision (PLAF205, experimental)

Built from the feeder's firmware (`af205.bin`, read with its symbols), not from a capture, and not run on a real feeder yet. Everything below is what the firmware's code says; please treat it as an experiment and stay near the feeder the first few times.

**Adding it:** it's added as a Granary. Its serial prefix is not known (Granary 2 feeders have been seen with `AF03` serials, which Auto Setup takes for the PLAF203 camera feeder; that is fine, both are handled as a Granary). If Auto Setup doesn't recognize the serial, pick Granary Smart Feeder yourself. The app learns the model `PLAF205` from the feeder's first message and from then on sends everything to the `PLAF205` topics; its picture follows too. For a dual-bowl feeder, pick a dual-bowl color in Edit Device; once the feeder reports which bowl it has fitted (`bowlMode`), that is used instead.

**It needs a one-time change on the feeder.** Out of the box the Granary 2 Vision talks MQTT over TLS on port 8883, with its own client certificate, and only trusts Petlibro's certificate authority, so a DNS override alone can't move it to your broker and Auto Setup never sees it. The firmware decides this from one byte: byte `0x10` of the `CERT` setting (id 9, 88 bytes) in the SQLite database `/oem/database/device_params_new.db`. With that byte at 0 the feeder connects with plain MQTT on port 1883, the same as the other Petlibro feeders, and it stays that way across reboots. You need a root shell on the feeder to change it:

1. Set the feeder up in the Petlibro app first, so it has your Wi-Fi and its MQTT login.
2. Copy `/oem/database/device_params_new.db` off the feeder and keep a copy of the original.
3. Run `python3 tools/af205_tls_flag.py device_params_new.db` to see the `CERT` value it finds, then `--set 0 --yes` to turn TLS off. It refuses to write unless it finds exactly one 88-byte `CERT` value, and keeps a `.bak` copy.
4. Copy the file back, put the DNS override in place ([Networking](networking.md)) and reboot the feeder. Then add it with Auto Setup like any other device.

`--set 1` (or the original file) turns TLS back on, for going back to the Petlibro cloud.

**DNS:** `mqtt.us.petlibro.com` as for every device. The feeder also gets its time by SNTP from `ntp.aiotlibro.com` (then `pool.ntp.org`), and Petlibro Local answers its time requests over MQTT as for every feeder. It only calls `api.us.petlibro.com` to get its certificates on a new or reset feeder, so a feeder that was set up before you turn TLS off doesn't need it. Keeping TLS by having the feeder enroll with your own certificate authority is not supported: the feeder also checks that API against a certificate bundle stored on it, so it would need a change on the feeder as well.

**What it should do, the same as the other Granaries:** Feed Now, feeding plans, Last Fed, the clock correction, and the Light, Buttons Lock and volume settings. The feed command, `MANUAL_FEEDING_SERVICE` with `grainNum`, is in the firmware; the settings group is the Granary's and not confirmed for this model. Newer camera feeders send `BINDING` on `system/post` when they connect and wait for the reply; Petlibro Local answers it. This feeder's firmware only takes a reply as "bound" when it carries a `cameraId`, and it saves that id over its own, so Petlibro Local sends back the feeder's own `cameraId`, taken from its `DEVICE_START_EVENT` (its `BINDING` doesn't carry one), and never makes one up. A `BINDING` that arrives before the feeder's first start event since Petlibro Local was installed gets the plain reply. A feeder set up in the Petlibro app is already bound, so this only matters after a reset. An unbound feeder ignores every command except the time sync.

**Amount per bowl (dual bowl only):** the firmware's feed command also takes `leftGrainNum` and `rightGrainNum`. The Overview tab has a "Each bowl" row for this. It sends only those two numbers, not `grainNum` as well: if the feeder added them up a meal could come out double, while a missing `grainNum` can only make it refuse the feed. If it does nothing, plain Feed Now still works (the dual-bowl PLAF203 splits one amount between its bowls).

**Schedules:** plans use the same editor as the other Granaries. On a dual-bowl feeder a plan can also set each bowl ("Set each bowl"). In the firmware a plan must have `grainNum`, and may also have `leftGrainNum` and `rightGrainNum`; how the feeder combines them is not known. So a per-bowl plan goes out with `grainNum` 0 and the two bowl amounts: if the feeder adds them up the meal is right, and if it only reads `grainNum` the meal is not given, which shows in the log, rather than given twice. Check the log after the first per-bowl meal. The feeder has no "skip until" field, so Skip (and the one-off skip after a clock change) goes out as the dates of the skipped meals (`skipDay`). Plan times are sent in UTC like for every feeder; that this model reads them as UTC is not confirmed, so check the first meal's time too. The feeder keeps its plans and runs them without the broker.

**Camera and actions (experimental):** a section in the Overview tab with:
- **Play Meal Call:** plays the feeder's call sound (`PLAY_VOICE_SERVICE`).
- **Zero Scale:** sets the bowl scale to zero with whatever is on it, one button per bowl on a dual-bowl feeder (`BOWL_WEIGHT_CLEAR_SERVICE`). Empty the bowl first.
- **Reboot** (`DEVICE_REBOOT`).
- **Camera** on or off, **Pet detection**, **Flip image**, **Resolution** (1080p or 720p) and **Night vision** (automatic in color, automatic black and white, or always black and white), with `ATTR_SET_SERVICE`. These can be changed once the feeder has reported them. The firmware stores camera settings in groups, and it is not known whether a field left out keeps its value, so each change is sent with the rest of its group as the feeder last reported it. Turning the camera or pet detection off probably also stops pet recognition.

The line under the buttons shows whether the feeder accepted the last action.

**Bowl readings (experimental):** the same section shows what the feeder reports about its bowls: the food in each bowl in grams (`remainingGrain`, or `leftRemainingGrain` and `rightRemainingGrain`), the portions it can still feed (`maxFeedable`, and per bowl), and the bowl fitted (`bowlMode`). Home Assistant gets them as sensors: Food in Bowl and Portions Left, or a Left and Right pair of each on a two-bowl feeder (the other set is removed when the bowl changes). How often the feeder sends them is not known.

**Errors in the Log tab:** the feeder reports each error with a code and again when it clears (`ERROR_EVENT` with `isRecovery`), and both go in the Log tab. What the codes mean is not known yet. A feed or door movement that stalled or timed out (`MOTOR_CURRENT_EVENT`) is logged too; a stalled feed is likely a food jam.

**Pet recognition (experimental):** the feeder recognizes pets on its own camera with its own models. The cloud's only part is to tell it who is who, and Petlibro Local plays that part in the Overview tab's Pet recognition section:
- Each pet linked to the feeder (Edit Device) gets a number, and the feeder is sent the list of linked pets with their reference vectors (`PET_PROFILE_SERVICE`). The list replaces what the feeder had. It holds up to 11 pets. The feeder takes up to 20 references per pet, but Petlibro Local keeps 10, because the whole list travels in one message that the feeder reads into memory at once. A pet without a reference is not sent. A feeder moved from the Petlibro cloud keeps the pets the cloud gave it until you give one of yours a reference; from then on, it has only yours.
- **Add Photo:** pick a photo where the pet fills most of the picture. Your browser turns it into a JPEG, and the feeder downloads it from the Local Audio Base URL in Settings, runs its own model on it and sends back a reference (`EMBEDDING_RECALC_SERVICE`). The photo is served without sign-in until the feeder answers (at most 3 minutes), then deleted.
- **Pets the camera didn't recognize:** when the camera sees a pet it doesn't know, the sighting is kept (the last 20). Pick who it was and press That's Them, and the feeder's own view of the pet becomes a reference. This needs no photo and no URL.
- When the camera recognizes a linked pet, the Log tab and the pet's page show "seen by the camera", once per visit (5 minutes apart).
- Renaming, deleting or unlinking a pet sends the feeder its new list. If the feeder doesn't acknowledge a list, it is sent again at most 3 times, 10 minutes apart; Send to Feeder sends it at once.

**Report meals (the paid-plan switch):** recognition itself (detection, identification, matching against the pet list) runs on the feeder without Petlibro's paid plan, and so do the pet list and learning from photos. But the feeder only *reports* what it sees while its image "benefits" are on, and they start off. The Report meals switch turns them on: all day, video off, and an image allowance that won't run out. Then the feeder reports each meal: which pet, which bowl and for how long. The meal goes in the Log tab and on the pet's page, and counts toward the pet's Home Assistant sensors and the "hasn't eaten" alert, like a One RFID visit. Meals shorter than the feeder's minimum eating time (30 seconds unless changed) are left out, and a pet the camera didn't recognize is logged as such, never credited to a pet. The setting is stored on the feeder. If the feeder later reports benefits that aren't this app's (a reset, or the Petlibro cloud), they are sent again, at most once a minute. Turning the switch off sends the same window with no images allowed. While it is off, Petlibro Local never touches the feeder's benefits.

Each sighting (Pets the camera didn't recognize, and "seen by the camera") also needs an upload server: the feeder only reports a sighting when it has a valid S3 credential to upload the snapshot with. Petlibro Local doesn't send one, so that part may stay empty. With benefits on and no credential, the feeder keeps up to 10 meal snapshots (about 5 MB at most) in memory and drops them on reboot. A plain `http://` photo address works for learning from photos (the feeder gives up after 15 seconds to connect or 60 in all). Recognition does not change feeding: the firmware's per-pet feeding modes (a pet allowlist for the door, special pet, anti-snatch) are not offered.

**Not built:** the firmware has many more commands, most of them shared by Petlibro's camera feeders (a lid, feeding modes such as free feeding and anti-snatch, the camera's motors, the sound and light schedules), and nothing shows which ones this feeder really has, so they are not offered. Some are left out on purpose: changing the Wi-Fi, a factory reset, a new broker list (`DEVICE_CONFIG_SYNC`), and `EXCUTE_SHELL_CMD_SERVICE`, which runs any shell command on the feeder as root for anyone who can publish to its topics. Keep your broker's logins private for that reason. No power alerts, for the same reason as the PLAF203. No camera video; the firmware has a dormant RTSP server, but starting it needs more than a setting.

If you own one, the most useful thing is a log of what it sends: once it's on your broker, Settings, Help/About, Download Debug Capture has its messages. Please [open an issue](https://github.com/smcneece/petlibro-local/issues) with it (it has no passwords, but check it for anything you'd rather not share).

## Air Smart Feeder (PLAF108, beta)

Built from one owner's capture of the real PetLibro cloud talking to a feeder (firmware 2.0.14, hardware 1.0.0), and run on that same feeder against Petlibro Local with its own broker. Serial prefix `AF04`; the MQTT model, in the topics and in `DEVICE_START_EVENT`, is `PLAF108`. It connects with plain MQTT on port 1883 like the other feeders, so the DNS override works for it. It is added as a Granary device (the app shows the Granary type, with the model name PLAF108 learned from the feeder's own messages).

**What works:**
- **Feed Now** with a number of portions, and the feeder's progress (`GRAIN_START`, `GRAIN_END`), which feeds Last Fed and the log. Manual feeds sent from Petlibro Local have run on the real feeder for several days without problems; the command and the progress handling were also checked against a simulated feeder (`tools/replay_capture.py`).
- **Feeding plans:** the same messages as the Granary. The app replaces the feeder's whole list, a disabled plan is simply not sent, and plan times are UTC on the wire. Scheduled meals have run on the real feeder for several days without problems.
- **Light:** on and off, with the state shown back, checked on the real feeder from Petlibro Local. The feeder acknowledges and reports `lightSwitch` and `enableLight`.
- **State:** food present, battery percentage, Wi-Fi signal, firmware and hardware versions, and the clock (the app answers its time requests, like for every model).

**How it differs from the Granary:**
- The light command has the shape the fountains use (`lightSwitch`, `lightAgingType`, the start and end times and their `Utc` twins, `filterLedSwitch`), not the Granary's group of settings. The default hours the cloud sent were 08:00 to 20:00 local.
- There is no volume and no Buttons Lock. The PetLibro app never sent those to this feeder, so they are hidden in the app and in Home Assistant, and commands for them are refused.
- No power alerts. At boot it reports `powerType` 2 with `batteryState` `USING` and 100 %, which could be battery or mains; I could not tell, so I did not guess.
- Black and white pictures are bundled for it (`plaf108_b.png`, `plaf108_w.png`); pick the color on the device's edit screen.

**Not built:** the cloud's public API lists more fields for this model (vacuum and pump state, sleep mode, grain outlet blocked, desiccant days remaining, cover close speed), but this firmware and the PetLibro app version the owner used never showed them, so nothing is guessed. The portions limit stays at the Granary's 12 (the cloud API suggests the Air takes up to 16).

**Before you move a feeder from the cloud to your own server:** when it first asks for its feeding plans, the app answers with its own list. If that is empty the feeder deletes the plans it had, so note them down (times in the PetLibro app are local, the feeder stores UTC) and add them in the Schedule tab right after adding the feeder. If something does not work, please [open an issue](https://github.com/smcneece/petlibro-local/issues) with the log from around the time you tried it.

**WF01 units:** This is the 2.5 L Dockstream Smart Fountain, labeled "PLWF105" on the box. I used to say here that it reports `PLWF106`; an owner's capture (firmware 1.1.11, hardware 1.0.1) showed it really uses the MQTT model `PLWF105`. The app learns that from the fountain's own messages. Its commands and state are the same as the Dockstream 2, so it's added as one.

**Water level and the empty container:** these fountains weigh the container along with the water. Empty, with all its parts on, it read 620 g on a Dockstream 2 and 599 g on a `WF01` (measured by Peter1994). The app takes 600 g off, so the level is the water alone. For an exact figure, set your own container's weight in the Maintenance tab. The cordless and RFID fountains still show the scale's reading as is, because I have no empty reading from either. If you own one, please [open an issue](https://github.com/smcneece/petlibro-local/issues) with the Water Level it shows with the container off, and with it on but empty.

**Color variant encoding:** On the Dockstream 2, I think the serial number encodes the color variant. The characters at positions 10-11 appear to indicate color: `BD` = black, `BA` = white. If other owners of the Dockstream 2 fountains could also let me know by opening an issue.

**Dockstream RFID Smart Fountain:** A user-submitted `WF02` serial was initially assumed to be a plain Dockstream 2 (same prefix as an earlier report), but a real MQTT capture later showed it actually reports MQTT model `PLWF305`, a distinct, RFID-capable fountain. It reports which pet's tag was present during a drink (`WEIGHT_CHANGE_EVENT`), logged and attributed to that pet's activity the same way the One RFID feeder attributes eating sessions. Everything else (water level, filter, pump, light) works the same as the Dockstream 2. Serial prefix `WF02` now maps to this device type instead of the plain Dockstream 2, correcting the earlier assumption. Only a white variant is confirmed so far. If your `WF02` fountain doesn't have RFID tag support, or you have a black one, please open an issue so we can sort that out.

**Cordless fountain:** Feature-identical to the wired Dockstream 2 with the addition of battery level, charge state (Charging / Charged / Discharging), and battery percentage. MQTT model `PLWF116` and serial prefix `WF04` are confirmed by an owner's capture (issue #16, firmware 0.3.61, hardware 1.0.0). The `BD`/`BA` color code the wired model has at positions 11 and 12 of the serial does not seem to apply: that owner's serial has `2F` there, so pick the color in Edit Device. This fountain reports its scale as `WATER_CAP_EVENT` with a radar instead of RFID tags (see the [MQTT protocol notes](mqtt-protocol.md)).

**One RFID Smart Feeder:** Significantly different from the fountain: RFID door, desiccant tray, feeding plan, display matrix, sound, and lid controls. Serial prefix confirmed as `AF06`, MQTT model confirmed as `PLAF301`. Color variant does not appear to be encoded at positions 10-11 the way fountain serials are. Note that Petlibro's product listing shows this device as model `PLAF103`; that's the retail box/product number and is unrelated to `PLAF301`, which is the MQTT topic model this app matches on. Serials on newer hardware revisions run a few characters longer than early units but use the same `AF06` prefix and work the same way.

## Firmware versions I have seen

| Device | Firmware | Hardware |
|--------|----------|----------|
| One RFID Smart Feeder | 3.0.77 (reported by gabesipes, issue #37) | not known yet |
| One RFID Smart Feeder | 3.0.72 | 5.0.0 |
| One RFID Smart Feeder | 2.0.47 | 4.0.0 |
| Dockstream 2 Smart Fountain | 0.0.34 | 1.0.0 |
| Dockstream Smart Fountain (WF01) | 1.1.11 | 1.0.1 |
| Air Smart Feeder | 2.0.14 | 1.0.0 |

I have seen the cordless fountain on firmware 0.3.61, the RFID fountain on 1.0.16 and the Granary on 1.1.15 (hardware 1.0.0). If yours shows a different one (it's at the top of the device's modal), please [open an issue](https://github.com/smcneece/petlibro-local/issues) and tell me, since newer firmware may behave differently.

## Adding a new device type

Additional devices can be added by contributing a device type entry, the MQTT model string (the topic prefix after `dl/`), and the serial number prefix used for auto-detection during capture. The MQTT topic structure is consistent across the Petlibro product line.
