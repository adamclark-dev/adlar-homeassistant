// Reads Home Assistant's recorder over the websocket for the Insights charts. No backend storage
// of its own: the panel asks HA for the history and long-term statistics of the hub's entities.
//
// Message shapes verified against HA 2026.11 core:
// - history/history_during_period (components/history/websocket_api.py): start_time, end_time,
//   entity_ids, include_start_time_state, significant_changes_only, minimal_response,
//   no_attributes -> {entity_id: [{s, a?, lu, lc?}]} (compressed format, lu/lc epoch seconds),
//   `{}` when nothing is recorded or the period starts in the future.
// - recorder/statistics_during_period (components/recorder/websocket_api.py): start_time,
//   end_time, statistic_ids (non-empty), period, types -> {statistic_id: [{start, end, ...types}]}
//   with start/end in epoch milliseconds; ids without statistics are absent.

import type {
  HistoryResult,
  HistoryState,
  HomeAssistant,
  StatisticType,
  StatisticsPeriod,
  StatisticsResult,
} from "./types";

export interface ChartPoint {
  /** Epoch ms. */
  t: number;
  /** null = no value (unavailable/unknown): a gap in the line. */
  v: number | null;
}

/** [start, end] epoch ms. */
export type Interval = [number, number];

export const HOUR_MS = 3600e3;
export const DAY_MS = 864e5;

/**
 * State history for a period. `attributes` keeps every row's attributes (climate entities, whose
 * current/target temperature are attributes); otherwise only the state is fetched, which is
 * much smaller. Climate is a "significant" domain, so attribute-only changes are included.
 */
export const fetchHistory = async (
  hass: HomeAssistant,
  entityIds: string[],
  start: Date,
  end: Date,
  attributes: boolean,
): Promise<HistoryResult> => {
  if (!entityIds.length) return {};
  return (
    (await hass.callWS<HistoryResult | null>({
      type: "history/history_during_period",
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      entity_ids: entityIds,
      include_start_time_state: true,
      significant_changes_only: true,
      minimal_response: !attributes,
      no_attributes: !attributes,
    })) ?? {}
  );
};

/** Long-term statistics (only for sensors with a state_class). */
export const fetchStatistics = async (
  hass: HomeAssistant,
  statisticIds: string[],
  start: Date,
  end: Date,
  period: StatisticsPeriod,
  types: StatisticType[],
): Promise<StatisticsResult> => {
  if (!statisticIds.length) return {};
  return (
    (await hass.callWS<StatisticsResult | null>({
      type: "recorder/statistics_during_period",
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      statistic_ids: statisticIds,
      period,
      types,
    })) ?? {}
  );
};

const rowTime = (row: HistoryState, start: number): number => Math.max(start, row.lu * 1000);

const toNumber = (value: unknown): number | null => {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && value.trim() !== "") {
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }
  return null;
};

/** Numeric state rows -> points ("unavailable"/"unknown" become gaps). */
export const statePoints = (rows: HistoryState[] | undefined, start: number): ChartPoint[] =>
  (rows ?? []).map((r) => ({ t: rowTime(r, start), v: toNumber(r.s) }));

/** A numeric attribute -> points; rows without attributes keep the previous value. */
export const attributePoints = (
  rows: HistoryState[] | undefined,
  key: string,
  start: number,
): ChartPoint[] => {
  const out: ChartPoint[] = [];
  let prev: number | null = null;
  for (const r of rows ?? []) {
    const unavailable = r.s === "unavailable" || r.s === "unknown";
    if (r.a) prev = toNumber(r.a[key]);
    const v = unavailable ? null : prev;
    // Skip repeats: attribute rows repeat when an unrelated attribute changed.
    if (out.length && out[out.length - 1]!.v === v) continue;
    out.push({ t: rowTime(r, start), v });
  }
  return out;
};

/** Time spans where `pred` holds, the last one running until `end`. */
export const intervals = (
  rows: HistoryState[] | undefined,
  pred: (row: HistoryState) => boolean,
  start: number,
  end: number,
): Interval[] => {
  const out: Interval[] = [];
  let since: number | null = null;
  for (const r of rows ?? []) {
    const t = rowTime(r, start);
    const on = pred(r);
    if (on && since === null) since = t;
    else if (!on && since !== null) {
      if (t > since) out.push([since, t]);
      since = null;
    }
  }
  if (since !== null && end > since) out.push([since, end]);
  return out;
};

/** Local midnight of `daysAgo` days before today (DST safe: calendar arithmetic). */
export const localDayStart = (daysAgo: number, now = new Date()): Date =>
  new Date(now.getFullYear(), now.getMonth(), now.getDate() - daysAgo);

/** "2026-12-06" -> local midnight (epoch ms). */
export const isoDayStart = (iso: string): number => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1).getTime();
};

const dayKey = (d: Date): string => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;

export interface DayValue {
  /** Local midnight, epoch ms. */
  t: number;
  v: number | null;
}

/** Empty local-day slots for the last `days` days including today. */
export const daySlots = (days: number, now = new Date()): DayValue[] =>
  Array.from({ length: days }, (_, i) => ({ t: localDayStart(days - 1 - i, now).getTime(), v: null }));

/** Daily statistics rows -> one value per day slot: the day's change, else its max. */
export const dailyFromStatistics = (
  slots: DayValue[],
  rows: StatisticsResult[string] | undefined,
): DayValue[] => {
  const byDay = new Map<string, number>();
  for (const row of rows ?? []) {
    const v = row.change ?? row.max ?? null;
    if (v !== null && Number.isFinite(v)) byDay.set(dayKey(new Date(row.start)), v);
  }
  return slots.map((s) => ({ t: s.t, v: byDay.get(dayKey(new Date(s.t))) ?? null }));
};

/**
 * Fallback for sensors without long-term statistics (a daily total that resets at midnight):
 * the highest value recorded on each local day.
 */
export const dailyMaxFromHistory = (
  slots: DayValue[],
  rows: HistoryState[] | undefined,
): DayValue[] => {
  const byDay = new Map<string, number>();
  const first = slots[0]?.t ?? 0;
  for (const row of rows ?? []) {
    // The start-time state still holds the previous day's total (before the midnight reset).
    if (row.lu * 1000 <= first) continue;
    const v = toNumber(row.s);
    if (v === null) continue;
    const key = dayKey(new Date(row.lu * 1000));
    byDay.set(key, Math.max(v, byDay.get(key) ?? -Infinity));
  }
  return slots.map((s) => ({ t: s.t, v: byDay.get(dayKey(new Date(s.t))) ?? null }));
};

const PERIOD_MS: Record<"5minute" | "hour", number> = { "5minute": 5 * 60e3, hour: HOUR_MS };

/** Statistics period for a chart range: 5-minute means up to a day, hourly means beyond. */
export const seriesPeriod = (rangeMs: number): "5minute" | "hour" =>
  rangeMs <= DAY_MS ? "5minute" : "hour";

/** Mean statistics rows -> points at each period start; a missing period becomes a gap. */
export const meanPoints = (
  rows: StatisticsResult[string] | undefined,
  periodMs: number,
): ChartPoint[] => {
  const out: ChartPoint[] = [];
  let prevEnd: number | null = null;
  for (const row of rows ?? []) {
    if (prevEnd !== null && row.start - prevEnd >= periodMs) out.push({ t: prevEnd, v: null });
    const v = row.mean;
    out.push({ t: row.start, v: v !== null && v !== undefined && Number.isFinite(v) ? v : null });
    prevEnd = row.end;
  }
  return out;
};

/**
 * Chart points of numeric sensors over a period: long-term statistics (mean per 5 minutes or per
 * hour, much cheaper than raw history on a slow recorder), raw history only for ids without
 * statistics (no state_class).
 */
export const fetchSeries = async (
  hass: HomeAssistant,
  ids: string[],
  start: number,
  end: number,
): Promise<Record<string, ChartPoint[]>> => {
  if (!ids.length) return {};
  const period = seriesPeriod(end - start);
  const stats = await fetchStatistics(hass, ids, new Date(start), new Date(end), period, ["mean"]);
  const out: Record<string, ChartPoint[]> = {};
  const missing: string[] = [];
  for (const id of ids) {
    if (stats[id]?.length) out[id] = meanPoints(stats[id], PERIOD_MS[period]);
    else missing.push(id);
  }
  if (missing.length) {
    const hist = await fetchHistory(hass, missing, new Date(start), new Date(end), false);
    for (const id of missing) out[id] = statePoints(hist[id], start);
  }
  return out;
};

export interface DailyResult {
  values: Record<string, DayValue[]>;
  /** Ids without daily statistics: only today is filled (from history of today). */
  noStats: string[];
}

/**
 * Daily totals of sensors: daily statistics (the day's change, else its max). Ids without
 * statistics never get days of raw history: only today's maximum is read.
 */
export const fetchDaily = async (
  hass: HomeAssistant,
  ids: string[],
  slots: DayValue[],
  now = new Date(),
): Promise<DailyResult> => {
  if (!ids.length || !slots.length) return { values: {}, noStats: [] };
  const stats = await fetchStatistics(hass, ids, new Date(slots[0]!.t), now, "day", ["change", "max"]);
  const values: Record<string, DayValue[]> = {};
  const noStats = ids.filter((id) => !stats[id]?.length);
  for (const id of ids) if (stats[id]?.length) values[id] = dailyFromStatistics(slots, stats[id]);
  if (noStats.length) {
    const today = slots.slice(-1);
    const hist = await fetchHistory(hass, noStats, new Date(today[0]!.t), now, false);
    for (const id of noStats) {
      const v = dailyMaxFromHistory(today, hist[id])[0]?.v ?? null;
      values[id] = slots.map((s, i) => ({ t: s.t, v: i === slots.length - 1 ? v : null }));
    }
  }
  return { values, noStats };
};
