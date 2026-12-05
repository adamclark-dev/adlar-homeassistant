import { html, svg, type TemplateResult } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import type { HomeAssistant, HubWarning, Timestamp } from "./types";

export const fireEvent = (
  node: EventTarget,
  type: string,
  detail: unknown = {},
  options: { bubbles?: boolean; composed?: boolean } = {},
): void => {
  node.dispatchEvent(
    new CustomEvent(type, {
      detail,
      bubbles: options.bubbles ?? true,
      composed: options.composed ?? true,
    }),
  );
};

/** Navigate inside the HA frontend the same way HA's own navigate() does. */
export const navigate = (path: string, replace = false): void => {
  if (replace) history.replaceState(history.state, "", path);
  else history.pushState(null, "", path);
  fireEvent(window, "location-changed", { replace });
};

/** True when an HA frontend element is registered (lazy elements may be missing in a panel). */
export const haDefined = (tag: string): boolean => customElements.get(tag) !== undefined;

/** Accepts ISO strings or epoch seconds/milliseconds. */
export const parseTime = (value: Timestamp | undefined): Date | null => {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") return new Date(value < 1e12 ? value * 1000 : value);
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
};

export const locale = (hass: HomeAssistant): string =>
  hass.locale?.language ?? hass.language ?? navigator.language;

export const fmtNum = (
  hass: HomeAssistant,
  value: number | null | undefined,
  digits = 1,
  unit = "",
): string => {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const n = new Intl.NumberFormat(locale(hass), {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
  return unit ? `${n}${unit === "%" ? "" : " "}${unit}` : n;
};

export const tempUnit = (hass: HomeAssistant): string =>
  hass.config.unit_system?.temperature ?? "°C";

export const fmtTemp = (hass: HomeAssistant, value: number | null | undefined): string =>
  fmtNum(hass, value, 1, tempUnit(hass));

export const fmtSigned = (hass: HomeAssistant, value: number | null | undefined): string => {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const s = fmtNum(hass, Math.abs(value), 1, tempUnit(hass));
  return value > 0 ? `+${s}` : value < 0 ? `−${s}` : s;
};

export const fmtCost = (hass: HomeAssistant, value: number | null | undefined): string => {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const currency = hass.config.currency;
  try {
    if (currency) {
      return new Intl.NumberFormat(locale(hass), { style: "currency", currency }).format(value);
    }
  } catch {
    // Unknown currency code: fall through to a plain number.
  }
  return fmtNum(hass, value, 2);
};

export const fmtTime = (hass: HomeAssistant, d: Date | null): string =>
  d ? new Intl.DateTimeFormat(locale(hass), { timeStyle: "short" }).format(d) : "—";

const sameDay = (a: Date, b: Date): boolean =>
  a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

/** "22:00" today, else "Tue 22:00" within a week, else a short date and time. */
export const fmtWhen = (hass: HomeAssistant, d: Date | null, now = new Date()): string => {
  if (!d) return "—";
  if (sameDay(d, now)) return fmtTime(hass, d);
  const opts: Intl.DateTimeFormatOptions =
    Math.abs(d.getTime() - now.getTime()) < 6 * 864e5
      ? { weekday: "short", hour: "2-digit", minute: "2-digit" }
      : { dateStyle: "medium", timeStyle: "short" };
  return new Intl.DateTimeFormat(locale(hass), opts).format(d);
};

const pad = (n: number): string => String(n).padStart(2, "0");

/** Date -> value for <input type="datetime-local"> in the browser's time zone. */
export const toLocalInput = (d: Date | null): string =>
  d
    ? `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
    : "";

/** <input type="datetime-local"> value (local wall clock) -> ISO string with offset Z. */
export const fromLocalInput = (value: string): string | null => {
  if (!value) return null;
  const d = new Date(value); // date-time without offset parses as local time
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
};

export const entityName = (hass: HomeAssistant, entityId: string): string =>
  hass.states[entityId]?.attributes.friendly_name ?? entityId;

export const areaName = (hass: HomeAssistant, areaId: string | null): string =>
  (areaId && hass.areas?.[areaId]?.name) || areaId || "";

/** Area of an entity: its own registry area, else its device's area. */
export const entityArea = (hass: HomeAssistant, entityId: string): string | null => {
  const ent = hass.entities?.[entityId];
  if (!ent) return null;
  if (ent.area_id) return ent.area_id;
  return (ent.device_id && hass.devices?.[ent.device_id]?.area_id) || null;
};

const WARNING_TEXT: Record<string, string> = {
  trv_unavailable: "A radiator valve is unavailable",
  sensor_stale: "A temperature sensor has not reported recently",
  sensor_unavailable: "A temperature sensor is unavailable",
  conflict: "A radiator valve is also controlled by another integration (RoomMind / Better Thermostat)",
  no_valve: "No valve position is known for a radiator valve; demand uses the room deficit only",
  no_valve_any:
    "Your TRVs don't report valve position, so demand is based on room temperatures",
  heat_pump_unavailable: "The heat pump is unavailable",
  dhw_only: "The heat pump is in a hot-water-only mode; space heating is not possible",
  no_rooms: "No rooms configured yet",
  too_many_rooms:
    "There are more areas with radiator valves than the hub can hold (50 rooms); some areas have no room",
  no_temperature: "No temperature is known for this room (sensor and radiator valves unavailable)",
  adaptive_control_off:
    "Adaptive control is off or does not apply its setpoint; the flow adjustment is shown but not applied",
  heat_pump_cooling: "The heat pump is cooling; the hub does not switch it",
  no_price_data:
    "Price-aware heating is on, but no electricity price data is available; it is inactive until prices arrive",
  heat_pump_off:
    "A room calls for heat but the heat pump was switched off outside the hub; switch it on to heat",
  heating_curve_active:
    "The heat pump's own heating curve is active and overrides the adaptive control setpoint. Set Heating curve to Off; for weather compensation use Positional mode with \"Copy once into the app curve\"",
  trv_not_responding:
    "A radiator valve does not respond to setpoint changes; the hub retries less and less often",
};

export const warningText = (hass: HomeAssistant, w: HubWarning, roomName?: string): string => {
  const base = WARNING_TEXT[w.key] ?? w.key.replaceAll("_", " ");
  const parts: string[] = [];
  if (roomName) parts.push(roomName);
  if (w.entity_id) parts.push(entityName(hass, w.entity_id));
  if (w.curve) parts.push(`curve ${w.curve}`);
  const since = parseTime(w.since);
  const last = parseTime(w.last_seen);
  if (since || last) {
    const label = w.last_seen_kind === "last_seen" ? "last seen" : "last report";
    const when = [
      since ? `not responding since ${fmtWhen(hass, since)}` : "",
      last ? `${since ? "(" : ""}${label} ${fmtWhen(hass, last)}${since ? ")" : ""}` : "",
    ].filter(Boolean);
    parts.push(when.join(" "));
  }
  return parts.length ? `${base}: ${parts.join(" · ")}` : base;
};

const REASON_TEXT: Record<string, string> = {
  valve_open: "A valve is fully open and its room is still below target",
  valves_throttled: "All calling valves are throttling",
  no_demand: "No room is calling for heat",
  hold: "Holding",
  min_run: "Waiting for minimum run time",
  min_off: "Waiting for minimum off time",
  deficit: "Following the weighted room deficit",
  disabled: "Hub disabled",
  off: "Flow control off",
  cycle_guard: "Cycle guard: holding heating off so the compressor runs longer, fewer times",
};

export const reasonText = (reason: string | null | undefined): string =>
  reason ? (REASON_TEXT[reason] ?? reason.replaceAll("_", " ")) : "—";

/** Inline SVG icon from an @mdi/js path; decorative unless a label is given. */
export const icon = (path: string, label?: string): TemplateResult =>
  html`<svg
    class="icon"
    viewBox="0 0 24 24"
    aria-hidden=${label ? "false" : "true"}
    role=${ifDefined(label ? "img" : undefined)}
    aria-label=${ifDefined(label)}
    focusable="false"
  >
    ${svg`<path d=${path}></path>`}
  </svg>`;

let uid = 0;
export const nextId = (prefix: string): string => `${prefix}-${++uid}`;
