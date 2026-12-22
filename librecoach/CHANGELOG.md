### 1.7.7 (Dec 22, 2026)

⚠️ Check your automations

- Lights, shades, locks, water, battery and climate entities no longer belong to group devices such as "Switches" or "Water", so names no longer start with the group name. Automations and scripts that use one of those devices stop working until you choose the entity instead. LibreCoach shows a notification with the steps.
- If "Preserve Node-RED Flow Customizations" is turned on, LibreCoach keeps your current flows, so the naming and automation changes in this release do not apply

🛠️ Improvements

- Node-RED's Home Assistant nodes are updated to 0.89.1
- The Node-RED editor may show a "Home Assistant Data Migration" message. LibreCoach does not use that data, so you can choose "Ignore for now"

🐛 Fixes

- Exporting and importing a configuration no longer repeats the device name in entity names on Home Assistant 2026.11 and newer
- The AI dashboard prompt includes switches you renamed on Home Assistant 2026.11 and newer
- A light you rename to "Desk Light" shows as "Desk Light" instead of "Switches Desk Light"

### 1.7.6 (Dec 20, 2026)

🛠️ Improvements

- Node-RED's Home Assistant nodes are updated to 0.87.0

🐛 Fixes

- Lights on dimmer controllers that report only brightness, such as KIB systems, now show their on, off and brightness state in Home Assistant instead of freezing or never appearing
- The Hughes Shore Power Relay switch shows the relay open on 50A Gen 2 Watchdogs when an over-current or lost-neutral trip opens it

### 1.7.5 (Dec 3, 2026)

🐛 Fixes

- The LibreCoach BLE integration no longer triggers Home Assistant's "Deprecated use of the Supervisor API token" repair. It checks whether the LibreCoach app is still installed through Home Assistant's Supervisor connection, which keeps working after Home Assistant 2027.6.0.
- Home Assistant no longer logs "Failed to load services.yaml for integration: librecoach_ble" at startup
- The Supervisor no longer warns that LibreCoach uses the deprecated `config` map option, and the app's startup log no longer prints an s6-overlay user bundle deprecation warning
- Node-RED's Home Assistant nodes are updated to 0.83.0 with a patched JSONata library, which closes the published JSONata code-execution advisories
- Node-RED no longer logs an entity registry connection error when it starts before Home Assistant, for example after a host reboot

### 1.7.4 (Dec 2, 2026)

🛠️ Improvements

- The Location sensors recover on their own after Home Assistant restarts, instead of staying unavailable until the coach moves or the app restarts
- The Location sensors keep their last known city, state, timezone and elevation while the location source is unavailable
- The Hughes Shore Power Relay switch shows when the relay has been switched off on 50A Gen 2 Watchdogs. It does not show the relay open during the Watchdog's startup delay.
- Configuration exports, dashboard prompts, CAN recordings and the import page open behind your Home Assistant login. LibreCoach keeps no files in the public `www` folder and removes the ones it left there, which clears Spook's warning about files reachable without authentication. A download link works for an hour after its notification appears, and exports are deleted after a day.

🐛 Fixes

- LibreCoach starts after a Home Assistant host reboot instead of aborting when the Supervisor is not ready to start Node-RED yet
- The startup log no longer prints a bashio deprecation warning
- Hughes Gen 2 Watchdogs no longer show impossible Line 2 voltage, current or power from a corrupted reading. Line 2 shows unknown until a valid reading arrives.
- The Hughes cumulative energy total no longer dips when Line 2 data is missing, which Home Assistant recorded as a meter reset
- A Hughes Power Watchdog no longer drops a reading that arrives split across two Bluetooth packets, and no longer shows Line 2 readings left over from before a reconnect
- Choosing Auto as the fan setting for a Micro-Air zone in Furnace or Gas Heat mode no longer snaps back to the previous setting
- CAN recording exports give the recording start time in the coach's own time zone instead of US Eastern time

### 1.7.3 (Oct 8, 2026)

🛠️ Improvements

- Micro-Air thermostats report each zone's current HVAC action: cooling, heating, drying, fan, idle or off
- The Hughes Shore Power Relay switch shows the relay's actual state on 30A Gen 2 Watchdogs. On 50A Watchdogs, which do not report relay state, it shows the last command sent.

### 1.7.2 (Sep 24, 2026)

🛠️ Improvements

- Gen 2 Hughes Power Watchdogs now report power factor for each line
- Hughes Power Watchdog readings display at a sensible precision instead of four decimal places
- A Hughes Power Watchdog reconnects within seconds when shore power returns, instead of after up to five minutes

🐛 Fixes

- The Hughes Neutral Monitoring switch shows the Watchdog's actual setting, and Neutral Problem reports a lost neutral instead of turning on when monitoring is bypassed
- Removed the Hughes Relay Status sensor, which did not reflect the relay: Gen 2 Watchdogs do not report relay state. The Shore Power Relay switch shows the last command sent.
- Hughes cumulative energy and combined power no longer show long decimal tails
- A water heater element that is switched off no longer reports an under-current fault

### 1.7.1 (Sep 16, 2026)

🐛 Fixes

- Thermostats whose first zone is numbered 0 now appear in Home Assistant.

### 1.7.0 (Sep 2, 2026)

✨ New

- TM-102 input modules now expose their RV-C digital inputs as binary sensors
- Improved device names by using reported product information

🛠️ Improvements

- Starting the generator now registers demand with the AGS, so the AGS honors its own Quiet Time
- The AI dashboard prompt omits diagnostic-only entities, keeping generated dashboards focused on useful coach controls and status
- Importing a configuration reports its result instead of leaving the page showing progress indefinitely
- Configuration export download links now work on any Home Assistant address and port, instead of only the default one
- A Node-RED add-on that is installed but was never configured or started is adopted automatically
- Migration notifications are limited to stored records that need your attention and clear themselves when the issue no longer exists

🐛 Fixes

- Installing Node-RED on a new system no longer fails when the download takes longer than 30 seconds
- Transfer switches that stop reporting become unavailable instead of retaining stale source and electrical readings
- Two RV-C devices that share a source address no longer collapse into one, so each keeps its own entities
- Lights that report their state through a dimmer no longer refuse commands when an older installation also recorded them as component drivers
- Configuration exports retain the RV details entered on the export page

Plus a number of smaller improvements and fixes throughout.

### 1.6.0 (Aug 21, 2026)

✨ New

- Automatic transfer switch support: RV-C enabled transfer switches now report which source is in use. Sources are labeled Generator and Shore where the coach reports them.
- Victron alarms that report warning separately from alarm now appear as problem sensors
- Supported Gen 2 Hughes Power Watchdogs now expose per-line electrical and fault diagnostics, stored error history, neutral monitoring, shore-power relay control, and backlight control

🛠️ Improvements

- Tank levels hold steady: a tank sitting on a sender boundary no longer flips back and forth
- Redundant prefixes removed from LibreCoach system entity names
- Victron entities keep their identity when a GX service restarts
- Further refined Victron rounding to keep readings at a sensible precision

🐛 Fixes

- Micro-Air diagnostic entities no longer duplicate on multi-zone thermostats
- Furnace commands now reach the furnace
- Dimmers no longer report on while their actual state is unknown
- Generator engine load now reports the correct percentage
- Sensor faults and out-of-range readings across RV-C entities now show as unavailable instead of implausible numbers
- More reliable address claim and RV-C polling, which improves how consistently devices answer on the bus

### 1.5.2 (Aug 19, 2026)

Released with an incorrect version number and superseded by 1.6.0. It carried new
features, which make it a minor release rather than a patch. Everything it
contained is listed under 1.6.0 above.

### 1.5.1 (Aug 8, 2026)

🐛 Fixes

- Victron readings are now rounded to a precision appropriate for their metric to prevent database bloat.

### 1.5.0 (Aug 2, 2026)

> ⚠️ **Some Victron sensors changed type:** Victron readings that are only on or off, such as alarms and shore power connected, now use `binary_sensor` entity IDs instead of `sensor.` Dashboards and automations that reference them need to be updated after upgrading.

✨ New

- Additional Victron measurements, including battery, solar, inverter/charger, and generator current, plus more AC power readings
- Victron custom device names set on the GX are now used in Home Assistant, making multiple devices of the same type easier to tell apart

🛠️ Improvements

- MQTT delivery is more dependable for Home Assistant discovery, states, and commands
- Improved Aqua-Hot status reporting for both native and Silverleaf-interfaced systems
- Victron battery time-to-go now reports in hours, and reports unavailable when the GX is not calculating a remaining time
- Entities recover on their own after an MQTT reconnect instead of staying unavailable until a restart

🐛 Fixes

- Corrected RV-C decoding across several entities; unavailable and out-of-range readings now display correctly
- Victron entities no longer freeze at their last reading when a value is missing or non-numeric

### 1.4.1 (Jul 11, 2026)

🐛 Fixes

- corrected AquaHot water temperature and coolant temp display
- fixed AquaHot electric-only operation toggle
- rounded generator coolant temperature to a whole °F

### 1.4.0 (Jul 10, 2026)

✨ New

- Add additional Victron entities:
  - battery time-to-go, consumed amp-hours, and low-voltage alarm
  - solarcharger yield today
  - MultiPlus alarms and shore power connected states
  - MultiPlus Charge Power, Inverter Power and Total Output Power

🛠️ Improvements

- Improve Aqua-Hot 100/200 series support, including quiet mode and interior heating priority state confirmation
- Victron sensors now publish friendly labels such as `Inverting` and `Ok`
- Victron energy sensors now publish `total_increasing` state class for Home Assistant energy tracking

🐛 Fixes

- Micro-Air fan modes now map manual/cycled high and low values correctly
- Micro-Air heat source presets and optimistic updates now better match supported device capabilities

### 1.3.3 (Jun 28, 2026)

🐛 Fixes

- Persist DC_DRIVER based lights dimmer capability

### 1.3.2 (Jun 27, 2026)

🐛 Fixes

- DC dimmer capability now self-heals if it fails to report correctly

### 1.3.0 (Jun 26, 2026)

> ⚠️ **Victron entity naming update:** Entity names were restructured to correctly
> handle multiple devices of the same type. If your dashboards, automations, scripts,
> scenes, or templates reference Victron entity IDs directly, they will need to be
> updated after upgrading.

✨ New

- Hughes Power Watchdog Bluetooth integration
- Generator start/stop via HA switch entities, with run-status and fault sensors

🛠️ Improvements

- Victron entities report unavailable when the GX device is offline instead of showing stale values
- Victron integration correctly handles multiple devices of the same type
- RV-C entities report unavailable when the CAN interface is offline instead of showing stale values
- Enabling or disabling an integration no longer restarts HA just to release Bluetooth devices
- Improved AI dashboard prompts and entity exports

🐛 Fixes

- Dimmer and light state persists correctly across upgrades
- Integration state now survives a Node-RED reinstall
- GeoBridge startup and RV-C network time-sync are more reliable
- BLE monitoring no longer blocks HA startup or shutdown
