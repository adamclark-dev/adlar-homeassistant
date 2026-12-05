# Adlar Heat Pump for Home Assistant

[![Marketplace: custom repository](https://img.shields.io/badge/Marketplace-custom%20repository-41BDF5.svg)](https://hacs.xyz/docs/marketplace/)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)

A native Home Assistant integration for Adlar heat pumps that talks to the device over the
**local Tuya protocol** (no cloud at runtime). Besides plain monitoring and control it brings the
"smart" features of the original Homey app: COP/SCOP calculation, energy and cost tracking,
dynamic-price awareness, a learning building model with insights, weather-forecast advice and
adaptive setpoint control.

## Supported devices

| Model | Config flow option | Status | Default protocol |
| --- | --- | --- | --- |
| Adlar Castra **Aurora II** (Tuya Wi-Fi module) | Aurora II (heat pump) | Supported, all smart features | 3.3 |
| Adlar **Fjord Pro** hot water heat pump (Tuya product `f18e1s`) | Fjord Pro | Supported, energy tracking | 3.5 |
| Adlar **Fjord I/II** hot water heat pump | Fjord I/II (experimental) | Experimental, same schema as Fjord Pro | 3.5 |

Modbus models (Aurora II/III over RS485) are not supported by this integration.

For the Fjord models only the data points the device actually reports in its first status
response become entities; unconnected temperature probes (value `-1000`) show as unavailable.

## Requirements

- Home Assistant **2026.11** or newer.
- The heat pump on the same network as Home Assistant, ideally with a fixed IP (DHCP reservation).
- The device's **Device ID** and **Local key**: the integration can read them from your Smart
  Life / Tuya Smart account during setup (see below).

## Installation

Since Home Assistant 2026.11, HACS is built in as the **Marketplace** (Settings → Marketplace),
and the separate HACS integration can no longer be installed. This repository is not in the
public catalog yet, so add it as a custom repository or install it manually.

### Marketplace (recommended, you get update notifications)

1. Go to **Settings → Marketplace** and accept the one-time warning.
2. Add `https://github.com/adamclark-dev/adlar-homeassistant` as a custom repository with type
   **Integration**. Adding custom repositories requires linking a GitHub account to the
   Marketplace.
3. Install **Adlar Heat Pump** and restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration** and search for *Adlar*.

### Manual

1. Copy the `custom_components/adlar_heatpump` folder from this repository into
   `/config/custom_components/` on your Home Assistant (for example with the File editor or
   Samba app, or `scp`).
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and search for *Adlar*.

With a manual install you won't get update notifications: repeat step 1 for each new version.

### Home Assistant 2026.10 or older

This integration needs 2026.11 or newer. Update Home Assistant first. On older versions the
classic HACS (**HACS → ⋮ → Custom repositories**) would show the repository, but the
integration won't load.

## Getting the Device ID and Local key

You don't need to look them up yourself: the integration can read them from your **Smart Life**
or **Tuya Smart** account during setup. The cloud sign-in is used only once, to fetch the details;
the login is not stored and the heat pump is controlled locally afterwards. No Tuya developer
account is needed.

**Before you start:** the heat pump must be paired with the **Smart Life** or **Tuya Smart** app.
The sign-in only works with Smart Life / Tuya Smart accounts. If the heat pump is paired with the
Adlår app or another brand (white-label) app, the sign-in fails with a "designated app" message:
reset the heat pump's Wi-Fi and pair it with Smart Life instead (this will probably remove it
from the brand app), or enter the details manually.

1. In the Smart Life / Tuya Smart app, go to **Me → ⚙️ Settings → Account and Security →
   User Code** and copy the code.
2. In Home Assistant, add the integration and choose **Sign in with Smart Life / Tuya Smart**.
   Enter the user code.
3. Scan the QR code with the app (**+** at the top right → **Scan**), confirm the login in the
   app and press **Submit**.
4. Pick the heat pump from the list of devices in your account.
5. The integration searches your local network for the heat pump (up to about 20 seconds) and
   fills in the IP address and protocol version. Choose the model and submit.

If the IP address stays empty, the heat pump's broadcast did not reach Home Assistant, for
example because it is in a different VLAN or Home Assistant runs in a container without host
networking. Enter the IP address yourself in that case.

Tip: give the heat pump a fixed IP address in your router (a DHCP reservation).

The local key changes every time the device is paired again in the app. If that happens, the
integration raises a repair issue. Open the integration, choose **Reconfigure** and sign in again
to fetch the new key (or enter it manually).

### Fallback: Tuya Local

If you prefer not to sign in through this integration, you can read the details with the QR
login of the community [Tuya Local](https://github.com/make-all/tuya-local) integration:
install it from the Marketplace, start its cloud-assisted setup with your user code, pick the
heat pump and copy the **Device ID**, **Local key** and **IP address** shown. Then **cancel** the
flow (these heat pumps usually allow only one local connection), remove Tuya Local and choose
**Enter device ID and local key manually** in this integration.

## Setup

Add the integration (**Settings → Devices & services → Add integration → Adlar**) and choose:

- **Sign in with Smart Life / Tuya Smart** (recommended): fills in Device ID, local key, IP
  address and protocol version as described above, and preselects the model when the product
  name makes it clear.
- **Enter device ID and local key manually**: type host, Device ID, local key and model yourself.

Both end in the same form. Under **Advanced** you can pick the Tuya protocol version (3.3, 3.4,
3.5) or *Auto*, which tries the model's usual version first and then the others. The connection
is tested before the entry is created. Host, local key and model can later be changed with
**Reconfigure** (again with sign-in or manual entry) without losing history.

## Options

**Settings → Devices & services → Adlar Heat Pump → Configure** groups the options in sections
(the Fjord models only show connection, sources, energy prices, energy tracking and hot water):

| Section | What it does |
| --- | --- |
| Connection | Heartbeat interval of the local connection. |
| Installation | Aurora II only: *This heat pump heats a hot water tank* (on by default), see [Heat pumps without a hot water tank](#heat-pumps-without-a-hot-water-tank). |
| Source entities | Other HA entities that feed the smart features: indoor temperature, outdoor temperature, external power meter (W), water flow (L/min), wind speed (km/h), solar power (W), solar radiation (W/m²) and the electricity price entity. |
| COP calculation | Enable COP, force a calculation method, outlier detection and its limits. |
| Adaptive control | Enable adaptive control, control mode (classic or positional), setpoint limits, heating curve, PI tuning, coast mode and the priority weights (comfort/efficiency/cost/thermal). |
| Building model | Learning of thermal mass, heat loss, solar and internal gains; building profile, emitter type, buffer volume. |
| Building insights | Insight generation and minimum confidence. |
| Weather forecast | Open-Meteo forecast for pre-heating/delay advice (location defaults to your HA home). |
| Energy prices | Price-aware control, price calculation (market or all-in with supplier fee, tax, VAT), price thresholds, pre-heat offset, daily cost threshold, block/trend horizons, and the number of cheap hours per day (one block or separate hours). |
| COP optimization | Minimum acceptable and target COP, strategy. |
| Wind correction | Extra heating demand with wind (needs the wind source). |
| Solar radiation | PV size and efficiency to estimate radiation from solar power. |
| Energy tracking | Daily consumption threshold and power thresholds for events. |
| Hot water estimate | Tank volume, cold water temperature, shower temperature, flow and duration for the hot water estimate. |

Source values older than one hour are ignored (indoor temperature restored after a restart stays
valid for four hours).

### Heat pumps without a hot water tank

An Aurora II that only heats (or cools) the house can turn off **Installation → This heat pump
heats a hot water tank**. After saving, the integration reloads and:

- removes the *Hot water* water heater, the *Tank temperature* sensor, the *Hot water curve*
  select and the hot water estimate sensors (also from the entity registry);
- hides the *Hot water estimate* options section;
- drops the modes with hot water (*Hot water*, *Heating + hot water*, ...) from the operating mode
  select, and climate mode changes never switch hot water on.

Nothing is sent to the heat pump when you change the option. If the unit is still in a mode with
hot water, the operating mode select shows it as unknown until you pick another mode. Turning the
option on again brings the entities back with their previous entity IDs.

## Entities

Aurora II (most diagnostic entities are disabled by default):

- **Climate** — space heating/cooling (off/heat/cool), target temperature, presets = work mode (DPS 5, e.g. eco/normal/boost).
- **Water heater** — hot water tank (temperature, target, on/off).
- **Sensors** — inlet/outlet/coil/discharge/ambient/suction/tank temperatures, pressures,
  compressor and fan frequency, EEV/EVI opening, water flow, phase currents and voltages, power,
  energy today and total, fault code, firmware.
- **Binary sensors** — fault, compressor, defrost, backwater.
- **Selects** — operating mode, water control mode, heating and hot water curves, power module.
- **Smart sensors** — COP, COP method, daily/weekly/monthly COP, COP trend, SCOP and its data
  quality, energy-based COP over 24 hours / 7 days / 30 days, space heating and hot water COP
  (7 days, with a hot water tank), *Heat produced*, system COP (see
  [COP figures](#cop-figures-what-each-one-includes)), measured power, external energy (total/today), energy cost (hour/day), current/next
  price, price category, 4 h/24 h price average, cheapest block start, savings potential,
  building model parameters and confidence, building insights, forecast advice, optimal delay,
  adaptive control status, simulated target, **recommended setpoint**, indoor temperature,
  performance score, defrost count/time over 24 h.
- **Switches** — power, *Adaptive control*, *Apply adaptive setpoint*.
- **Number** — desired indoor temperature.
- **Buttons** — reset building model, reset external energy total/today.

Fjord Pro / Fjord I/II:

- **Water heater** — on/off, operation modes Eco/Auto/Boost, target temperature (10–63 °C),
  away mode = vacation.
- **Sensors** — water temperature, probes 2–4, compressor/heater/disinfection/fan/pump states,
  last fault, electric heater and compressor energy (per 15 min and accumulated totals for the
  Energy dashboard), last disinfection.
- **Power** — *Heater power*, *Compressor power* and *Total power (15-min average)*: the energy
  of the latest 15-minute interval the unit reported, as watts (kWh × 4000). They drop to 0 W
  when no new interval arrived for 20 minutes. The total power is also the *Measured power* of the
  smart features when no external power meter is set, and the energy cost is counted per
  15-minute interval at the price of that interval.
- **Binary sensors** — PV input, compressor running, electric heater running, fault (on while the
  compressor stopped on low pressure, high pressure or a sensor fault).
- **States** — compressor: Disabled, Standby, Start delay, Running, Stopped: low pressure,
  Stopped: high pressure, Stopped: sensor fault, Paused: low outside temperature, Defrosting.
  Electric heater: Disabled, Standby, Start delay, Running, Heating, Heating (backup: long heat
  pump run), Heating (backup: tank too cold); the electric heater running sensor is on while it
  heats in any of these modes. Disinfection: Disabled, Scheduled, Running.
- **Last fault** — the controller's error log (DPS 155) with readable names (e.g. "Low pressure
  protection"). It shows the last logged fault, not necessarily a current one.
- **Switches** — heat pump enabled, electric heater enabled, vacation, disinfection.
- **Button** — *Start disinfection*. This heats the tank to a high temperature (legionella
  protection): the water at the taps can be very hot for a while.
- **Numbers** — differentials, electric heater setpoint, PV setpoints, vacation days.
- **Hot water efficiency (estimate)** — *Hot water COP (last cycle)*, *Hot water COP (7 days)*
  and *Hot water heat delivered*, see [Fjord hot water efficiency](#fjord-hot-water-efficiency-estimate),
  and the energy-based *COP (24 hours / 7 days / 30 days)*, see
  [COP figures](#cop-figures-what-each-one-includes).

New Fjord installations hide entities that are rarely needed: the differentials, the PV setpoints
and differentials, probes 2–4, the auxiliary, heat pump, circulation pump and fan states, and the
raw disinfection switch. Enable them under the device's entities when you need them. Entities of
an existing installation keep their current enabled state.

Both models:

- **Hot water estimate** — *Hot water available* (litres at shower temperature), *Showers
  available* and *Hot water energy stored* (kWh above the cold water temperature). This is a
  conservative estimate that assumes a fully mixed tank; a stratified tank usually holds more
  usable water. The assumptions (tank volume, cold water, shower temperature, flow and duration)
  are options and are shown as attributes.
- **Cheap hours** — binary sensor (when an electricity price entity is set), see below.

## Fjord hot water efficiency (estimate)

The Fjord does not report the heat it produces, so the integration **estimates** the hot water
COP per compressor heating cycle:

- A cycle starts when the compressor starts and ends when it stops (a defrost in between does
  not end it). The heat is the rise of the tank temperature × the tank volume (the *Tank volume*
  hot water option, default 200 L) × 4.186 kJ/(L·K); the electricity is the compressor (plus
  electric heater) energy the unit reported for the cycle.
- The unit reports its energy per 15-minute interval, at the end of each interval, so a cycle is
  counted up to about 20 minutes after it ended (at the latest after 35 minutes).
- A cycle is not counted when the electric heater ran, the temperature rose less than 2 K, it
  used less than 0.05 kWh, it was shorter than 10 minutes, the result is outside COP 0.8–8, data
  was missing, the connection dropped during the cycle, or the next cycle started too soon to tell
  their energy apart. The *Hot water COP (7 days)* sensor shows the reason for the last rejected
  cycle as an attribute.

Sensors: *Hot water COP (last cycle)* (with heat, electricity, temperature rise, duration and end
time as attributes), *Hot water COP (7 days)* (total heat ÷ total electricity of the counted
cycles of the last 7 days) and *Hot water heat delivered* (kWh, a running total of the counted
cycles).

Limits: the tank has one temperature sensor and the model assumes a fully mixed tank, so
stratification makes single cycles read high or low; hot water drawn while heating lowers the
figure (the heat left the tank); the temperature is reported in whole degrees, so short cycles
are less accurate; standby losses are ignored. Treat it as a trend indicator, not a measurement.
Cycles that were running during a restart are skipped. Aurora II has a real COP calculation and
does not get these sensors.

## COP figures: what each one includes

| Sensor | What it is |
| --- | --- |
| *COP* | Instantaneous, every 30 s while the compressor runs (best available method). |
| *Daily / Weekly / Monthly COP*, *SCOP* | Averages of COP results while the compressor runs; idle time, standby and most of a defrost are not in them. Unchanged. |
| *COP (24 hours / 7 days / 30 days)* (0.11.0) | **Heat delivered ÷ all electricity used** over the window: standby, defrost and short runs included, cooling excluded. Attributes: heat, electricity, defrost heat, standby, estimated heat (kWh) and hours with data. Unavailable while the window has less than 0.1 kWh of electricity. |
| *Space heating COP (7 days)*, *Hot water COP (7 days, heat pump)* | The same split by use (Aurora with a hot water tank); standby is shared in proportion to each use's electricity. |
| *System COP (24 hours / 7 days / 30 days)* | All Adlar heat pumps that measure heat together (Aurora + Fjord with the hot water estimate), plus the optional *Extra power of the heating system* sensors (source options: circulation pumps, backup heater). Shown on the first Aurora only. |
| *Heat produced* | Lifetime heat in kWh (`total_increasing`). |

How it is measured: every 30 seconds the integration books the electrical power (the external
power meter when it reported within the hour, else the Aurora power module) for the time since
the last step, and while the compressor runs or defrosts the heat: water flow (the external flow
meter or the unit's flow sensor) × 4.186 × (outlet − inlet). A defrost takes heat from the water,
so its heat is negative and lowers the figure, as it should. Without a flow reading the heat is
estimated as instantaneous COP × power (shown as *estimated heat*). Gaps over two minutes (Home
Assistant stopped, the unit offline) and running time without a known power or heat are not
counted at all, so they do not distort the ratio. The operating mode sets the use: hot water
only counts as hot water, cooling modes are left out, and every other mode counts as space
heating (the Aurora does not report which side a combined heating + hot water mode is serving).
Hourly figures are kept 35 days; they start at the upgrade to 0.11.0.

Fjord: electricity is the compressor + heater energy the unit reports per 15 minutes (with an
external power meter: the meter, standby included); heat is the heat of the accepted hot water
cycles (the same as *Hot water heat delivered*). Rejected cycles (electric heater, hot water
drawn while heating) count their electricity but no heat, so the Fjord figure is a lower bound.

Heat meter caveat: the Aurora's inlet and outlet temperatures are whole degrees and the flow is
whole litres per minute, so at a 4 K spread one degree of rounding is up to 25 % of a single
reading. Over hours the rounding mostly averages out, but treat a change of a few tenths in the
COP as noise. With a calibrated heat meter, use its energy instead.

**Heat produced in the Energy dashboard.** *Heat produced* (Aurora) and *Hot water heat
delivered* (Fjord) are energy sensors with `total_increasing`. Add them under **Settings →
Dashboards → Energy** as an individual device (or with a custom energy card) to see the heat
next to the electricity; do not add them as grid consumption.

## Cheap hours and the hot water blueprint

The **Cheap hours** binary sensor is on during the N cheapest hours of the current local day
(default 3, set in the energy prices options), using the prices known for that day. With *Cheap
hours in one block* it picks the cheapest block of N consecutive hours instead. Ties go to the
earliest hour. Its attributes list `cheap_hours_today`, `cheap_hours_tomorrow` (once tomorrow's
prices are known) and `next_cheap_start`.

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2Fadamclark-dev%2Fadlar-homeassistant%2Fmain%2Fblueprints%2Fautomation%2Fadlar_heatpump%2Fcheap_hours_hot_water.yaml)

The blueprint [`cheap_hours_hot_water.yaml`](blueprints/automation/adlar_heatpump/cheap_hours_hot_water.yaml)
switches the water heater to another operation mode (default *boost*) when the cheap hours start,
optionally with a higher target temperature, and back (default *eco*) when they end.

## Repairs

The integration raises repair issues under **Settings → System → Repairs**:

- **Electric heater only** (Fjord, warning): the unit has been on with the electric heater enabled
  and the heat pump disabled for 30 minutes. The fix enables the heat pump (about 3× cheaper);
  low outside temperature mode is still handled by the unit itself. You can also ignore it.
- **Compressor stopped** (Fjord, error): the compressor stopped on low pressure, high pressure or
  a sensor fault, with possible causes. It disappears when the compressor runs again.
- **Heat pump fault** (Aurora, error): while the unit reports a fault code.
- **Heat pump unreachable** (warning): the heat pump has been unreachable for 30 minutes and was
  not found on the local network either. See [IP address changes](#ip-address-changes). It
  disappears as soon as the heat pump is reachable again.

## IP address changes

When the connection keeps failing with network errors (three attempts in a row), the integration
listens for the heat pump's UDP broadcast (up to about 20 seconds, at most once per 10 minutes).
If the unit answers from a new IP address, for example after the router handed out a different
DHCP lease, the integration switches to that address, reconnects at once and stores the new
address in the entry (no reload, no lost history). The same check runs once when the integration
starts and the heat pump cannot be reached at its stored address. Wrong local keys or protocol
versions never trigger a scan; they have their own repair issue.

The scan only works when the heat pump's broadcasts (UDP ports 6666, 6667 and 7000) reach Home
Assistant: same network / VLAN, and host networking when Home Assistant runs in Docker. Otherwise
use **Reconfigure** to enter the new address. Reserving a fixed IP address for the heat pump in
your router (DHCP reservation) is still recommended.

## Heating hub (Aurora)

The **Heating** sidebar panel turns the Aurora into a room-by-room heating system. Rooms come
from your Home Assistant areas automatically (see *Rooms from areas*), or you add them by hand;
each room has thermostatic radiator valves (TRVs, any `climate` entity), optionally its
own temperature sensor and window sensors, a comfort and an eco temperature and a mode
(auto = follow the week schedule, comfort, eco or off, plus a temporary boost). The hub then

- sets every TRV to the room's target. With a room sensor and *TRV compensation* on, the TRV
  setpoint is raised by how much warmer the TRV reads than the room (0–5 °C), because a valve on
  a hot radiator otherwise closes too early;
- switches the TRVs off (or to their minimum) while a window has been open for the open delay,
  and back on after the close delay;
- works out which rooms call for heat (start 0.2 °C below target, stop 0.1 °C above), the house
  heat demand and the room that needs heat most;
- drives the heat pump from the rooms' real demand (see *Control precedence* below). Space
  heating stays on at low power while the rooms are at target (adaptive control lowers the water
  setpoint so the unit modulates down) and is only switched off when the house is clearly warm
  or it is warm outside (see *Switching heating off*), and on again when a room calls, respecting
  the minimum run and off times. Hot water keeps working while space heating is off.

Each room becomes a device with a climate entity, *Calling for heat* and *Window open* binary
sensors, a *Valve* sensor and a diagnostic *Heat-up rate* sensor (°C/h, see *Learning*). The climate entity's HVAC modes are *Auto* (follow the schedule),
*Heat* (manual comfort or eco, chosen by preset) and *Off*; presets comfort, eco and boost.
Setting its temperature creates an override (see below); its attributes show the effective
mode, the next schedule change, when an override ends and whether pre-heat runs
(`preheat_active`). On the heat pump device the hub adds
a *Heating hub* switch (master switch), a *Holiday mode* switch, *Heat demand*, *Demand room*
and *Flow adjustment* sensors, a diagnostic *Compressor starts (24 h)* sensor and, with presence
entities set, a *Someone home* binary sensor.
Events: `hub_heat_off` and `hub_heat_on` when the hub switches space heating (field `reason`:
`rooms_warm`, `outdoor_warm`, `rooms_off`, `satisfied` or `cycle_guard` for off, `rooms` or
`hub_inactive` for on).

**Switching heating off.** A heat pump runs best modulating at low power: switching it fully off
whenever the rooms reach target and back on when one cools makes it restart hard at a high
compressor frequency and flow temperature. So by default (settings, *Switching heating off*) the
hub keeps space heating on and switches it off only when

- every heated room with a known temperature is at least *Switch-off margin* (0.5 °C) above its
  target, continuously for *Switch-off delay* (30 minutes) — house card *Heating off: all rooms
  warm* (no room heated at all, e.g. all rooms off, counts the same way: *no room is heated*), or
- the outdoor temperature (the one adaptive control uses) is at or above *No heating above
  outdoor* (16 °C) and no room calls for heat — *Heating off: warm outside*.

The minimum run time applies as well; heating comes back on when a room calls (after the
minimum off time). *Switch heating off as soon as rooms reach target* restores the on/off rule
of 0.12.0 and earlier (off as soon as no room calls and every room temperature is known).

**Rooms from areas.** With *Create rooms from areas automatically* on (the default, in the
panel's settings), every Home Assistant area that contains a radiator valve becomes a room, named
after the area, with comfort mode at 21 °C / eco 18 °C. Its devices come from the area: the
area's TRVs (`climate` entities, by their own area or their device's area), its first
temperature sensor that is not part of a TRV, its window / door sensors and each TRV's valve
position entity. Such a room *follows its area* (badge **From area**): when you move devices
into or out of the area, rename it or delete it, the hub follows within about 10 seconds (or
press **Sync now**): new TRVs and sensors are added, removed ones dropped, the room is renamed
with the area unless you renamed the room yourself, and the room is removed when the area is
deleted or has no TRVs left. Temperatures, mode, schedule, weight, presence and learning are
never touched by the sync.

- *Put devices in areas*: in Home Assistant, give each TRV (or its device) and the room's
  temperature and window sensors the room's area. TRVs of RoomMind or Better Thermostat, and TRVs
  already used by another room, are never added.
- *Follow area* (room editor): switch it off to pick the room's devices by hand; editing a device
  in the editor switches it off too. Switch it on again to use the area's devices. Rooms created
  before 0.9.0 keep their hand-picked devices (*Follow area* off), and an area that already has a
  room linked to it gets no second room.
- *Don't manage*: deleting a room that is linked to an area marks the area *Don't manage*, so no
  room is created for it again. The *Areas* list in the settings shows every area with TRVs, its
  room, and **Don't manage** / **Manage again** buttons.
- Switching *Create rooms from areas automatically* off stops the sync; existing rooms stay as
  they are. The hub holds at most 50 rooms; further areas are skipped with a warning.

**Hot water (Fjord).** When a Fjord is set up next to the Aurora, the panel shows it as a
*Hot water* card on the overview: tank temperature and setpoint, on/off and work mode, whether
the compressor, electric heater or defrost runs, a *Compressor protection* chip (with the last
fault code) when the compressor stopped to protect itself, power, energy and cost today and the
hot water COP (last cycle, 7 days), with a link to its device page. The Insights screen adds its
tank temperature against the setpoint and its daily energy and cost. By default the hub only
shows the Fjord.

**Hot water schedule (Fjord).** With *Hot water* set to *Heat in cheap periods* (settings, shown
when a Fjord is set up) the hub heats every Fjord in the cheap periods of its price levels
(Octopus dispatches included): at the start of a cheap period it switches the Fjord's heat pump
on with *Hot water target* (40–60 °C, default 50) and, at the end, the heat pump and the electric
heater off. The electric heater only runs with *Also use the electric heater* on, or on the
legionella night: with *Weekly legionella heat-up* (on by default) the first cheap period that
starts on *Legionella day* (Sunday) heats the tank to *Legionella temperature* (55–65 °C, default
60) with the heat pump (up to 63 °C) and the electric heater, at most once in 6 days. *Top up
below* (0 = off, else 25–45 °C) heats a tank that drops below it outside cheap periods with the
heat pump only, to 5 °C above it. The hub writes through the Fjord's own connection, only when a
period starts and only what differs; if you change the Fjord during a period, that is respected
until the next one. It never starts or stops the Fjord's own disinfection program, and waits for
a running one before switching off. Switching the schedule off, or the hub off, leaves the Fjord
as it is. The Fjord's own *Compressor differential* still applies: a tank within that
differential of the target when a cheap period starts is not heated in that period. **Turn off any
automations that switch the Fjord heat pump, or they will fight this schedule.** The hot water card shows *Next heat: 23:30 to 50 °C*, *Heating (cheap rate)* or
*Top-up*.

**Schedules.** A room in *auto* mode follows its week schedule: up to six comfort periods per
day (`HH:MM`–`HH:MM`, `24:00` allowed as end); outside them the room uses its eco temperature.
Edit them in the panel (**Schedule**, or the room editor), copy a day to other days or a
schedule to other rooms. Times are local wall-clock times in Home Assistant's time zone, so a
07:00 period starts at 07:00 on both sides of a daylight saving change.

**Presence.** Pick `person`, `device_tracker` or occupancy `binary_sensor` entities in the
panel's settings. When none of them has been home for the *away delay* (15 min by default),
rooms with *Follow presence* on drop to the *away temperature* (16 °C); away never raises a
room, so a room already at a lower eco temperature stays there. Unknown or unavailable
entities count as home, so a dropped tracker never lets the house cool down. Without presence
entities the house always counts as home.

**Holiday.** Holiday mode puts every room at the *holiday temperature* (12 °C, frost
protection) until an end time, or until switched off: from the panel, the *Holiday mode*
switch or the `hub_set_holiday` action. It ends on its own at the end time.

**Overrides.** The panel's +/− buttons, the climate entity's temperature and the
`hub_set_override` action override a room's target (or set it to comfort, eco or off) for a
while: until the room's next schedule change (the default, 2 h without a schedule), 2 h, 4 h or
permanently (until cleared). Picking a mode or preset ends an override.

What wins, highest first: an open window (off), the room switched off, holiday, boost, an
override, presence away (rooms following presence), the schedule (auto, with pre-heat before a
comfort period) and finally the manual comfort or eco temperature. A price adjustment (see
below) is applied last.

**Learning.** The hub learns how fast every room warms up. Each time a room starts calling for
heat it follows the heat-up until the room reaches its target, stops calling or 6 h have passed;
a change of the target (window, boost, override, schedule) discards it. Heat-ups of at least
20 minutes and 0.3 °C, with the room temperature known throughout, become samples: the rate in
°C/h and the indoor − outdoor difference at the start (outdoor = the smart features' outdoor
source, else the heat pump's ambient sensor). From the last 30 samples the hub fits
*rate = a − b × (indoor − outdoor)*, so a room heats up more slowly when it is colder outside,
limited to 0.2–6 °C/h. Until a room has 3 samples it uses 1 °C/h (confidence *low*; 3–9 samples
*medium*, 10 or more *high*). The *Heat-up rate* sensor and the panel show the rate; **Reset
learning** in the panel starts a room (or every room) again, e.g. after new radiators.

**Pre-heat (optimum start).** With *Pre-heat* on (the default) a room in auto mode starts
heating before a comfort period so that it is warm at the start rather than from then on: it
needs *(comfort − room temperature) ÷ learned rate*, plus 10 %, and starts at most *max
pre-heat time* (180 min) early. While it runs the room's effective mode is *preheat* (comfort
temperature). It never runs while a window is open, the room is off, on holiday, away, boosted
or overridden. Per room the panel keeps the last 20 comfort starts: when the room was warm
(comfort − 0.2 °C) and how many minutes early (negative) or late it was, or *not reached* when it
did not get there within 2 h.

**Price-aware heating** (off by default). With an electricity price entity set in the smart
features' options, the hub sorts every price period of a day into *cheap* (the day's cheapest
quarter of the time), *expensive* (the dearest quarter) or *normal*; a flat tariff is all
normal. Periods keep the price source's own resolution: Octopus half-hour rates stay half-hourly,
so on Intelligent Go (cheap 23:30–05:30) the cheap period starts at 23:30 and ends at 05:30, not
at 23:00 and 06:00 as an hourly average would make it. Sources with hourly prices work as
before. When on:

- **load shifting**: in a cheap period, rooms at comfort or pre-heating get *Cheap-hour boost*
  extra (default *+0.5 °C*, up to *2 °C*): the house stores heat while electricity is cheap and
  coasts through the expensive hours that follow. Heavy, well-insulated houses (concrete floors,
  radiators with a lot of water) store the most; *1.0–1.5 °C* is a good start for them. Adaptive
  control receives the boost as a target shift: the water temperature rises straight away and
  the PI integral is held, so it does not wind up and overheat the house afterwards;
- pre-heat may start earlier, in the last hour of the latest cheap period (still within the
  maximum pre-heat time);
- in an expensive period, rooms at eco or away get *−1 °C* (never below 12 °C or the holiday
  temperature, whichever is higher);
- *Comfort dip in expensive hours* (default *0*, off): lets rooms at comfort drop by up to this
  much (at most 1 °C) in expensive periods, never below their eco temperature and never during
  boost, pre-heat or an override. With the default, comfort is never reduced.

**Octopus Intelligent dispatch.** With the [Octopus Energy](https://github.com/BottlecapDave/HomeAssistant-OctopusEnergy)
integration, its `binary_sensor.*_intelligent_dispatching` entity is found automatically
(setting *Octopus Intelligent dispatch*: *Automatic*, *None* or a chosen entity). While it is
on (Octopus gives the car charger an extra cheap slot, billed at the cheap rate for the whole
house), the price level is *cheap* whatever the tariff says, and the planned dispatches count as
cheap periods for pre-heat. The house card shows *Storing heat (cheap rate) until 05:30* or
*Octopus dispatch: cheap until 14:00*.

Octopus bills a dispatch at the cheap rate only while the car really smart-charges, and bump /
boost charges at the peak rate. So a dispatch only counts when its planned slot is not a bump or
boost charge (source containing `bump` or `boost`) and, with *Car charging* (automatic: your Tesla
Wall Connector, else the single `battery_charging` binary sensor; phones are never picked; none
found = no check), while that entity is on. Planned bump / boost slots are not used for pre-heat.
The house card says when a dispatch is ignored.

Without price data the feature does nothing and the panel warns. The room's status shows the
adjustment.

**Insights.** The panel's room view charts the room temperature against its target, calling
and pre-heat periods and the valve opening over 24 hours or 7 days, the learned rate (with a
*Measured heat-ups* table of every heat-up behind it: when it started, the indoor − outdoor
difference and its rate) and the pre-heat accuracy. The **Insights** screen shows the house
demand and flow adjustment, the heat pump's flow, return and outdoor temperatures, daily energy
and cost bars over 7 or 30 days and every room's learned rate. Administrators can reset a room's
learning from its room view, or every room's with *Reset learning for all rooms* on the Insights
screen. All charts read Home Assistant's own recorder, so they only cover entities the recorder
keeps. The house trends use its statistics (5-minute means for 24 hours, hourly means for
7 days), which is much faster than raw history on a busy recorder; daily bars use the daily
statistics of the energy and cost sensors. Energy per day is the heat pump's own counter
(Aurora *Energy today*, Fjord energy total), or *External energy today* when an external power
meter is set as power source. A sensor without daily statistics yet shows today only. Each chart
appears as soon as its data is in, and the panel keeps the results for the browser session, so
coming back to the screen is instant (refreshed every 5 minutes).

**Setup**

1. Put every TRV, and each room's temperature and window sensors, in the room's Home Assistant
   area. Open **Heating** in the sidebar: a room appears for every area with a TRV. (Or choose
   **Add room**, pick the area and check the suggested TRVs and sensors.)
2. Check each room's devices and set its comfort and eco temperatures and schedule. Add every
   room the heat pump heats: the hub switches space heating off when all of its rooms are warm.
3. To let the hub drive the flow temperature, turn on **Adaptive control** and **Apply adaptive
   setpoint** (see below). Without them the hub still controls the TRVs and switches space
   heating on and off, and the panel warns that the flow adjustment is not applied.

**Valve position (Zigbee TRVs).** Valve-led control needs to know how far each valve is open.
Zigbee TRVs in Zigbee2MQTT or ZHA usually report it: the hub reads a `pi_heating_demand`,
`valve_position` or `position` attribute of the TRV, or a sensor of the same device named like
*PI heating demand*, *valve position* or *position* (configuration numbers such as Sonoff's
*valve opening degree* are ignored). If it picks the wrong entity, or none, set the valve entity
per TRV in the room editor. Without valve data (e.g. many Wi-Fi TRVs) the room's temperature
deficit is used instead.

**Radiator valves: regulate or limiter.** With *Regulate* (the default) each TRV regulates its
room on the room's target. *Limiter (recommended for heat pumps)*: in a room that is heating
(comfort, eco, pre-heat, boost or override) the TRV gets the setpoint it would get anyway plus
*Limiter offset* (0.5–4 °C, default 1.5), up to the TRV's maximum, so the valves stay open and
only close when a room is warmer than its target by the offset; the heat pump's water
temperature (adaptive control) keeps the house warm, and closing valves no longer forces hotter
water. Off rooms, open windows, away and holiday are unchanged, and whether a room calls for heat
still comes from its temperature against its target.

**Room sensor in the TRVs (external sensor).** With *Use room sensor in the TRVs* on (the
default, room editor) and a room temperature sensor of its own, the hub writes the room
temperature into every TRV that accepts an external temperature and switches it to that
sensor, so the valve regulates on the room instead of its reading next to the hot radiator;
setpoint compensation is then off for that TRV. Supported: Sonoff TRVZB on ZHA (switch
*External temperature sensor* and number *External temperature sensor value*) and on
Zigbee2MQTT (select *temperature_sensor_select* and number *external_temperature_input*), and
other TRVs with same-device entities named like that. The value is written when it changed by
0.2 °C or more and at least every 30 minutes (a TRVZB falls back to its own sensor after about
two hours without a new value). When the room sensor is unavailable or has not reported for 3
hours, the room is off or deleted, the setting or the hub is switched off, or the integration is
unloaded, the hub switches the TRV back to its own sensor and compensation resumes. Each TRV's
state is listed in the room editor; the room card shows **External sensor** while it is used.

**Fewer short cycles (cycle guard).** The hub counts compressor starts (*Compressor starts
(24 h)* diagnostic sensor, with the median run and off time of the last 10 runs) and shows them
on the house card. With *Cycle guard* on (the default, settings) and the last three runs each
shorter than the minimum run time, while every heated room is within 0.3 °C of its target and no
room boosts or pre-heats, the hub keeps space heating off at the end of the next run (flow reason
*Cycle guard*, event `hub_heat_off` with reason `cycle_guard`). Heating resumes as soon as a room
drops more than 0.3 °C below its target, or after *Longest hold* (60 minutes). The minimum run
and off times still apply, and switching heating on yourself ends the hold. Aurora does not
report whether it is heating hot water, so the guard only stands aside during defrost.

**Weekly report.** The panel's *Report* tab compares the last 7 days with the 7 before (pick an
earlier week, up to 7 back): SCOP (energy-weighted from the COP), electricity, heat, cost, cost
per kWh of heat, the share of electricity used in cheap hours (the hub's price levels), mean
flow / return temperature while running and mean outdoor temperature, compressor starts per day
and median run, defrost minutes, comfort per room (time more than 0.5 °C below / 1 °C above the
target), changes of the self-tuning heating curve and a Fjord next to the Aurora (hot water COP,
electric heater share). It ends in **one** recommendation, comfort first: a room too cold more
than 10 % of the time (check radiator, TRV and lockshield valve), more than 30 compressor starts
a day (cycle guard / minimum run time), under 30 % in cheap hours with price-aware heating off,
a persistent curve correction with the self-tuning curve off, a Fjord heater above 10 % of its
electricity, else "All good". The daily statistics behind it are recorded every minute and kept
for 60 days. Under *Weekly report* in the settings choose who gets it (nobody, a Home Assistant
notification or a `notify.*` action such as the mobile app, which opens the tab when tapped) and
the day and time (default Sunday 18:00); the event `weekly_report` fires every week with the
summary, SCOP, cost and the recommendation. Since 0.11.0 the week's COP and heat come from the
energy ledger (heat ÷ all electricity, standby and defrost included, see
[COP figures](#cop-figures-what-each-one-includes)) with space heating and hot water COP and the
system COP; weeks before the upgrade keep the old estimate. The Insights tab has an *Efficiency
(COP)* card with the 24-hour, 7-day and 30-day figures and a COP-per-day chart.

**Radiator valves that do not respond.** A TRV whose setpoint writes fail is retried after 1, 2,
4 … up to 30 minutes and the panel warns *not responding since HH:MM (last report HH:MM)*: the
last report is when the TRV's integration last updated its state; with Zigbee2MQTT's *Last
seen* sensor enabled it shows *last seen* instead. The back-off survives a restart, so an
ongoing outage is logged once.

**Control precedence.** The hub never competes with adaptive control for the setpoint:

1. TRVs are written only by the hub. A change made on the TRV itself is overwritten; change the
   room's climate entity or use the panel.
2. The heat pump setpoint is written only by adaptive control. While the hub is on, has rooms and
   its flow control is not *off*, it is an **input** of adaptive control: the weighted room
   temperature and weighted room target replace the indoor temperature source and the *Desired
   indoor temperature* number, and in *valve-led* mode the hub's flow adjustment (at most ±3 °C,
   one step per control interval: up when a valve is fully open and its room is still cold, down
   when all valves are throttling) is added in the adaptive cycle like the wind correction. In
   *deficit* mode there is no adjustment; adaptive control's PI works on the weighted room
   deficit. Flow control *off* leaves adaptive control untouched (the hub only drives the TRVs).
3. Only the hub switches space heating off and on, and it only switches it on again when it
   switched it off itself: a unit you switched off or set to hot water only stays that way, and a
   unit that is cooling is never touched. Turning the hub off, or removing the integration,
   switches heating back on if the hub had switched it off.

**Do not combine** the hub with RoomMind, Better Thermostat or the TRVs' own schedules on the
same TRVs: two controllers will fight. The panel warns when it detects RoomMind or Better
Thermostat on a TRV.

The panel is in English only for now; the entity names are translated.

## Adaptive control and the "Apply adaptive setpoint" switch

Adaptive control runs every five minutes and combines indoor comfort (PI or positional control),
COP efficiency, electricity prices and the building model into a **recommended setpoint**
(sensor + `temperature_adjustment_recommended` event). By default it only *recommends*, exactly
like the Homey app's simulate mode. Turn on the **Apply adaptive setpoint** switch (off by
default) to have the integration write the recommendation (rounded, within the device limits) to
the heat pump's target temperature. Adaptive control needs an indoor temperature source (or the
heating hub, which then provides the room temperature and target).

**Self-tuning heating curve** (option in the adaptive section, off by default). In the
positional modes (Radiators, Floor heating, Manual) with the app curve as basis, a lasting
correction by the PI's integral means the curve does not fit the house. With this option on, the
integral of every representative cycle (space heating on, no defrost, coast or hub hold, no price
or COP shift of the room target) is recorded per hour with the outdoor temperature (14 days).
Just after local midnight: with at least 24 recorded hours in the last 3 days and a mean integral
of 0.5 °C or more, both curve points move by half of it; with 7 days of data spanning at least
4 °C outdoor, the slope turns by half the fitted integral slope. Each point moves at most 1 °C a
day, stays within the app-curve limits, and the curve is never lowered after a day on which a
room was more than 0.5 °C below its target for over an hour. The change is bumpless (the
integral takes it over), is written to the two app-curve options, fires the event
`heating_curve_tuned` (`from`, `to`, `reason`) and shows as `curve_autotune.last_change` in the
attributes of the adaptive diagnostics sensor. Changing the curve yourself starts the learning
again.

## Events

Discrete events are fired on the HA event bus as `adlar_heatpump_event` with `device_id`,
`entry_id`, `type` and the event's own fields. `type` keeps the Homey trigger id:

`fault_detected`, `cop_efficiency_changed`, `cop_outlier_detected`, `cop_trend_detected`,
`adaptive_status_change`, `adaptive_simulation_update`, `temperature_adjustment_recommended`,
`forecast_heating_advice`, `price_threshold_crossed`, `cheapest_block_started`,
`expensive_block_approaching`, `price_trend_changed`, `daily_cost_threshold`,
`power_threshold_exceeded`, `daily_consumption_threshold`, `total_consumption_milestone`,
`learning_milestone_reached`, `building_insight_detected`, `building_profile_mismatch`,
`pre_heat_recommendation`, `performance_report_ready`, `heating_curve_tuned` (self-tuning
curve: `from`, `to`, `reason`), `weekly_report` (`summary`, `period_start`, `period_end`, `scop`,
`cost`, `electricity_kwh`, `recommendation`, `recommendation_text`, `panel_path`), and the
heating hub's `hub_heat_off` / `hub_heat_on` (field `reason`).

`fault_detected` carries `fault_code` and `fault_description` on the Aurora. On the Fjord it carries
`code` and `message` when a new fault is logged (DPS 155), and additionally `source: compressor`
when the compressor stops to protect itself (`code` = `lp`, `hp` or `temp`).

Example automation:

```yaml
automation:
  - alias: Heat pump fault notification
    triggers:
      - trigger: event
        event_type: adlar_heatpump_event
        event_data:
          type: fault_detected
    actions:
      - action: notify.notify
        data:
          title: Heat pump fault
          message: "Fault code {{ trigger.event.data.fault_code }}"
```

## Actions

| Action | Purpose |
| --- | --- |
| `adlar_heatpump.set_external_value` | Push a value (indoor/outdoor temperature, power, flow, wind, solar power/radiation) when no entity exists. |
| `adlar_heatpump.set_energy_prices` | Push prices: a list starting at the current hour, or an object `{"0": 0.21, "1": 0.19, ...}` (hour offset → price per kWh). |
| `adlar_heatpump.calculate_curve_value` | Evaluate a curve such as `< -10 : 55, < 0 : 50, default : 35`. |
| `adlar_heatpump.calculate_linear_heating_curve` | Linear heating curve from reference temperature and slope. |
| `adlar_heatpump.calculate_time_based_value` | Value from a schedule such as `06:00-09:00: 21, default: 18`. |
| `adlar_heatpump.calculate_preheat_time` | When to start heating to reach a temperature at a clock time. |
| `adlar_heatpump.get_seasonal_mode` | Heating or summer season for today. |
| `adlar_heatpump.generate_performance_report` | Performance report of the heat pump. |
| `adlar_heatpump.force_insight_analysis` | Run the building insight analysis now. |
| `adlar_heatpump.hub_set_override` | Override the target (`temperature`) or `mode` (comfort / eco / off) of heating hub rooms for a `duration` (`next_change`, `2h`, `4h`, `permanent`; default: the hub setting). Targets the rooms' climate entities. |
| `adlar_heatpump.hub_clear_override` | End the override of heating hub rooms. |
| `adlar_heatpump.hub_set_holiday` | Switch heating hub holiday mode on (optionally `until` a date-time, local time) or off. |

The calculation actions return a response. Example:

```yaml
action: adlar_heatpump.calculate_curve_value
data:
  input_value: "{{ states('sensor.outdoor_temperature') }}"
  curve: "< -10 : 55, < 0 : 50, < 10 : 45, default : 35"
response_variable: curve
```

```yaml
action: adlar_heatpump.set_energy_prices
data:
  device_id: 0123456789abcdef0123456789abcdef
  prices: [0.21, 0.19, 0.18, 0.25]
```

```yaml
# warmer living room for two hours
action: adlar_heatpump.hub_set_override
target:
  entity_id: climate.living_room
data:
  temperature: 22.5
  duration: 2h
```

```yaml
# leaving for the holidays
action: adlar_heatpump.hub_set_holiday
data:
  enabled: true
  until: "2026-12-27 16:00:00"
```

Device-specific actions take a `device_id` (or `config_entry_id`); with only one heat pump it can
be omitted.

## Electricity price entity formats

The price source entity is read from its state and attributes. Supported, in this order:

1. **Nord Pool** (custom integration): `raw_today` / `raw_tomorrow` lists of `{start, end, value}`.
2. **ENTSO-e** (custom integration): `prices_today` / `prices_tomorrow` or `prices` lists of `{time, price}`.
3. **Tibber-like / generic**: `today` / `tomorrow` or `prices` / `data` / `forecast` / `rates`
   lists of objects with a start key (`start`, `startsAt`, `starts_at`, `start_time`, `time`,
   `from`, `datetime`) and a value key (`value`, `price`, `total`, `price_per_kwh`,
   `electricity_price`, `value_inc_vat`).
4. Plain number lists in `today` / `tomorrow` (24, 48 or 96 values per day).
5. Fallback: the entity state as the current hour's price.

Quarter-hour and half-hour prices are averaged per hour. Units containing `MWh` are divided by
1000, cent units (`c`, `ct`, `¢`) by 100.

**Octopus Energy** (BottlecapDave's integration): select the electricity *current rate* sensor
(`sensor.octopus_energy_electricity_<serial>_<mpan>_current_rate`). The integration reads the
30-minute rates of today and tomorrow from the matching
`event.octopus_energy_electricity_<serial>_<mpan>_current_day_rates` and `…_next_day_rates`
entities (or, if you renamed them, the event entities with the same MPAN and meter serial number)
and picks up tomorrow's rates as soon as Octopus publishes them in the afternoon. Octopus rates
are final prices in GBP/kWh including VAT, so the price calculation mode and the VAT, supplier
fee and tax options are not applied to them. Export and gas entities are rejected.

## Dashboard

[`examples/lovelace-dashboard.yaml`](examples/lovelace-dashboard.yaml) is a dashboard with only
core cards (thermostat, water heater, COP/energy/price graphs, adaptive section). Replace the
`heat_pump` entity id prefix with your device's.

## Known limitations

- Push updates with protocol **3.4/3.5** are implemented but not yet verified on real hardware.
- **Fjord I/II** support is experimental (data points taken from the identical Fjord Pro schema).
- Aurora DPS 18 ("energy today") is not confirmed on all firmware versions.
- The device accepts one local connection at a time; close other local Tuya clients.
- No cloud fallback and no Modbus.
- The heating hub's control tuning (flow steps, valve thresholds), learning and pre-heat have not
  been field tested yet.

## Credits

- Original Homey app *Adlar Castra Heatpump* by hhi and the Adlar contributors; the smart-feature
  logic in `core/` is a faithful port of that TypeScript code.
- Fjord Pro data points from [Korkuttum/tuya_heat_pump](https://github.com/Korkuttum/tuya_heat_pump).
- Local Tuya communication via [tinytuya](https://github.com/jasonacox/tinytuya).

## License

[GPL-3.0](LICENSE)
