# Parity fixtures

Golden outputs captured from the original **TypeScript implementation** (the Homey app this
integration was ported from) so the Python ports in `custom_components/adlar_heatpump/core/` can
be tested against identical results.

## Frozen goldens

The TypeScript sources and the node generator scripts (`scripts/parity/`) have been removed from
the repository, so **the fixtures can no longer be regenerated**. Treat them as frozen: never edit
a fixture to make a test pass. Where the port deliberately deviates from the TypeScript (bug
fixes), the parity test lists the affected case in a `DEVIATIONS` dict and asserts the corrected
behaviour instead. The original generators live in the Homey app (v3.13.4) the fixtures were captured from.

## File format

```json
{"source": "<ts path>", "generated_with": "scripts/parity", "timezone": "UTC",
 "constants"|"exports"|"notes": "...optional...",
 "cases": [{"name": "...", "input": {...}, "output": ...}]}
```

Three case shapes are used:

| Shape | `input` | `output` |
|---|---|---|
| Function call | `{fn, args}` | return value, or `{error: "<message>"}` when it throws |
| Method-call sequence | `{construct/config, steps: [{now?, call, args}]}` | `{steps: [{call, result}` or `{call, error}]}` |
| Scenario | script-specific (documented in the generator's header) | per-step/per-cycle snapshots |

Method names in sequences are the TypeScript camelCase names (`calculateAction`, `getState`, ...);
map them to snake_case in Python. A step with `now` sets the clock (`Date.now()`, epoch ms) before
the call. `getState`/`exportData` steps are the persistence snapshots.

## Encodings and quirks

- **Non-JSON numbers**: `NaN` → `"NaN"`, `Infinity` → `"Infinity"`, `-Infinity` → `"-Infinity"`,
  in inputs *and* outputs. Decode these strings to floats before calling the port.
- **`undefined`**: object fields with value `undefined` are dropped; `undefined` array items become
  `null`. For the ported functions `undefined` and `null` arguments behave the same.
- **Dates**: `Date` values are ISO-8601 UTC strings (e.g. block `startTime`/`endTime`); Date
  *arguments* of function cases are given as ISO strings (`new Date(iso)`).
- **Maps** are serialised as lists of `[key, value]` in insertion order (e.g. COP optimizer
  `optimalSettings`, SCOP `dailyData`).
- **Clock**: `Date.now()` and `new Date()` (no args) are frozen by `scripts/parity/_util.js`; the
  timestamps used are always in the input (`now`, `start_time`, `construct_at`, ...).
- **Timezone**: the generators force `TZ=UTC`, like Homey's app process. Code that uses local
  getters (`getHours`, `setMinutes(0,0,0)`, `getFullYear`, `getMonth`) therefore works in UTC. Code
  that takes an explicit Homey timezone uses the zone in the input (mock Homey timezone is
  `Europe/Amsterdam` unless stated).
- **Randomness**: only `cop-calculator` (temperature_difference method) calls `Math.random()`. The
  generator replaces it with `input.random` (cycled); `output.random_used` counts the draws. The
  default `[0.5]` makes every random term neutral. A Python port without randomness should match all
  cases with `random == [0.5]`.
- **Rounding**: JS `Math.round` rounds .5 up toward +∞ (`Math.round(-1.5) == -1`, `Math.round(2.5) == 3`);
  Python's `round` is banker's rounding. Temperature buckets (`Math.round(t / 2) * 2`), recommendation
  rounding and many displayed values depend on this. `toFixed()` strings appear in reason texts.
- **Homey translations**: the mock `homey.__(key)` returns the key itself.

## Fixture files

| File | TS source | How generated |
|---|---|---|
| `constants.json` | `lib/tuya/constants.ts`, `lib/tuya/definitions/adlar-mapping.ts` | dump of `DeviceConstants` and the mapping exports |
| `cop_calculator.json` (355) | `lib/shared/services/cop-calculator.ts` | `calculateCOP(data, config)`: auto decision tree, every forced method over value grids, compressor off (idle), insufficient-data diagnostics, outlier detection on/off and custom thresholds, Infinity/NaN edges; `getMethodDescription` |
| `rolling_cop_calculator.json` (15) | `lib/shared/services/rolling-cop-calculator.ts` | add/query/import scripts; each query records daily, idle-aware daily, hourly, weekly, monthly, trend(24/168 h), diagnostics, in that call order; `cop_trend_detected` triggers via a mock device |
| `scop_calculator.json` (9) | `lib/tuya/services/scop-calculator.ts` | seasons of measurements, method-3 dominated, season boundaries, constructor date, import/export |
| `energy_price_optimizer.json` (14) | `lib/tuya/adaptive/energy-price-optimizer.ts` | call sequences: fixed/auto/flat/fallback thresholds, price modes market/market_plus/all_in, negative prices, `setExternalPrices` validation and `receivedAt` anchoring, recent-price buffer, blocks with gaps, trends, local min/max, thermal-capacity boost, daily/hourly cost accumulation, `restoreState` |
| `positional_pi.json` (225) | `lib/shared/adaptive/positional-pi-controller.ts` | all exported helpers as function cases + `PositionalPIController` step sequences (pause, flow-behind, at-limit, restore, reset, setParams) |
| `heating_controller.json` (11) | `lib/tuya/adaptive/heating-controller.ts` | PI sequences with thermal inertia / dynamic dead band, history cap, restore, parameter validation |
| `weighted_decision.json` (965) | `lib/tuya/adaptive/weighted-decision-maker.ts` | thinned grid of heating/COP/price/thermal/coast actions × confidence metrics × priorities |
| `cop_optimizer.json` (4) | `lib/tuya/adaptive/cop-optimizer.ts` | per strategy: action grid before and after 150 learning samples, estimated COP lookup, diagnostics, state; restore with stale buckets |
| `defrost_learner.json` (2) | `lib/shared/adaptive/defrost-learner.ts` | learning sequence (clock per event) with penalty grids (static humidity model, exact/interp/extrapolation), restore |
| `adaptive_settings.json` (139) | `setpoint-range.ts`, `pi-controller-settings.ts`, `optimizer-settings.ts`, `indoor-staleness.ts`, `building-model-blocking.ts` | function cases |
| `building_model_learner.json` (40) | `lib/shared/adaptive/building-model-learner.ts` | synthetic 1R1C houses (as in `test/unit/building-model-learner.characterization.test.js`) and the measured outdoor series `test/simulation/building-model-review/adr064-buitentemp-2026-10-18.json`; `getModel` after every sample, periodic `getState`; invalid samples, gaps, interrupts, settings changes, soft reset, emitter delay, `restoreState` accept/reject/projection; `getPIntMultiplier`, `forgettingFactorMigration` |
| `emitter_delay.json` (138) | `lib/shared/adaptive/emitter-delay.ts` | `resolveEmitterType`, `emitterDelayStartMinutes`; estimator fed a week of samples from houses with 0/90/240 min emitter lag (with interrupt, gap, start change), diagnostics hourly, state + restore |
| `model_history.json` (1) | `lib/shared/adaptive/model-history.ts` | sample sequence with partial hours and a gap, `getMean`, restore |
| `heating_power_history.json` (9) | `lib/shared/adaptive/heating-power-history.ts` | `thermalPowerKw`; 9-day sample sequence, `getMaxHourlyMeanKw`, restore |
| `preheat.json` (347) | `lib/shared/utils/preheat-calculator.ts` | categories, empirical duration, blended physical estimate grid |
| `curve_calculator.json` (184) | `lib/shared/curve-calculator.ts` | parse/validate/evaluate/fallback over curve strings incl. errors |
| `time_schedule.json` (518) | `lib/shared/time-schedule-calculator.ts` | parse/validate/evaluate at instants around DST, timezones undefined(UTC)/Amsterdam/New York/Kolkata |
| `seasonal_mode.json` (396) | `lib/shared/seasonal-mode-calculator.ts` | dates across the year and boundaries |
| `linear_curve.json` (78) | `app.ts` (`calculate_linear_heating_curve`, `calculate_curve_value` card listeners) | listeners captured from the compiled `app.js` with a stub Homey `App` class |
| `time_format.json` (341) | `lib/shared/utils/time-format.ts` | all helpers over DST instants and four zones |
| `measured_power.json` (168) | `lib/shared/measured-power.ts` | `selectMeasuredPower` grid |
| `defrost_24h_counter.json` (2) | `lib/shared/defrost-24h-counter.ts` | restore filtering, record, window trimming |
| `power_threshold_monitor.json` (1) | `lib/shared/power-threshold-monitor.ts` | per-Flow thresholds (invalid ones ignored), 5 % hysteresis re-arm, 5-min cooldown, reset |
| `building_insights.json` (597) | `lib/tuya/services/building-insights-service.ts` | the four `detect*` methods + `findClosestProfile` for models × diagnostics (blocked/learning) × language × profile × dynamic pricing × pre-heat conditions; `checkPreHeatThreshold`; one `forceInsightAnalysis` sequence (fatigue, drift, capabilities, store) |
| `performance_report.json` (80) | `lib/tuya/services/performance-report-service.ts` | `generateReport()` for 80 seeded capability/setting/language combinations |
| `wind_correction.json` (9) | `lib/tuya/services/wind-correction-service.ts` | received wind values, 1 h TTL, forecast fallback, manual/learned/default alpha, EMA learning + persistence, lookup table, restore |
| `weather_forecast.json` (173) | `lib/shared/services/weather-forecast-service.ts` | `calculateAdvice` (12 h and 6 h), COP correction %, `getTempAt` for injected forecasts (rising/dropping/stable/...; humidity; wind; linear vs learned COP lookup; static vs learned defrost; building τ); `estimateCop` grid; `isLocationUserSet`; Open-Meteo parsing with mocked `fetch` and cache fallback |
| `energy_tracking.json` (4) | `lib/tuya/services/energy-tracking-service.ts` | 10-s ticks with internal/external power, gaps, disconnects, TTL, real `EnergyPriceOptimizer` cost accumulation, milestones, daily threshold, midnight reset, new-day reset on init |
| `adaptive_control_cycle.json` (19) | `lib/tuya/services/adaptive-control-service.ts` | `executeControlCycle()` closed loop (see below) |

### Adaptive control harness

The real `AdaptiveControlService` runs with a mock device; the real heating controller, positional
PI, decision maker, price optimizer, COP optimizer and wind correction are used. Stubbed:
`externalTemperature` (scripted indoor value and staleness), `buildingModel` (fixed diagnostics,
model and scripted thermal action) and `weatherForecast` (no forecast; outdoor temperature comes
from the heat-pump sensor because the location is not user-set). Each 5-minute cycle records its
inputs, `adlar_simulated_target`, the service's internal state (accumulator, coast counters,
integral, target shift, basis, PI history, ...), fired flow triggers with tokens, capability writes,
the parsed `adaptive_control_diagnostics` JSON and notifications. When `apply` is true the user flow
copies the recommendation to `target_temperature` after the cycle; a toy house (formula in
`input.house`) moves the indoor temperature. Scenarios: classic PI (applied / not applied, manual
setpoint change, confident building model with thermal action, coast overshoot and watchdog),
positional radiator/floor/manual (app curve, heat-pump curve, coast, defrost/DHW pause), mode
switches, indoor stale (classic and positional, with notifications), skipped cycles, price optimizer
(classic and positional: price triggers, blocks, trend, daily cost), COP optimizer (classic and
positional), wind correction, custom PI settings and setpoint range.

## Not covered

- `lib/tuya/services/building-model-service.ts` and `external-temperature-service.ts` as services
  (stubbed in the adaptive harness; their pure parts — learner, histories, staleness — are covered).
- Connection/transport (`tuya-connection-service.ts`), flow-card manager, capability health,
  dashboards and widgets (not ported).
- `RollingCOPCalculator.checkAndTriggerCOPChanges` (private, never called).
