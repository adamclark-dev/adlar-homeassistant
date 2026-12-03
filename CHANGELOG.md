# Changelog

All notable changes to this integration are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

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
