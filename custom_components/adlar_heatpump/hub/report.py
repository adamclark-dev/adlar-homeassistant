"""Weekly heating report of the hub (0.10.0): build it and deliver it on schedule.

The report (:func:`..core.report.weekly.build_weekly_report`) reads the daily statistics of
this entry's smart manager and of every other loaded water heater entry of the integration
(Fjord, :attr:`SmartManager.stats <..smart.manager.SmartManager.stats>`), the self-tuning curve
log of adaptive control and the hub settings. It is served by the websocket command
``adlar_heatpump/hub/report`` and delivered by :class:`WeeklyReporter`:

* the hub settings ``report_day`` / ``report_time`` (local time) set the weekly moment; once a
  minute the reporter checks whether it is due (:func:`..core.report.weekly.report_due`, a
  delivery missed while Home Assistant was down is sent up to 12 hours late, never twice;
  the last delivery is persisted with the statistics);
* event ``adlar_heatpump_event`` type ``weekly_report`` fires every week (summary, SCOP, cost,
  recommendation, panel path);
* ``report_notify``: ``""`` = no notification, ``persistent`` = a persistent notification,
  ``notify.<name>`` = that notify action with the text summary and the panel link.

0.11.0: the COP figures come from the energy ledgers (:mod:`..core.energy.ledger`) of this
entry (split into space heating / hot water when the Aurora heats a tank), of the water heaters
and, for the system COP, of every loaded entry that measures heat (see
:meth:`SmartManager.system_ledgers <..smart.manager.SmartManager.system_ledgers>`).
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..core.report.weekly import (
    PANEL_REPORT_PATH,
    ReportContext,
    WaterHeaterInput,
    build_weekly_report,
    report_due,
    summary_text,
)

if TYPE_CHECKING:
    from .. import AdlarConfigEntry
    from .manager import HubManager

_LOGGER = logging.getLogger(__name__)

CHECK_INTERVAL = timedelta(minutes=1)
EVENT_WEEKLY_REPORT = "weekly_report"


def _now_ms() -> float:
    return dt_util.utcnow().timestamp() * 1000


def _water_heaters(hass: HomeAssistant, entry_id: str) -> list[WaterHeaterInput]:
    """Daily statistics of the other loaded water heater entries (no space heating)."""
    result: list[WaterHeaterInput] = []
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        if entry.entry_id == entry_id:
            continue
        runtime = getattr(entry, "runtime_data", None)
        profile = getattr(runtime, "profile", None)
        smart = getattr(runtime, "smart", None)
        if profile is None or smart is None or profile.water_heater is None:
            continue
        if "space_heating" in profile.features:
            continue
        ledger = smart.ledger if "ledger" in smart.groups else None
        result.append(WaterHeaterInput(entry.title, smart.stats, ledger))
    return result


def report_context(hub: HubManager) -> ReportContext:
    """Return the settings the recommendation rules look at."""
    smart = hub.smart
    settings = smart.settings if smart is not None else {}
    mode = settings.get("adaptive_control_mode")
    hub_settings = hub.settings
    return ReportContext(
        price_aware=hub_settings.price_aware,
        autotune_enabled=bool(settings.get("adaptive_curve_autotune")),
        positional=isinstance(mode, str) and mode.startswith("positional"),
        cycle_guard=getattr(hub_settings, "cycle_guard", None),
        min_run_min=hub_settings.min_run_min,
    )


def build_report(
    hub: HubManager, weeks_back: int = 0, now_ms: float | None = None
) -> dict[str, Any]:
    """Build the weekly report of a hub (``weeks_back`` 0..7)."""
    smart = hub.smart
    if smart is None:
        raise HomeAssistantError("No smart features for this heat pump")
    controller = smart.controller
    report = build_weekly_report(
        smart.stats,
        now_ms=_now_ms() if now_ms is None else now_ms,
        tz=smart.tz,
        weeks_back=weeks_back,
        context=report_context(hub),
        curve_log=controller.autotune.log if controller is not None else (),
        water_heaters=_water_heaters(hub.hass, hub.entry.entry_id),
        ledger=smart.ledger,
        ledger_split="ledger_split" in smart.groups,
        system_ledgers=[ledger for _title, ledger in smart.system_ledgers()[0]],
    )
    report["title"] = hub.entry.title
    report["panel_path"] = PANEL_REPORT_PATH
    return report


class WeeklyReporter:
    """Delivers the weekly report on the configured day and time (see the module docstring)."""

    def __init__(self, hass: HomeAssistant, entry: AdlarConfigEntry, hub: HubManager) -> None:
        """Create the reporter (started with :meth:`async_start`)."""
        self.hass = hass
        self.entry = entry
        self.hub = hub
        self._unsub: CALLBACK_TYPE | None = None

    @callback
    def async_start(self) -> None:
        """Check once a minute whether a delivery is due."""
        if self._unsub is None:
            self._unsub = async_track_time_interval(
                self.hass, self._async_tick, CHECK_INTERVAL, cancel_on_shutdown=True
            )

    @callback
    def async_stop(self) -> None:
        """Stop checking."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    async def _async_tick(self, _now: datetime) -> None:
        smart = self.hub.smart
        if smart is None:
            return
        settings = self.hub.settings
        now_ms = _now_ms()
        due = report_due(
            now_ms,
            smart.tz,
            getattr(settings, "report_day", "sun"),
            getattr(settings, "report_time", "18:00"),
            smart.report_last_sent_ms,
        )
        if due is None:
            return
        # first, and saved: a failing delivery is not retried every minute, a restart does not
        # send it again
        await smart.async_mark_report_sent(now_ms)
        try:
            await self.async_deliver(now_ms)
        except Exception:
            _LOGGER.exception("%s: building the weekly report failed", self.entry.title)

    async def async_deliver(self, now_ms: float | None = None) -> dict[str, Any]:
        """Build this week's report, fire the event and send the notification."""
        report = build_report(self.hub, 0, now_ms)
        title = f"{self.entry.title}: weekly heating report"
        text = summary_text(report, self.entry.title)
        current = report["current"]
        self.hub.coordinator.async_fire_event(
            EVENT_WEEKLY_REPORT,
            {
                "summary": text,
                "period_start": report["period"]["start"],
                "period_end": report["period"]["end"],
                "scop": current["scop"],
                "system_cop": current["system_cop"],
                "cost": current["cost"],
                "electricity_kwh": current["electricity_kwh"],
                "recommendation": report["recommendation"]["key"],
                "recommendation_text": report["recommendation"]["text"],
                "panel_path": PANEL_REPORT_PATH,
            },
        )
        target = getattr(self.hub.settings, "report_notify", "")
        _LOGGER.info(
            "%s: weekly report %s – %s (%s), recommendation %s",
            self.entry.title,
            report["period"]["start"],
            report["period"]["end"],
            target or "no notification",
            report["recommendation"]["key"],
        )
        if target == "persistent":
            persistent_notification.async_create(
                self.hass,
                f"{text}\n\n[Open the report]({PANEL_REPORT_PATH})",
                title=title,
                notification_id=f"{DOMAIN}_{self.entry.entry_id}_weekly_report",
            )
        elif target.startswith("notify."):
            service = target.split(".", 1)[1]
            if not self.hass.services.has_service("notify", service):
                _LOGGER.warning(
                    "%s: weekly report not sent, action %s does not exist", self.entry.title, target
                )
                return report
            data: dict[str, Any] = {
                "title": title,
                "message": f"{text}\nOpen the report: {PANEL_REPORT_PATH}",
            }
            if service.startswith("mobile_app_"):  # tapping the notification opens the panel
                data["data"] = {"url": PANEL_REPORT_PATH, "clickAction": PANEL_REPORT_PATH}
            try:
                await self.hass.services.async_call("notify", service, data, blocking=True)
            except Exception as err:  # noqa: BLE001 - best effort, logged
                _LOGGER.warning("%s: sending the weekly report failed: %s", self.entry.title, err)
        return report
