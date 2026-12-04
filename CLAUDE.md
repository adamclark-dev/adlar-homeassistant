# CLAUDE.md

Guidance for Claude Code (claude.ai/code) in this repository.

## What this is

A native **Home Assistant custom integration** (`adlar_heatpump`, distributed via the Home Assistant Marketplace, formerly HACS; `hacs.json` is still the manifest it reads) for Adlar
heat pumps over the **local Tuya protocol** (tinytuya, protocol 3.3/3.4/3.5). Models: Aurora II
(full smart features), Fjord Pro and Fjord I/II (experimental, energy tracking only). It is a
port of the former Homey TypeScript app; the smart-feature logic is a faithful port of that code.

## 🚨 Code change and git authorization policy

1. **Analyze first**: investigate bugs/feature requests and present findings and a proposed
   solution before changing code.
2. **Wait for approval**: do not change code (or use agents that change code) without explicit
   user approval.
3. **Git is read-only by default**: `git status`, `git diff`, `git log`, `git show` are fine.
   `git add`, `commit`, `push`, `tag`, `merge`, `rebase`, `cherry-pick`, `reset --hard` or any
   other repository-modifying git operation is **forbidden** unless the user explicitly asks
   ("commit this"). Never commit automatically; always show what will be committed first.
   Only the `github-release-manager` agent may tag/commit/push, and only for a release the user
   requested: run `git status`, ask which files to include, stage everything relevant, verify,
   then commit/tag/push after confirmation.

## Layout

```
custom_components/adlar_heatpump/
  __init__.py config_flow.py coordinator.py tuya_client.py entity.py <platform>.py
  discovery.py  LAN broadcast scan (config flow + runtime IP rediscovery, device_unreachable issue)
  diagnostics.py services.yaml strings.json translations/{en,nl,de,fr}.json icons.json brand/
  profiles/  data-only DPS definitions per model (base.py, aurora.py, fjord.py)
  core/      pure logic: cop/ energy/ adaptive/ building/ forecast/ report/ calculators/ util/
             hub/
  smart/     HA glue running core/: manager (timers, Stores, events), entities, sources,
             price entity adapter, weather fetch, integration actions, options schema
  hub/       heating hub glue (Aurora): manager (rooms, TRV writes, heat on/off, input of
             adaptive control), room/house entities, websocket API, sidebar panel; pure logic
             in core/hub/
  frontend/  built panel bundle (adlar-heating-panel.js, committed; do not edit by hand)
frontend/    panel source (Lit 3 + TypeScript + Vite), builds into the folder above
tests/       pytest (pytest-homeassistant); tests/parity/ compares core/ with TS goldens
examples/lovelace-dashboard.yaml
```

## Rules

- **`core/` has no Home Assistant imports and no I/O.** Time is injected (`now_ms` epoch ms or an
  aware UTC `datetime`, time zone as `ZoneInfo`); never read the wall clock or random there.
  State classes expose JSON-serialisable `to_dict()`/`from_dict()` (or `export_data`/`import_data`).
- **JS-compatible math**: where the TypeScript used `Math.round`, `toFixed`, `String(number)`,
  `parseFloat`, `Math.min/max`, use `core/util/jscompat.py` (`js_round`, `js_round_to`,
  `js_to_fixed`, `js_number_str`, ...). Never use Python `round()` for ported math (banker's rounding).
- Each `core/` module keeps a one-line docstring naming the TS file it ports; deliberate deviations
  from the TS are listed in the module docstring.
- **Parity fixtures** in `tests/parity/fixtures/` are frozen goldens captured from the TypeScript,
  which is no longer in the repo: never edit them. Deliberate deviations go in the test's
  `DEVIATIONS` dict.
- **HA 2026.11 conventions**: `entry.runtime_data` (typed `AdlarConfigEntry`, never `hass.data`);
  `DataUpdateCoordinator(config_entry=...)` fed by push via `async_set_updated_data`;
  `_attr_has_entity_name = True` + `translation_key`; `DeviceInfo` on every entity;
  `OptionsFlowWithReload` with `section()`s and `add_suggested_values_to_schema`; reconfigure
  flow; schemas with **`probatio`** (not voluptuous); climate/water_heater
  `native_current_temperature`/`native_target_temperature`/`native_temperature_unit`;
  integration actions registered in `async_setup`; diagnostics redact `local_key`, `device_id`, host.
- **Async**: tinytuya is synchronous; call it only via `hass.async_add_executor_job`, serialized by
  the client lock. Schedule with HA helpers (`async_track_time_interval`,
  `async_track_point_in_time`, `async_call_later`), never bare `asyncio.sleep` loops.
- **Persistence**: `homeassistant.helpers.storage.Store` — `adlar_heatpump.<entry_id>.smart`
  (state, 60 s delayed save) and `adlar_heatpump.<entry_id>.history` (rolling COP + SCOP, 10 min
  delayed save); both saved on unload/stop and removed with the entry.
- **Translations**: every user-visible string lives in `strings.json` and in
  `translations/{en,nl,de,fr}.json` (same keys; `en.json` equals `strings.json`). Add new strings
  in all four languages.
- Logging via `logging.getLogger(__name__)`; no `print`. Full type hints; no `Any` casts to silence mypy.
- Events: `adlar_heatpump_event` with `type` = the former Homey trigger id.
- **Cloud sign-in is setup-only** (`cloud.py`, tuya-device-sharing-sdk): the Smart Life / Tuya Smart
  QR login in the config/reconfigure flow only reads device ID and local key; tokens stay on the flow
  instance (never stored in an entry, never logged) and runtime stays local. The client id
  `HA_3y9q4ak7g4ephrvke` / schema `haauthorize` are borrowed from HA core's `tuya` integration.

## Commands

```bash
pip install -r requirements_test.txt   # Python 3.14
ruff check . && ruff format --check .
mypy custom_components
pytest                                 # or pytest tests/parity -q
```

CI: `.github/workflows/validate.yml` (hassfest + HACS) and `tests.yml` (ruff, mypy, pytest).
Version lives in `custom_components/adlar_heatpump/manifest.json` (and `pyproject.toml`);
record changes in `CHANGELOG.md`.
