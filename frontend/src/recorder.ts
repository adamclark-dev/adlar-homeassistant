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
