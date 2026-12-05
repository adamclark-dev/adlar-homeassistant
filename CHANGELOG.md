# Changelog

All notable changes to this integration are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.9.1] - 2026-12-04

### Changed

- Heating hub: when none of the radiator valves reports its position, the panel shows one
  warning ("Your TRVs don't report valve position, so demand is based on room temperatures")
  instead of one per room. Rooms are still listed separately when only some valves report it.
- Heating hub: rooms created from areas only take climate entities that look like **radiator
  valves**: they report a valve opening, their device model or name says TRV / radiator /
  valve, or they come from a Zigbee / Z-Wave / Homematic bridge (ZHA, Zigbee2MQTT, Z-Wave JS,
  deCONZ, Homematic, FRITZ!). Wall thermostats such as Nest, ecobee or Honeywell, and climate
  entities that can cool, are no longer added. At the next sync a wrongly added thermostat is
  removed from its room (a room left without TRVs is removed). Hand-picked TRVs are unaffected.
- Heating hub: a radiator valve whose setpoint writes fail is retried after 1, 2, 4 … up to
  30 minutes instead of every minute; it is retried right away when it reports a new mode or
  setpoint. Only the first failure is logged as a warning, and the panel shows *A radiator
  valve does not respond* (`trv_not_responding`) until a write succeeds.

### Added

- Repair issue **Heating curve overrides adaptive control** while adaptive control applies its
  setpoint and the heat pump's own heating curve (H1–H8 / L1–L8) is active: the heat pump then
  overwrites the setpoint within seconds. It tells you to set *Heating curve* to *Off* and, for
  weather compensation, to use the *Positional* mode with *Copy once into the app curve*. The
  Heating panel shows the same warning (`heating_curve_active`).

### Fixed

- **SCOP** no longer samples one instantaneous COP per hour. COP values only arrive while the
  compressor runs, so with a cycling compressor almost every sample was taken in the first
  minute after a start, when the COP is still low (SCOP far too low). Each clock hour is now
  one energy-weighted value (heat ÷ electricity of all COP results of that hour); hours with
  less than 0.05 kWh (or, without a power measurement, less than 10 minutes of running) are
  skipped. The SCOP history collected so far is cleared once on upgrade; the rolling COP is
  kept.

## [0.9.0] - 2026-12-04

### Added

- Heating hub **rooms from Home Assistant areas**: every area with a radiator valve (TRV)
  becomes a room automatically (setting *Create rooms from areas automatically*, on by default).
  Such rooms **follow their area**: TRVs, temperature and window sensors and valve entities are
  kept in sync when devices move between areas (debounced after area / device / entity registry
  changes), the room follows an area rename unless you renamed it, and it is removed when the
  area is deleted or has no TRVs left. Temperatures, mode, schedule and learning are never
  changed by the sync. TRVs of RoomMind / Better Thermostat and TRVs of other rooms are skipped.
- Room editor: *Follow area* switch and a *From area* badge; editing a device switches following
  off. Settings: an *Areas* list with **Sync now**, **Don't manage** and **Manage again**.
- Deleting a room linked to an area marks the area *Don't manage* so it is not recreated;
  switching *Follow area* on for a room of that area manages it again.
- **Hot water in the Heating panel**: a Fjord set up next to the Aurora gets a read-only *Hot
  water* card on the overview (tank and setpoint, mode, compressor / heater / defrost, fault,
  power, energy and cost today, hot water COP, device link) and a section on the Insights screen
  (tank vs setpoint, daily energy and cost). The hub never controls the Fjord. Status field
  `water_heaters`, pushed when the Fjord updates.
- Websocket commands `hub/areas/sync` and `hub/areas/exclude`; `room/save` accepts
  `follow_area`; config `excluded_areas`, setting `auto_rooms`, status `areas`, warning
  `too_many_rooms` (more than 50 rooms).

### Changed

- Hub storage version 4: existing rooms keep their hand-picked devices (`follow_area: false`).
- `hub/area/suggest` no longer suggests RoomMind / Better Thermostat climate entities.

## [0.8.0] - 2026-12-04

### Added

- Heating hub **learning**: every room learns its heat-up rate (°C/h) from real heat-ups, as a
  function of the indoor − outdoor temperature difference, with a confidence (low / medium /
  high). New diagnostic *Heat-up rate* sensor per room; **Reset learning** in the panel.
- **Pre-heat (optimum start)**: auto rooms start heating before a comfort period so they are
  warm at its start (effective mode *preheat*, at most the *max pre-heat time* early), with a
  per-room accuracy log of the last 20 comfort starts. Room climate attribute `preheat_active`.
- **Price-aware heating** (opt-in): from the hourly electricity prices, cheap hours raise
  comfort / pre-heating rooms a little and may start pre-heat earlier; expensive hours lower
  eco / away rooms (never below 12 °C or the holiday temperature). Comfort is never reduced.
- **Insights** in the panel: room temperature vs target, calling, pre-heat and valve charts
  (24 h / 7 d), house demand, flow adjustment and heat pump temperatures, daily energy and cost,
  and every room's learned rate, all from Home Assistant's recorder.
- Websocket commands `hub/room/insights` and `hub/learning/reset`; status fields for learning,
  pre-heat, price adjustment, accuracy, price level and the entity ids the panel charts.

### Changed

- Hub storage version 3: rooms start with no learned samples.

## [0.7.0] - 2026-12-04

### Added

- Heating hub **schedules**: room mode *auto* follows a week schedule of comfort periods (up to
  six per day, eco outside them), evaluated in local time (DST safe). New *Schedule* screen in
  the panel with copy-day and copy-to-rooms.
- **Presence**: person / device tracker / occupancy sensors; after the away delay, rooms that
  follow presence use the away temperature, never above their scheduled / manual target
  (unknown / unavailable counts as home). *Someone
  home* binary sensor.
- **Holiday mode** (every room at the holiday temperature, optionally until a date-time):
  *Holiday mode* switch, panel toggle and action.
- **Overrides**: the panel's +/−, the room climate's temperature and the new action override a
  room's target or mode until the next schedule change, for 2 h / 4 h, or permanently.
- Room climate: HVAC mode *auto*, attributes next change, override end and effective mode.
- Actions `adlar_heatpump.hub_set_override`, `hub_clear_override`, `hub_set_holiday`;
  websocket commands `hub/room/override` and `hub/holiday/set`; status fields for schedules,
  overrides, presence, holiday and a `config_version`.

### Changed

- The room climate's temperature now sets an override instead of changing the comfort / eco
  temperature (edit those in the room editor).
- An open window now ranks above a room switched off in the effective mode (no heating either
  way).
- Hub storage version 2: existing rooms keep their manual mode and get an empty schedule.

### Fixed

- Removing the integration while the hub has space heating switched off switches it back on.
- Stopping or reloading the hub closes the panel's status subscription; the panel subscribes
  again and reloads the configuration, which it also does when the configuration changes
  elsewhere (e.g. from an entity).

## [0.6.0] - 2026-12-04

### Added

- Aurora: **heating hub** with a *Heating* sidebar panel. Define rooms with TRVs, an optional
  room temperature sensor, window sensors and comfort / eco temperatures; the hub sets the TRVs
  (with TRV temperature compensation), pauses them while a window is open, supports a timed
  boost, computes each room's call for heat, the house heat demand and the demand room, and
  switches space heating off and on (minimum run and off times, hot water kept).
- Valve-led flow control: with Zigbee TRVs that report their valve opening, the hub raises the
  flow temperature when a valve is fully open and its room is still cold and lowers it when all
  valves throttle. It feeds adaptive control as an input (weighted room temperature and target,
  plus the flow adjustment) instead of writing the setpoint itself.
- Entities: per room a climate entity (presets comfort / eco / boost), *Calling for heat*,
  *Window open* and *Valve*; on the heat pump *Heating hub* switch, *Heat demand*, *Demand room*
  and *Flow adjustment*. Events `hub_heat_off` / `hub_heat_on`.
- Websocket API `adlar_heatpump/hub/...` used by the panel; diagnostics include the hub
  configuration and status.

## [0.5.0] - 2026-12-03

### Added

- Aurora II: option *This heat pump heats a hot water tank* (new *Installation* options section,
  on by default). Turned off, the hot water entities (water heater, tank temperature, hot water
  curve, hot water estimate sensors) are not created and their entity registry entries are
  removed, the hot water options are hidden, the operating mode select no longer offers the modes
  with hot water and climate mode changes never switch hot water on. Nothing is written to the
  heat pump when the option changes; turning it on again restores the entities.

## [0.4.0] - 2026-12-03

### Added

- Fjord: hot water efficiency estimate per compressor heating cycle, from the tank temperature
  rise, the tank volume and the reported compressor and heater energy. New sensors *Hot water
  COP (last cycle)*, *Hot water COP (7 days)* and *Hot water heat delivered*. Cycles in which the
  electric heater ran, hot water was clearly drawn, or data was missing are not counted.
- The integration finds the heat pump again when its IP address changes: after repeated
  connection errors it listens for the unit's broadcast on the local network (at most once per
  10 minutes), reconnects at the new address and stores it. This also runs once at startup when
  the stored address does not answer.
- Repairs: a warning when the heat pump has been unreachable for 30 minutes and was not found on
  the local network, with network and Docker tips.
- Diagnostics: rediscovery counters and last result, and the hot water COP state.

## [0.3.0] - 2026-12-03

### Added

- Fjord: heater, compressor and total power sensors (average of the last 15-minute energy
  interval). The measured power, hourly cost and daily cost now work on the Fjord once an
  electricity price entity is set.
- Octopus Energy prices: select the electricity current rate sensor and today's and tomorrow's
  rates are read from its day-rates events. Export and gas entities are rejected.
- "Cheap hours" binary sensor, on during the cheapest hours of the day (number of hours and
  one block or separate hours in the options), plus a blueprint that heats hot water in the
  cheap hours.
- Repairs: a warning when the Fjord heats with the electric heater only for 30 minutes, with a
  fix that enables the heat pump; an error while the Fjord compressor stopped to protect itself
  or the Aurora reports a fault.
- Fjord: "Start disinfection" button and "Last disinfection" sensor.
- Hot water estimate: available litres, showers and stored energy, with tank and shower settings
  in the options.

### Changed

- The integration is now called "Adlar Heat Pump" (without "(Tuya local)").
- Fjord: the fault sensor is now "Last fault" with readable fault names, and a
  `fault_detected` event fires when a new fault is logged. The "Fault" problem sensor now
  turns on when the compressor stops on low pressure, high pressure or a sensor fault.
- Fjord: readable names for the compressor, electric heater, disinfection, auxiliary, fan and
  pump states; the electric heater running sensor is also on in the two backup modes.
- Fjord: differentials, PV settings, probes, the diagnostic states and the raw disinfection
  switch are hidden by default on new installations.
- State-dependent icons for the heater, compressor, defrost, disinfection and fault entities.

## [0.2.1] - 2026-12-03

### Changed

- Fjord: the electric heater state now shows "Heating" instead of "MA", and the electric heater
  running sensor turns on while the heater is heating.

## [0.2.0] - 2026-12-03

### Added

- Sign in with Smart Life / Tuya Smart during setup: scan a QR code, pick the heat pump and the
  device ID, local key and IP address are filled in for you. Reconfigure offers the same sign-in
  to fetch a new local key.

### Changed

- Installation instructions now describe the Home Assistant Marketplace.

## [0.1.0] - 2026-12-02

### Added

- First release as a native Home Assistant integration (Marketplace custom repository), ported from the
  Homey app *Adlar Castra Heatpump* v3.13.4.
- Local Tuya connection (protocol 3.3, 3.4, 3.5 or auto-detect) with push updates, heartbeat,
  periodic full refresh and automatic reconnect.
- Models: Aurora II (Tuya), Fjord Pro and Fjord I/II (experimental).
- Climate, water heater, sensor, binary sensor, select, number, switch and button entities.
- Smart features for Aurora II: COP (several methods), rolling daily/weekly/monthly COP and SCOP,
  energy and cost tracking, dynamic electricity prices, learning building model and insights,
  weather-forecast advice, wind and solar correction, defrost statistics, performance report and
  adaptive setpoint recommendation with an opt-in switch to apply it.
- Source entities in the options flow replace the Homey "receive external value" flow cards.
- `adlar_heatpump_event` bus events (types equal the former Homey trigger ids) and integration
  actions for external values, prices and the calculators.
- Diagnostics (credentials redacted), repair issue for an invalid local key, reconfigure flow.
- Translations: English, Dutch, German and French.
