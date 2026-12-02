# Contributing

Thanks for taking the time to contribute to the Adlar Heat Pump Home Assistant integration.

## Reporting bugs

Open an issue with:

- Home Assistant version, integration version, heat pump model and Tuya protocol version.
- What you expected and what happened, with steps to reproduce.
- Debug logs (`logger: logs: custom_components.adlar_heatpump: debug`) and the integration's
  diagnostics download (credentials are redacted automatically).

## Development

```bash
python3.14 -m venv .venv && source .venv/bin/activate
pip install -r requirements_test.txt
ruff check . && ruff format --check .
mypy custom_components
pytest
```

Guidelines (see `CLAUDE.md` for details):

- `custom_components/adlar_heatpump/core/` is pure Python: no Home Assistant imports, no I/O,
  time is passed in. Use `core/util/jscompat.py` for JavaScript-compatible rounding/formatting.
- Follow current Home Assistant integration conventions (`runtime_data`, entity translation
  keys, config/options flow sections).
- Add every user-visible string to `strings.json` and `translations/{en,nl,de,fr}.json`.
- Add tests for new behaviour; never edit the frozen parity fixtures in `tests/parity/fixtures/`.
- Keep pull requests focused and add an entry to `CHANGELOG.md`.
