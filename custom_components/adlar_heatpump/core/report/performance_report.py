"""Port of lib/tuya/services/performance-report-service.ts (performance score report).

``generate_report`` takes the values the TS read from the Homey device: a mapping of
capability id → value (a key that is absent means the device does not have the capability),
the device settings, the language, whether dynamic pricing is active and the current time.
The localized text tables (nl/en/de/fr) are kept exactly as in the TS, including the Dutch
detail strings the TS used for every language.

Deviation from the TypeScript: FIX #8 — the default building profile in the building detail is
``average`` (the setting's real default) instead of ``medium``.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
import json
import math
from typing import Any, Final

from ..util.jscompat import js_round, js_template_value, js_to_fixed

TOTAL_DOMAINS: Final = 7
DEFAULT_BUILDING_PROFILE: Final = "average"
DOMAIN_WEIGHTS: Final = {
    "efficiency": 2.0,
    "building": 1.0,
    "defrost": 1.0,
    "energy": 1.5,
    "pricing": 1.0,
    "telemetry": 1.5,
    "health": 1.5,
}
DOMAIN_ORDER: Final = (
    "efficiency",
    "building",
    "defrost",
    "energy",
    "pricing",
    "telemetry",
    "health",
)

TRANSLATIONS: Final[dict[str, dict[str, Any]]] = {
    "nl": {
        "ratings": {
            "excellent": "uitstekend",
            "good": "goed",
            "fair": "matig",
            "poor": "slecht",
        },
        "recommendations": {
            "defrost_high": (
                "Defrost-frequentie is hoger dan normaal bij deze temperatuur — "
                "controleer buitenunit"
            ),
            "cop_stable": "COP-trend is stabiel — goede prestatie",
            "cop_low": "COP is lager dan verwacht — controleer verwarmingscurve-instelling",
            "cop_excellent": "Uitstekende COP-waarde — warmtepomp werkt zeer efficiënt",
            "building_learning": (
                "Gebouwmodel is nog aan het leren — scores worden nauwkeuriger na meer data"
            ),
            "delta_high": "Water ΔT is hoog — controleer waterdebiet en filter",
            "delta_low": "Water ΔT is laag — debiet mogelijk te hoog of lage warmtevraag",
            "lift_high": "Temperature lift is hoog — verwarmingscurve mogelijk te steil ingesteld",
            "supply_high": (
                "Aanvoertemperatuur is hoger dan optimaal — overweeg lagere curve-instelling"
            ),
            "supply_low": "Aanvoertemperatuur is laag — controleer of warmtevraag wordt gehaald",
            "superheat_high": "Discharge superheat is hoog — EEV-afstelling kan inefficiënt zijn",
            "superheat_low": (
                "Discharge superheat is laag — risico op nat koelmiddel bij compressor"
            ),
            "condenser_dirty": (
                "Condensatie approach is hoog — warmtewisselaar mogelijk vervuild of kalk"
            ),
            "pressure_high": (
                "Druktemperatuurverschil is hoog — mogelijk overbelasting of koudemiddeltekort"
            ),
            "no_flow": "Geen waterdebiet bij actieve compressor — controleer circulatiepomp",
            "disconnect_high": "Veel verbindingsonderbrekingen — controleer WiFi-signaalsterkte",
            "energy_high": "Energieverbruik is hoger dan gemiddeld voor dit seizoen",
            "pricing_savings": (
                "Dynamisch tarief: er is bespaard door slim gebruik van goedkope uren"
            ),
        },
        "summaryTemplate": (
            "Je warmtepomp presteert {rating} ({score}/100 op basis van {scored} "
            "van {total} domeinen)."
        ),
        "summaryPartial": " {missing} niet beschikbaar.",
        "summaryDisabled": " Activeer {disabled} voor een vollediger rapport.",
        "domainNames": {
            "efficiency": "Efficiëntie",
            "building": "Gebouwmodel",
            "defrost": "Ontdooiing",
            "energy": "Energie",
            "pricing": "Energieprijzen",
            "telemetry": "Telemetrie",
            "health": "Gezondheid",
        },
        "telemetry": {
            "normal_flow": "Normaal debiet",
            "high_flow": "Te hoog debiet of lage last",
            "low_flow": "Te laag debiet, pomp/filter controleren",
            "linear": "Lineair verband",
            "nonlinear": "Niet-lineair, lucht in systeem?",
            "curve_ok": "Verwarmingscurve passend",
            "curve_steep": "Verwarmingscurve te steil",
            "optimal_range": "Optimaal bereik",
            "too_high": "Te hoog ingesteld",
            "too_low": "Onderdimensionering of laag vermogen",
        },
    },
    "en": {
        "ratings": {
            "excellent": "excellent",
            "good": "good",
            "fair": "fair",
            "poor": "poor",
        },
        "recommendations": {
            "defrost_high": (
                "Defrost frequency is higher than normal for this temperature — check outdoor unit"
            ),
            "cop_stable": "COP trend is stable — good performance",
            "cop_low": "COP is lower than expected — check heating curve setting",
            "cop_excellent": "Excellent COP value — heat pump operates very efficiently",
            "building_learning": (
                "Building model is still learning — scores will become more accurate with more data"
            ),
            "delta_high": "Water ΔT is high — check water flow rate and filter",
            "delta_low": "Water ΔT is low — flow rate may be too high or low heat demand",
            "lift_high": "Temperature lift is high — heating curve may be set too steep",
            "supply_high": (
                "Supply temperature is higher than optimal — consider lower curve setting"
            ),
            "supply_low": "Supply temperature is low — check if heat demand is being met",
            "superheat_high": "Discharge superheat is high — EEV adjustment may be inefficient",
            "superheat_low": (
                "Discharge superheat is low — risk of liquid refrigerant at compressor"
            ),
            "condenser_dirty": (
                "Condensation approach is high — heat exchanger may be fouled or scaled"
            ),
            "pressure_high": (
                "Pressure temperature spread is high — possible overload or refrigerant shortage"
            ),
            "no_flow": "No water flow with active compressor — check circulation pump",
            "disconnect_high": "Many connection interruptions — check WiFi signal strength",
            "energy_high": "Energy consumption is higher than average for this season",
            "pricing_savings": "Dynamic tariff: savings achieved by smart use of cheap hours",
        },
        "summaryTemplate": (
            "Your heat pump is performing {rating} ({score}/100 based on {scored} "
            "of {total} domains)."
        ),
        "summaryPartial": " {missing} not available.",
        "summaryDisabled": " Enable {disabled} for a more complete report.",
        "domainNames": {
            "efficiency": "Efficiency",
            "building": "Building model",
            "defrost": "Defrost",
            "energy": "Energy",
            "pricing": "Energy prices",
            "telemetry": "Telemetry",
            "health": "Health",
        },
        "telemetry": {
            "normal_flow": "Normal flow",
            "high_flow": "Too high flow or low demand",
            "low_flow": "Too low flow, check pump/filter",
            "linear": "Linear relation",
            "nonlinear": "Non-linear, air in system?",
            "curve_ok": "Heating curve fitting",
            "curve_steep": "Heating curve too steep",
            "optimal_range": "Optimal range",
            "too_high": "Set too high",
            "too_low": "Undersized or low power",
        },
    },
    "de": {
        "ratings": {
            "excellent": "ausgezeichnet",
            "good": "gut",
            "fair": "mäßig",
            "poor": "schlecht",
        },
        "recommendations": {
            "defrost_high": (
                "Abtaufrequenz ist höher als normal bei dieser Temperatur — Außengerät prüfen"
            ),
            "cop_stable": "COP-Trend ist stabil — gute Leistung",
            "cop_low": "COP ist niedriger als erwartet — Heizkurve-Einstellung prüfen",
            "cop_excellent": "Ausgezeichneter COP-Wert — Wärmepumpe arbeitet sehr effizient",
            "building_learning": (
                "Gebäudemodell lernt noch — Bewertungen werden mit mehr Daten genauer"
            ),
            "delta_high": "Wasser ΔT ist hoch — Wasserdurchfluss und Filter prüfen",
            "delta_low": (
                "Wasser ΔT ist niedrig — Durchfluss möglicherweise zu hoch oder geringe "
                "Wärmenachfrage"
            ),
            "lift_high": (
                "Temperaturdifferenz ist hoch — Heizkurve möglicherweise zu steil eingestellt"
            ),
            "supply_high": (
                "Vorlauftemperatur ist höher als optimal — niedrigere Kurveneinstellung erwägen"
            ),
            "supply_low": "Vorlauftemperatur ist niedrig — prüfen ob Wärmebedarf gedeckt wird",
            "superheat_high": (
                "Heißgas-Überhitzung ist hoch — EEV-Einstellung kann ineffizient sein"
            ),
            "superheat_low": (
                "Heißgas-Überhitzung ist niedrig — Risiko von flüssigem Kältemittel am Kompressor"
            ),
            "condenser_dirty": (
                "Kondensationsannäherung ist hoch — Wärmetauscher möglicherweise "
                "verschmutzt oder verkalkt"
            ),
            "pressure_high": (
                "Drucktemperaturunterschied ist hoch — mögliche Überlastung oder Kältemittelmangel"
            ),
            "no_flow": "Kein Wasserdurchfluss bei aktivem Kompressor — Umwälzpumpe prüfen",
            "disconnect_high": "Viele Verbindungsunterbrechungen — WiFi-Signalstärke prüfen",
            "energy_high": "Energieverbrauch ist höher als üblich für diese Jahreszeit",
            "pricing_savings": (
                "Dynamischer Tarif: Einsparungen durch kluge Nutzung günstiger Stunden"
            ),
        },
        "summaryTemplate": (
            "Ihre Wärmepumpe arbeitet {rating} ({score}/100 basierend auf {scored} "
            "von {total} Bereichen)."
        ),
        "summaryPartial": " {missing} nicht verfügbar.",
        "summaryDisabled": " Aktivieren Sie {disabled} für einen vollständigeren Bericht.",
        "domainNames": {
            "efficiency": "Effizienz",
            "building": "Gebäudemodell",
            "defrost": "Abtauung",
            "energy": "Energie",
            "pricing": "Energiepreise",
            "telemetry": "Telemetrie",
            "health": "Gesundheit",
        },
        "telemetry": {
            "normal_flow": "Normaler Durchfluss",
            "high_flow": "Zu hoher Durchfluss oder geringe Last",
            "low_flow": "Zu geringer Durchfluss, Pumpe/Filter prüfen",
            "linear": "Linearer Zusammenhang",
            "nonlinear": "Nicht-linear, Luft im System?",
            "curve_ok": "Heizkurve passend",
            "curve_steep": "Heizkurve zu steil",
            "optimal_range": "Optimaler Bereich",
            "too_high": "Zu hoch eingestellt",
            "too_low": "Unterdimensioniert oder geringe Leistung",
        },
    },
    "fr": {
        "ratings": {
            "excellent": "excellent",
            "good": "bon",
            "fair": "moyen",
            "poor": "mauvais",
        },
        "recommendations": {
            "defrost_high": (
                "La fréquence de dégivrage est supérieure à la normale pour cette "
                "température — vérifier l'unité extérieure"
            ),
            "cop_stable": "Tendance COP stable — bonne performance",
            "cop_low": "COP inférieur aux attentes — vérifier le réglage de la courbe de chauffe",
            "cop_excellent": (
                "Excellente valeur COP — la pompe à chaleur fonctionne très efficacement"
            ),
            "building_learning": (
                "Le modèle de bâtiment est en cours d'apprentissage — les scores "
                "deviendront plus précis avec plus de données"
            ),
            "delta_high": "ΔT eau élevé — vérifier le débit d'eau et le filtre",
            "delta_low": (
                "ΔT eau faible — débit possiblement trop élevé ou faible demande de chaleur"
            ),
            "lift_high": (
                "L'élévation de température est élevée — la courbe de chauffe est "
                "peut-être trop raide"
            ),
            "supply_high": (
                "Température de départ supérieure à l'optimal — envisager un réglage de "
                "courbe plus bas"
            ),
            "supply_low": (
                "Température de départ faible — vérifier si la demande de chaleur est satisfaite"
            ),
            "superheat_high": (
                "Surchauffe de refoulement élevée — le réglage EEV peut être inefficace"
            ),
            "superheat_low": (
                "Surchauffe de refoulement faible — risque de réfrigérant liquide au compresseur"
            ),
            "condenser_dirty": (
                "Approche de condensation élevée — échangeur de chaleur possiblement "
                "encrassé ou entartré"
            ),
            "pressure_high": (
                "Écart de température de pression élevé — surcharge possible ou manque "
                "de réfrigérant"
            ),
            "no_flow": (
                "Pas de débit d'eau avec compresseur actif — vérifier la pompe de circulation"
            ),
            "disconnect_high": (
                "Nombreuses interruptions de connexion — vérifier la force du signal WiFi"
            ),
            "energy_high": "Consommation d'énergie supérieure à la moyenne pour cette saison",
            "pricing_savings": (
                "Tarif dynamique : économies réalisées par une utilisation intelligente "
                "des heures creuses"
            ),
        },
        "summaryTemplate": (
            "Votre pompe à chaleur fonctionne {rating} ({score}/100 basé sur "
            "{scored} sur {total} domaines)."
        ),
        "summaryPartial": " {missing} non disponible(s).",
        "summaryDisabled": " Activez {disabled} pour un rapport plus complet.",
        "domainNames": {
            "efficiency": "Efficacité",
            "building": "Modèle bâtiment",
            "defrost": "Dégivrage",
            "energy": "Énergie",
            "pricing": "Prix énergie",
            "telemetry": "Télémétrie",
            "health": "Santé",
        },
        "telemetry": {
            "normal_flow": "Débit normal",
            "high_flow": "Débit trop élevé ou faible demande",
            "low_flow": "Débit trop faible, vérifier pompe/filtre",
            "linear": "Relation linéaire",
            "nonlinear": "Non-linéaire, air dans le système?",
            "curve_ok": "Courbe de chauffe adaptée",
            "curve_steep": "Courbe de chauffe trop raide",
            "optimal_range": "Plage optimale",
            "too_high": "Réglage trop élevé",
            "too_low": "Sous-dimensionné ou faible puissance",
        },
    },
}


def _reject_constant(value: str) -> float:
    raise ValueError(f"invalid JSON constant {value}")


def _fixed(value: float, digits: int) -> float:
    return float(js_to_fixed(value, digits))


class _Context:
    """Inputs of one report run."""

    def __init__(
        self,
        capabilities: Mapping[str, Any],
        settings: Mapping[str, Any],
        language: str | None,
        has_dynamic_pricing: bool,
    ) -> None:
        self.capabilities = capabilities
        self.settings = settings
        self.lang = language if language and language in TRANSLATIONS else "en"
        self.t: dict[str, Any] = TRANSLATIONS[self.lang]
        self.has_dynamic_pricing = has_dynamic_pricing

    def cap_num(self, capability_id: str) -> float | None:
        if capability_id not in self.capabilities:
            return None
        value = self.capabilities[capability_id]
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return value
        return None

    def cap(self, capability_id: str) -> Any:
        return self.capabilities.get(capability_id)

    def setting(self, key: str) -> Any:
        return self.settings.get(key)


def score_to_rating(score: float, t: Mapping[str, Any]) -> str:
    """Localized rating for a 0–100 score."""
    ratings = t["ratings"]
    if score >= 90:
        return str(ratings["excellent"])
    if score >= 70:
        return str(ratings["good"])
    if score >= 50:
        return str(ratings["fair"])
    return str(ratings["poor"])


# ── domains ──────────────────────────────────────────────────────────────────


def _score_efficiency(ctx: _Context) -> dict[str, Any]:
    t = ctx.t
    if ctx.setting("cop_calculation_enabled") is False:
        return {"status": "disabled", "reason": t["domainNames"]["efficiency"]}

    cop = ctx.cap_num("adlar_cop")
    cop_daily = ctx.cap_num("adlar_cop_daily")
    scop = ctx.cap_num("adlar_scop")
    if cop is None and cop_daily is None:
        return {"status": "unavailable", "reason": "No COP data"}

    primary = cop_daily if cop_daily is not None else (cop if cop is not None else 0)
    if primary >= 4.0:
        score = 95
    elif primary >= 3.5:
        score = 85
    elif primary >= 3.0:
        score = 75
    elif primary >= 2.5:
        score = 60
    elif primary >= 2.0:
        score = 45
    else:
        score = 25

    if scop is not None and scop >= 3.5:
        score = min(100, score + 5)

    detail = f"COP {js_to_fixed(cop if cop is not None else 0, 1)}"
    if cop_daily is not None:
        detail += f", dag-COP {js_to_fixed(cop_daily, 1)}"
    if scop is not None:
        detail += f", SCOP {js_to_fixed(scop, 1)}"
    return {
        "status": "scored",
        "score": score,
        "rating": score_to_rating(score, t),
        "detail": detail,
    }


def _building_confidence(raw: Any) -> float | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        diag = json.loads(raw, parse_constant=_reject_constant)
    except ValueError:
        return None
    if not isinstance(diag, dict):
        return None
    learning = diag.get("learning")
    confidence = learning.get("confidence") if isinstance(learning, dict) else None
    if confidence is None:
        confidence = diag.get("confidence")
    if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
        return confidence
    return None


def _score_building(ctx: _Context) -> dict[str, Any]:
    t = ctx.t
    if ctx.setting("adaptive_control_enabled") is False:
        return {"status": "disabled", "reason": t["domainNames"]["building"]}

    ua = ctx.cap_num("adlar_building_ua")
    tau = ctx.cap_num("adlar_building_tau")
    confidence = _building_confidence(ctx.cap("building_model_diagnostics"))

    if ua is None and tau is None:
        return {"status": "unavailable", "reason": "No building model data"}
    if confidence is not None and confidence < 30:
        return {"status": "learning", "reason": f"Confidence {js_to_fixed(confidence, 0)}%"}

    score = min(100, js_round(confidence)) if confidence is not None else 70
    if ua is not None and ua < 0.1:
        score = min(100, score + 5)
    elif ua is not None and ua > 0.3:
        score = max(0, score - 10)

    profile = ctx.setting("building_profile") or DEFAULT_BUILDING_PROFILE  # FIX #8
    detail = f"UA {js_to_fixed(ua, 2)}" if ua is not None else ""
    if tau is not None:
        detail += f"{', ' if ua is not None else ''}τ {js_to_fixed(tau, 1)}h"
    detail += f", {js_template_value(profile)} profiel"
    return {
        "status": "scored",
        "score": score,
        "rating": score_to_rating(score, t),
        "detail": detail,
    }


def _score_defrost(ctx: _Context) -> dict[str, Any]:
    t = ctx.t
    count = ctx.cap_num("adlar_defrost_count_24h")
    minutes = ctx.cap_num("adlar_defrost_minutes_24h")
    if count is None and minutes is None:
        return {"status": "unavailable", "reason": "No defrost data"}

    defrost_count = count if count is not None else 0
    defrost_minutes = minutes if minutes is not None else 0
    if defrost_count == 0:
        score = 100
    elif defrost_count <= 3:
        score = 90
    elif defrost_count <= 6:
        score = 75
    elif defrost_count <= 10:
        score = 55
    else:
        score = 35

    if defrost_minutes > 30:
        score = max(0, score - 15)
    elif defrost_minutes > 15:
        score = max(0, score - 5)

    penalty_pct = js_round((defrost_minutes / 1440) * 100) if defrost_minutes > 0 else 0
    detail = (
        f"{js_template_value(defrost_count)} cycli, {js_template_value(defrost_minutes)}min, "
        f"{js_template_value(penalty_pct)}% COP-verlies"
    )
    return {
        "status": "scored",
        "score": score,
        "rating": score_to_rating(score, t),
        "detail": detail,
    }


def _score_energy(ctx: _Context) -> dict[str, Any]:
    t = ctx.t
    cost_daily = ctx.cap_num("adlar_energy_cost_daily")
    energy_daily = ctx.cap_num("adlar_external_energy_daily")
    power = ctx.cap_num("measure_power")
    if cost_daily is None and energy_daily is None and power is None:
        return {"status": "unavailable", "reason": "No energy data"}

    score = 80
    if energy_daily is not None and energy_daily > 0:
        avg_power = (energy_daily / 24) * 1000
        if avg_power < 400:
            score = 95
        elif avg_power < 700:
            score = 85
        elif avg_power < 1200:
            score = 70
        elif avg_power < 2000:
            score = 55
        else:
            score = 40

    parts: list[str] = []
    if energy_daily is not None:
        parts.append(f"{js_to_fixed(energy_daily, 1)} kWh vandaag")
    if power is not None:
        parts.append(f"{js_template_value(js_round(power))}W huidig")
    if cost_daily is not None:
        parts.append(f"€{js_to_fixed(cost_daily, 2)}/dag")
    return {
        "status": "scored",
        "score": score,
        "rating": score_to_rating(score, t),
        "detail": ", ".join(parts) or "Energie tracking actief",
    }


def _score_pricing(ctx: _Context) -> dict[str, Any]:
    t = ctx.t
    if ctx.setting("price_optimizer_enabled") is False:
        return {"status": "disabled", "reason": t["domainNames"]["pricing"]}
    if not ctx.has_dynamic_pricing:
        return {"status": "unavailable", "reason": "Geen dynamische energieprijzen"}

    current_price = ctx.cap_num("adlar_energy_price_current")
    cost_daily = ctx.cap_num("adlar_energy_cost_daily")
    score = 75
    detail = f"€{js_to_fixed(current_price, 4)}/kWh" if current_price is not None else ""
    if cost_daily is not None:
        detail += f", €{js_to_fixed(cost_daily, 2)}/dag"
    detail += ", dynamisch tarief"
    return {
        "status": "scored",
        "score": score,
        "rating": score_to_rating(score, t),
        "detail": detail,
    }


def _telemetry_checks(ctx: _Context) -> tuple[dict[str, dict[str, Any]], bool]:
    """Return the eight telemetry checks keyed by name (TS order) and whether the compressor runs."""
    tel = ctx.t["telemetry"]
    inlet = ctx.cap_num("measure_temperature.temp_top")
    outlet = ctx.cap_num("measure_temperature.temp_bottom")
    discharge = ctx.cap_num("measure_temperature.venting_temp")
    ambient = ctx.cap_num("measure_temperature.around_temp")
    high_sat = ctx.cap_num("measure_temperature.temp_current_f")
    low_sat = ctx.cap_num("measure_temperature.top_temp_f")
    condenser = ctx.cap_num("measure_temperature.bottom_temp_f")
    compressor_freq = ctx.cap_num("measure_frequency.compressor_strength")
    flow = ctx.cap_num("measure_water")
    active = ctx.cap("adlar_state_compressor_state") is True or (
        compressor_freq is not None and compressor_freq > 0
    )
    checks: dict[str, dict[str, Any]] = {}

    if inlet is not None and outlet is not None and active:
        abs_delta = abs(outlet - inlet)
        if 3 <= abs_delta <= 6:
            ok, interp = True, tel["normal_flow"]
        elif abs_delta < 3:
            ok, interp = False, tel["high_flow"]
        else:
            ok, interp = False, tel["low_flow"]
        checks["waterDelta"] = {
            "value": _fixed(abs_delta, 1),
            "optimal": "3-6",
            "ok": ok,
            "interpretation": interp,
        }
    else:
        checks["waterDelta"] = {"ok": True, "interpretation": "Compressor inactief"}

    if compressor_freq is not None and inlet is not None and outlet is not None and active:
        abs_delta = abs(outlet - inlet)
        expected = compressor_freq * 0.1
        ratio = abs_delta / expected if expected > 0 else 1
        corr_ok = 0.3 <= ratio <= 3.0
        checks["deltaVsCompressor"] = {
            "correlation": _fixed(min(1, ratio), 2),
            "ok": corr_ok,
            "interpretation": tel["linear"] if corr_ok else tel["nonlinear"],
        }
    else:
        checks["deltaVsCompressor"] = {"ok": True, "interpretation": "N/A"}

    flow_check: dict[str, Any] = {}
    if flow is not None:
        flow_check["flow"] = flow
    flow_check["compressorActive"] = active
    flow_check["ok"] = not active or flow is None or flow > 0
    checks["flowIndication"] = flow_check

    if discharge is not None and high_sat is not None and active:
        superheat = discharge - high_sat
        checks["dischargeSuperHeat"] = {
            "value": _fixed(superheat, 1),
            "optimal": "10-40",
            "ok": 10 <= superheat <= 40,
        }
    else:
        checks["dischargeSuperHeat"] = {"ok": True}

    if condenser is not None and outlet is not None and active:
        approach = condenser - outlet
        checks["condensationApproach"] = {
            "value": _fixed(approach, 1),
            "optimal": "0-5",
            "ok": 0 <= approach <= 5,
        }
    else:
        checks["condensationApproach"] = {"ok": True}

    if high_sat is not None and low_sat is not None and active:
        spread = high_sat - low_sat
        checks["pressureTempSpread"] = {
            "value": _fixed(spread, 1),
            "optimal": "20-60",
            "ok": 20 <= spread <= 60,
        }
    else:
        checks["pressureTempSpread"] = {"ok": True}

    if outlet is not None and ambient is not None and active:
        lift = outlet - ambient
        if lift < 30:
            lift_rating, lift_ok = "bonus", True
        elif lift <= 45:
            lift_rating, lift_ok = "normaal", True
        else:
            lift_rating, lift_ok = "penalty", False
        checks["temperatureLift"] = {
            "value": _fixed(lift, 1),
            "ok": lift_ok,
            "rating": lift_rating,
            "interpretation": tel["curve_ok"] if lift_ok else tel["curve_steep"],
        }
    else:
        checks["temperatureLift"] = {"ok": True, "rating": "N/A"}

    if outlet is not None and active:
        supply_ok = 35 <= outlet <= 45
        if supply_ok:
            interpretation = tel["optimal_range"]
        elif outlet > 45:
            interpretation = tel["too_high"]
        else:
            interpretation = tel["too_low"]
        checks["supplyTempOptimality"] = {
            "value": _fixed(outlet, 1),
            "optimal": "35-45",
            "ok": supply_ok,
            "interpretation": interpretation,
        }
    else:
        checks["supplyTempOptimality"] = {"ok": True}

    return checks, active


_CHECK_WEIGHTS: Final = (
    ("waterDelta", 1),
    ("deltaVsCompressor", 1),
    ("flowIndication", 1),
    ("dischargeSuperHeat", 1),
    ("condensationApproach", 1),
    ("pressureTempSpread", 1),
    ("temperatureLift", 2),
    ("supplyTempOptimality", 2),
)


def _value_or_unknown(check: Mapping[str, Any]) -> str:
    value = check.get("value")
    return "?" if value is None else js_template_value(value)


def _score_telemetry(ctx: _Context) -> dict[str, Any]:
    checks, active = _telemetry_checks(ctx)

    total_weight = 0
    weighted_ok = 0
    for name, weight in _CHECK_WEIGHTS:
        total_weight += weight
        if checks[name]["ok"]:
            weighted_ok += weight
    score = js_round((weighted_ok / total_weight) * 100) if total_weight > 0 else 100
    ok_count = sum(1 for name, _ in _CHECK_WEIGHTS if checks[name]["ok"])
    n_checks = len(_CHECK_WEIGHTS)

    if active:
        detail = (
            f"ΔT {_value_or_unknown(checks['waterDelta'])}°C, "
            f"lift {_value_or_unknown(checks['temperatureLift'])}°C, "
            f"supply {_value_or_unknown(checks['supplyTempOptimality'])}°C, "
            f"{ok_count}/{n_checks} checks OK"
        )
    else:
        detail = f"Compressor inactief, {ok_count}/{n_checks} checks OK"

    return {
        "status": "scored",
        "score": score,
        "rating": score_to_rating(score, ctx.t),
        "detail": detail,
        "waterCircuit": {
            "waterDelta": checks["waterDelta"],
            "deltaVsCompressor": checks["deltaVsCompressor"],
            "flowIndication": checks["flowIndication"],
        },
        "refrigerantCircuit": {
            "dischargeSuperHeat": checks["dischargeSuperHeat"],
            "condensationApproach": checks["condensationApproach"],
            "pressureTempSpread": checks["pressureTempSpread"],
        },
        "operationalEfficiency": {
            "temperatureLift": checks["temperatureLift"],
            "supplyTempOptimality": checks["supplyTempOptimality"],
        },
    }


def _score_health(ctx: _Context) -> dict[str, Any]:
    t = ctx.t
    disconnects = ctx.cap_num("adlar_daily_disconnect_count")
    fault = ctx.cap("adlar_fault")
    connection_status = ctx.cap("adlar_connection_status")

    score = 100
    dc = disconnects if disconnects is not None else 0
    if dc > 10:
        score -= 30
    elif dc > 5:
        score -= 15
    elif dc > 2:
        score -= 5

    if fault and fault not in ("0", "", "none"):
        score -= 25
    if connection_status and connection_status not in ("connected", "online"):
        score -= 20
    score = max(0, min(100, score))

    fault_text = (
        f", fault: {js_template_value(fault)}" if fault and fault != "0" else ", geen fouten"
    )
    detail = f"{js_template_value(dc)} disconnects{fault_text}"
    return {
        "status": "scored",
        "score": score,
        "rating": score_to_rating(score, t),
        "detail": detail,
    }


# ── recommendations / summary ────────────────────────────────────────────────


def _collect_recommendations(
    scores: Mapping[str, dict[str, Any]], t: Mapping[str, Any]
) -> list[str]:
    recs: list[str] = []
    r = t["recommendations"]

    efficiency = scores["efficiency"]
    if efficiency["status"] == "scored":
        s = efficiency.get("score") or 0
        if s >= 90:
            recs.append(r["cop_excellent"])
        elif s >= 70:
            recs.append(r["cop_stable"])
        else:
            recs.append(r["cop_low"])

    if scores["building"]["status"] == "learning":
        recs.append(r["building_learning"])

    defrost = scores["defrost"]
    if defrost["status"] == "scored" and _score_or(defrost, 100) < 60:
        recs.append(r["defrost_high"])

    tel = scores["telemetry"]
    if tel["status"] == "scored":
        water = tel.get("waterCircuit") or {}
        refrigerant = tel.get("refrigerantCircuit") or {}
        operational = tel.get("operationalEfficiency") or {}

        delta = water.get("waterDelta")
        if delta and not delta["ok"]:
            value = delta.get("value")
            value = 0 if value is None else value
            recs.append(r["delta_low"] if value < 3 else r["delta_high"])
        flow = water.get("flowIndication")
        if flow and not flow["ok"]:
            recs.append(r["no_flow"])
        superheat = refrigerant.get("dischargeSuperHeat")
        if superheat and not superheat["ok"]:
            value = superheat.get("value")
            value = 25 if value is None else value
            recs.append(r["superheat_low"] if value < 10 else r["superheat_high"])
        approach = refrigerant.get("condensationApproach")
        if approach and not approach["ok"]:
            recs.append(r["condenser_dirty"])
        spread = refrigerant.get("pressureTempSpread")
        if spread and not spread["ok"]:
            recs.append(r["pressure_high"])
        lift = operational.get("temperatureLift")
        if lift and not lift["ok"]:
            recs.append(r["lift_high"])
        supply = operational.get("supplyTempOptimality")
        if supply and not supply["ok"]:
            value = supply.get("value")
            value = 40 if value is None else value
            recs.append(r["supply_high"] if value > 45 else r["supply_low"])

    health = scores["health"]
    if health["status"] == "scored" and _score_or(health, 100) < 70:
        recs.append(r["disconnect_high"])
    return recs


def _score_or(domain: Mapping[str, Any], default: float) -> float:
    score = domain.get("score")
    return default if score is None else float(score)


def _generate_summary(
    overall: float,
    rating: str,
    scored: int,
    scores: Mapping[str, dict[str, Any]],
    t: Mapping[str, Any],
) -> str:
    summary = (
        str(t["summaryTemplate"])
        .replace("{rating}", rating, 1)
        .replace("{score}", js_template_value(overall), 1)
        .replace("{scored}", str(scored), 1)
        .replace("{total}", str(TOTAL_DOMAINS), 1)
    )
    names = t["domainNames"]
    unavailable = [
        names.get(k, k) for k, v in scores.items() if v["status"] in ("unavailable", "learning")
    ]
    disabled = [names.get(k, k) for k, v in scores.items() if v["status"] == "disabled"]
    if unavailable:
        summary += str(t["summaryPartial"]).replace("{missing}", ", ".join(unavailable), 1)
    if disabled:
        summary += str(t["summaryDisabled"]).replace("{disabled}", ", ".join(disabled), 1)
    return summary


def _iso(now: datetime) -> str:
    utc = now.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def generate_report(
    capabilities: Mapping[str, Any],
    settings: Mapping[str, Any],
    *,
    language: str | None,
    has_dynamic_pricing: bool,
    now: datetime,
) -> dict[str, Any]:
    """Score the seven domains and build the report (TS ``PerformanceReport`` shape).

    ``capabilities`` maps Homey capability ids (e.g. ``adlar_cop_daily``,
    ``measure_temperature.temp_bottom``) to their values; absent keys are treated as
    capabilities the device does not have.
    """
    ctx = _Context(capabilities, settings, language, has_dynamic_pricing)
    t = ctx.t
    scores: dict[str, dict[str, Any]] = {
        "efficiency": _score_efficiency(ctx),
        "building": _score_building(ctx),
        "defrost": _score_defrost(ctx),
        "energy": _score_energy(ctx),
        "pricing": _score_pricing(ctx),
        "telemetry": _score_telemetry(ctx),
        "health": _score_health(ctx),
    }
    recommendations = _collect_recommendations(scores, t)

    scored_entries = [
        (k, v)
        for k, v in scores.items()
        if v["status"] == "scored" and isinstance(v.get("score"), (int, float))
    ]
    overall: float = 0
    if scored_entries:
        total_weight = 0.0
        weighted_sum = 0.0
        for key, val in scored_entries:
            weight = DOMAIN_WEIGHTS.get(key) or 1.0
            weighted_sum += val["score"] * weight
            total_weight += weight
        overall = js_round(weighted_sum / total_weight)

    rating = score_to_rating(overall, t)
    return {
        "timestamp": _iso(now),
        "overallScore": overall,
        "scoredDomains": len(scored_entries),
        "totalDomains": TOTAL_DOMAINS,
        "rating": rating.upper(),
        "scores": scores,
        "recommendations": recommendations,
        "summary": _generate_summary(overall, rating, len(scored_entries), scores, t),
    }
