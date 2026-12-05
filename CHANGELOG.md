# Changelog

All notable changes to this integration are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.13.0] - 2026-12-05

### Added

- **TRV strategy *Limiter*** (heating hub setting *Radiator valves*, `trv_strategy`: `regulate`
  (default, unchanged) or `limiter`; `trv_limiter_offset_c`, 0.5–4 °C, default 1.5). With the
  limiter, every heating room (comfort, eco, pre-heat, boost or override) gets the setpoint the
  hub would write anyway (including the TRV compensation) plus the offset, clamped to the TRV's
  maximum: the radiator valves stay open and only close when a room is warmer than its target by
  the offset, so the heat pump's water temperature keeps the house warm instead of closing
  valves forcing hotter water. Off rooms, open windows, away and holiday are unchanged; room
  demand still comes from the room temperature against its target. Room status `trv_strategy`.
- **Hot water schedule for Fjord water heaters** (setting *Hot water*, shown when a Fjord is set
  up; `dhw_schedule`: `off` (default) or `cheap`). In every cheap period of the hub's price
  levels (including Octopus dispatches) the hub switches the Fjord's heat pump on with the target
  *Hot water target* (`dhw_target_c`, 40–60 °C, default 50) and off again at the end; the
  electric heater only with *Also use the electric heater* (`dhw_allow_heater`) or on the
  legionella night. *Weekly legionella heat-up* (`dhw_legionella`, on; `dhw_legionella_day`,
  Sunday; `dhw_legionella_c`, 55–65 °C, default 60): the first cheap period that starts on that
  day heats to the legionella temperature with the heat pump (up to 63 °C) and the electric
  heater, at most once in 6 days. *Top up below* (`dhw_topup_below_c`, 0 = off, else 25–45 °C):
  outside cheap periods a colder tank is heated with the heat pump only, to 5 °C above it. Writes
  go through the Fjord's own connection, only when a period starts and only for values that
  differ; a change on the unit mid-period is respected until the next period. With the schedule
  off, the hub disabled or unloaded the Fjord is left as it is. Hub status
  `water_heaters[].schedule` (`state`: `cheap_heating`, `waiting`, `topup`, `legionella`, `off`;
  `next_start`, `target`, `user_override`); the hot water card shows *Next heat: 23:30 to 50 °C*,
  *Heating (cheap rate)* or *Top-up*.
- Setting *Car charging* (`dispatch_charging_entity`: automatic, none or a `binary_sensor`).

### Changed

- **Octopus dispatch only counts when it really is cheap.** Octopus bills a dispatch at the
  off-peak rate only while the car smart-charges; bump / boost charges are billed at peak. A
  running dispatch whose planned item has a source containing `boost` or `bump` (e.g.
  `bump-charge`) is ignored, and so is a dispatch while the car charging entity is not on
  (automatic: the single `battery_charging` binary sensor, the Tesla Wall Connector first; phones
  are never picked; none found = not required). Planned bump / boost windows no longer count for
  pre-heat. Price status `dispatch_ignored_reason` (`boost` / `not_charging`) and
  `charging_entity`.

### Notes

- The hub never starts or stops the Fjord's own disinfection program (its temperature and hold
  time are set on the controller and are not readable locally, and switching it off would abort a
  running cycle); while it runs, the end-of-period writes wait until it has finished.
- Turn off automations that switch the Fjord heat pump when you use the hot water schedule.
- No hub Store version change (the new settings take their defaults; the schedule state is an
  optional `dhw` key).

## [0.12.1] - 2026-12-05

### Changed

- **The heating hub no longer works as an on/off thermostat.** Space heating stays on at low
  power while the rooms are at target (adaptive control lowers the water setpoint and the unit
  modulates down) instead of being switched off whenever no room calls for heat, which made the
  heat pump restart hard at high compressor frequency and 44–48 °C flow. It is switched off only
  when every heated room with a known temperature is at least *Switch-off margin*
  (`heat_off_margin_c`, 0.2–2 °C, default 0.5) above its target continuously for *Switch-off
  delay* (`heat_off_delay_min`, 5–240 min, default 30), or when the outdoor temperature is at or
  above *No heating above outdoor* (`heat_off_outdoor_c`, 10–25 °C, default 16) and no room
  calls. The minimum run / off times and the cycle guard are unchanged.

### Added

- Setting *Switch heating off as soon as rooms reach target* (`heat_off_when_satisfied`,
  default off) restores the previous rule.
- Event `hub_heat_off` reasons `rooms_warm`, `outdoor_warm`, `rooms_off` (no room heated) and
  `satisfied` (previous rule; was `rooms`). Hub status `flow` has `heat_off_rule`, `warm_since`,
  `heat_off_by_hub` and `heat_off_reason`; the house card shows *Heating off: all rooms warm* /
  *Heating off: warm outside*.

## [0.12.0] - 2026-12-05

### Added

- **Load shifting (heating hub, price-aware heating).** Price levels follow the price source's
  own resolution: Octopus half-hour rates are no longer averaged per clock hour, so on
  Intelligent Go the cheap period is exactly 23:30–05:30 (before, 23:00–23:30 and 05:30–06:00
  counted as cheap and were heated at the peak rate). New `price_slots` on the smart manager;
  sources with hourly prices behave as before.
- The hub sends its weighted price adjustment to adaptive control as a target shift
  (`price_shift_c`): in the positional modes the water setpoint rises at once through the basis
  feed-forward and the PI integral is held (new hold reason `price_shift`), so a cheap-rate boost
  no longer winds up the integral and overheats the house in the morning. With the price
  optimizer on, the larger of the two shifts is used, never their sum.
- *Comfort dip in expensive hours* (`price_comfort_dip_c`, 0–1 °C, default 0 = off): comfort
  rooms may drop in expensive periods, never below their eco temperature and never during
  boost, pre-heat or an override.
- **Octopus Intelligent dispatch** (`dispatch_entity`: automatic, none or an entity): while the
  Octopus Energy `binary_sensor.*_intelligent_dispatching` entity is on the price level is
  *cheap* (source `dispatch`); its planned dispatches count as cheap for pre-heat.
- Hub status `price` has `source` (`tariff` / `dispatch`), `boost_c`, `until` and
  `dispatch_entity`; the house card shows *Storing heat (cheap rate) until HH:MM* or
  *Octopus dispatch: cheap until HH:MM*.

### Changed

- *Cheap-hour boost* (`price_preheat_c`) goes up to 2.0 °C (was 1.0); a room is raised to at
  most comfort + the boost. The default stays 0.5 °C; 1.0–1.5 °C suits heavy houses.
- The hub re-evaluates exactly when the price level changes (e.g. at 23:30).
- Hub Store version 7 (no data change; the new settings take their defaults).

## [0.11.0] - 2026-12-05

### Added

- **Energy-based COP.** A new energy ledger books, every 30 seconds, the electricity the heat
  pump uses (always: running, standby, defrost) and the heat it delivers (Aurora: flow × 4.186 ×
  outlet − inlet while the compressor runs, negative during a defrost; COP × power as an
  estimate without a flow reading; Fjord: the accepted hot water cycles), per hour for 35 days.
  New sensors *COP (24 hours / 7 days / 30 days)* = heat ÷ electricity incl. standby and
  defrost (cooling excluded; unavailable below 0.1 kWh), *Space heating COP* and *Hot water COP
  (7 days)* on an Aurora with a hot water tank, and *Heat produced* (kWh, `total_increasing`,
  for the Energy dashboard). The existing COP, daily / weekly / monthly COP and SCOP sensors are
  unchanged.
- **System COP** (*System COP 24 hours / 7 days / 30 days*, on the first Aurora): every Adlar
  heat pump that measures heat together, plus the new source option *Extra power of the heating
  system* (power sensors such as circulation pumps or a backup heater).
- Weekly report and Insights use the ledger: the week's COP and heat (standby and defrost
  included), space heating / hot water COP, system COP, standby electricity and a COP per day;
  the Insights tab gets an *Efficiency (COP)* card with a COP-per-day chart. New websocket
  command `adlar_heatpump/hub/cop` (`days` 1–35). Weeks before the upgrade keep the old figure.
- Diagnostics include a ledger summary and the system COP.
- Heating hub: the *Radiator valve does not respond* warning shows since when and when the TRV
  was last heard of (*last seen* from a Zigbee2MQTT last-seen sensor, else *last report* of the
  climate entity).

### Changed

- The TRV write back-off is saved (hub Store version 6): a restart during an outage no longer
  logs the first-failure warning again; only an outage that starts after a successful write does.
- The COP history Store is version 3 (the ledger is added empty; it starts counting at the
  upgrade).
- The weekly report summary says "COP" instead of "SCOP".
- The COP sensors (24 hours / 7 days / 30 days, heat produced, system COP) are republished every
  5 minutes, not on every 30-second ledger step, to keep state writes and recorder rows down.

### Fixed

- **Compressor running state on the Aurora.** DPS 27 (*Compressor*) can stay on while the
  compressor is stopped (seen on a live unit: on all day while the frequency dropped to 0 Hz
  between runs). "Compressor running" is now the compressor frequency > 0 whenever the device
  reports a frequency, and DPS 27 only without one, everywhere it is used: the heating hub's
  compressor starts and the cycle guard (it reported 0 starts and could never engage), the daily
  statistics' starts and run times (weekly report), the energy ledger's running / heat gating,
  the rolling COP and its idle tracking, the building model, the performance report and the
  climate entity's action (idle instead of heating between runs). The *Compressor* binary sensor
  still shows DPS 27 as the device reports it.

## [0.10.0] - 2026-12-05

### Added

- Heating hub: **room sensor in the TRVs**. Radiator valves that accept an external temperature
  (Sonoff TRVZB on ZHA or Zigbee2MQTT) get the room sensor's temperature (on a 0.2 °C change and
  at least every 30 minutes) and regulate on it instead of their radiator-side reading; their
  setpoint compensation is off meanwhile. A stale or unavailable sensor, room off, the new room
  setting *Use room sensor in the TRVs* off, the hub off or unload switch them back to their own
  sensor. On by default for rooms with their own temperature sensor.
- Heating hub: **cycle guard** (on by default, settings *Fewer short cycles*). After three
  compressor runs in a row shorter than the minimum run time, while every room is within 0.3 °C
  of its target, space heating stays off at the end of the next run until a room drops 0.3 °C
  below target or *Longest hold* (60 min) passes. The house card shows compressor starts (24 h),
  median run and off time and the guard; new diagnostic sensor *Compressor starts (24 h)*.
- Adaptive control: **self-tuning heating curve** (option *Self-tuning heating curve* in the
  adaptive section, off by default; positional modes with the app curve). Every representative
  control cycle records the positional integral and the outdoor temperature (hourly, 14 days).
  Just after local midnight the app curve moves by half the mean integral of the last 3 days
  (when it is at least 0.5 °C) and, with 7 days of data and 4 K of outdoor spread, rotates by
  half the fitted integral slope; at most 1 °C per point per day, within the app-curve limits,
  bumpless (the integral takes over the change), and never lowered after a day on which a room
  was more than 0.5 °C too cold for over an hour. Changes are written to the options, fire the
  event `heating_curve_tuned` and are logged (last 30; last one in the adaptive status). The two
  app-curve options now take tenths of a degree.
- **Weekly report** (new *Report* tab in the Heating panel, websocket `adlar_heatpump/hub/report`
  with `weeks_back` 0–7): the last 7 days against the 7 before: SCOP (energy-weighted), cost,
  cost per kWh of heat, share of electricity in cheap hours, flow / return / outdoor
  temperatures, compressor starts per day, defrost minutes, comfort per room, heating curve
  changes, Fjord hot water (COP, electric heater share) and one recommendation (comfort first).
  Daily statistics are kept for 60 days in a new Store `adlar_heatpump.<entry_id>.stats`.
  Delivery in the hub settings (*Weekly report*: nobody, a Home Assistant notification or a
  `notify.*` action; day and time, default Sunday 18:00) with the event `weekly_report`. A
  delivery missed while Home Assistant was down is sent up to 12 hours late; at most one report
  is sent in six days (also after changing the day or time).

### Changed

- Smart state Store version 1.2 (self-tuning curve state); migrated automatically.

### Fixed

- Heating panel *Insights* was very slow on a slow recorder (20–40 s): the trend charts (heat
  demand, flow adjustment, flow / return / outdoor temperature, Fjord tank sensors) now read
  long-term statistics (5-minute means for 24 hours, hourly means for 7 days) instead of raw
  history, which is only used for sensors without statistics. Every chart appears as soon as its
  own data arrives, and the results are cached for the browser session: switching tabs and
  coming back is instant, with a background refresh every 5 minutes. Daily bars never read days
  of raw history any more: a sensor without daily statistics shows today only, with a note.
- Energy per day and the hot water card's *energy today* used the *External energy today*
  sensor, which stays 0 without an external power meter. Without one they now use the heat
  pump's own counters (Aurora: *Energy today*; Fjord: the energy total, daily change from its
  statistics); the weekly report's daily statistics follow the same rule.
- *Energy cost today* had no long-term statistics (no state class): it is now `total` with
  `last_reset` at the daily reset, so the cost bars come from statistics.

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
