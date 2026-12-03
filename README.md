# Adlar Heat Pump (Tuya local) for Home Assistant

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
3. Install **Adlar Heat Pump (Tuya local)** and restart Home Assistant.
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
(the Fjord models only show connection, sources and energy):

| Section | What it does |
| --- | --- |
| Connection | Heartbeat interval of the local connection. |
| Source entities | Other HA entities that feed the smart features: indoor temperature, outdoor temperature, external power meter (W), water flow (L/min), wind speed (km/h), solar power (W), solar radiation (W/m²) and the electricity price entity. |
| COP calculation | Enable COP, force a calculation method, outlier detection and its limits. |
| Adaptive control | Enable adaptive control, control mode (classic or positional), setpoint limits, heating curve, PI tuning, coast mode and the priority weights (comfort/efficiency/cost/thermal). |
| Building model | Learning of thermal mass, heat loss, solar and internal gains; building profile, emitter type, buffer volume. |
| Building insights | Insight generation and minimum confidence. |
| Weather forecast | Open-Meteo forecast for pre-heating/delay advice (location defaults to your HA home). |
| Energy prices | Price-aware control, price calculation (market or all-in with supplier fee, tax, VAT), price thresholds, pre-heat offset, daily cost threshold, block/trend horizons. |
| COP optimization | Minimum acceptable and target COP, strategy. |
| Wind correction | Extra heating demand with wind (needs the wind source). |
| Solar radiation | PV size and efficiency to estimate radiation from solar power. |
| Energy tracking | Daily consumption threshold and power thresholds for events. |

Source values older than one hour are ignored (indoor temperature restored after a restart stays
valid for four hours).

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
  quality, measured power, external energy (total/today), energy cost (hour/day), current/next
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
  fault, electric heater and compressor energy (per 15 min and accumulated totals for the Energy
  dashboard).
- **Binary sensors** — PV input, compressor running, electric heater running, fault.
- **Electric heater state** — Disabled, Enabled, Start delay, Running, Heating (the unit's `MA`
  code). `TC` and `TA` are still shown as raw codes because their meaning is not known yet.
- **Switches** — heat pump enabled, electric heater enabled, vacation, disinfection.
- **Numbers** — differentials, electric heater setpoint, PV setpoints, vacation days.

## Adaptive control and the "Apply adaptive setpoint" switch

Adaptive control runs every five minutes and combines indoor comfort (PI or positional control),
COP efficiency, electricity prices and the building model into a **recommended setpoint**
(sensor + `temperature_adjustment_recommended` event). By default it only *recommends*, exactly
like the Homey app's simulate mode. Turn on the **Apply adaptive setpoint** switch (off by
default) to have the integration write the recommendation (rounded, within the device limits) to
the heat pump's target temperature. Adaptive control needs an indoor temperature source.

## Events

Discrete events are fired on the HA event bus as `adlar_heatpump_event` with `device_id`,
`entry_id`, `type` and the event's own fields. `type` keeps the Homey trigger id:

`fault_detected`, `cop_efficiency_changed`, `cop_outlier_detected`, `cop_trend_detected`,
`adaptive_status_change`, `adaptive_simulation_update`, `temperature_adjustment_recommended`,
`forecast_heating_advice`, `price_threshold_crossed`, `cheapest_block_started`,
`expensive_block_approaching`, `price_trend_changed`, `daily_cost_threshold`,
`power_threshold_exceeded`, `daily_consumption_threshold`, `total_consumption_milestone`,
`learning_milestone_reached`, `building_insight_detected`, `building_profile_mismatch`,
`pre_heat_recommendation`, `performance_report_ready`.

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

Device-specific actions take a `device_id` (or `config_entry_id`); with only one heat pump it can
be omitted.

## Electricity price entity formats

The price source entity is read from its state and attributes. Supported, in this order:

1. **Nord Pool** (custom integration): `raw_today` / `raw_tomorrow` lists of `{start, end, value}`.
2. **ENTSO-e** (custom integration): `prices_today` / `prices_tomorrow` or `prices` lists of `{time, price}`.
3. **Tibber-like / generic**: `today` / `tomorrow` or `prices` / `data` / `forecast` lists of
   objects with a start key (`start`, `startsAt`, `starts_at`, `start_time`, `time`, `from`,
   `datetime`) and a value key (`value`, `price`, `total`, `price_per_kwh`, `electricity_price`).
4. Plain number lists in `today` / `tomorrow` (24, 48 or 96 values per day).
5. Fallback: the entity state as the current hour's price.

Quarter-hour prices are averaged per hour. Units containing `MWh` are divided by 1000, cent units
(`c`, `ct`, `¢`) by 100.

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

## Credits

- Original Homey app *Adlar Castra Heatpump* by hhi and the Adlar contributors; the smart-feature
  logic in `core/` is a faithful port of that TypeScript code.
- Fjord Pro data points from [Korkuttum/tuya_heat_pump](https://github.com/Korkuttum/tuya_heat_pump).
- Local Tuya communication via [tinytuya](https://github.com/jasonacox/tinytuya).

## License

[GPL-3.0](LICENSE)
