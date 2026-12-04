// Pure helpers for week schedules (comfort periods per weekday) and the decorative timeline.

import { html, nothing, type TemplateResult } from "lit";
import { DAYS, type Day, type Period, type WeekSchedule } from "./types";

export const MAX_PERIODS = 6;
const DAY_MIN = 24 * 60;

/** "HH:MM" -> minutes since midnight ("24:00" -> 1440); NaN when malformed. */
export const toMinutes = (hhmm: string): number => {
  const m = /^(\d{2}):(\d{2})$/.exec(hhmm);
  if (!m) return Number.NaN;
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (h > 24 || min > 59 || (h === 24 && min !== 0)) return Number.NaN;
  return h * 60 + min;
};

export const fromMinutes = (minutes: number): string => {
  const m = Math.max(0, Math.min(DAY_MIN, Math.round(minutes)));
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
};

export const emptyWeek = (): WeekSchedule =>
  Object.fromEntries(DAYS.map((d) => [d, [] as Period[]])) as unknown as WeekSchedule;

export const cloneWeek = (w: WeekSchedule): WeekSchedule =>
  Object.fromEntries(DAYS.map((d) => [d, (w[d] ?? []).map((p) => ({ ...p }))])) as unknown as WeekSchedule;

/** Localised weekday name (2024-01-01 was a Monday). */
export const dayName = (lang: string, day: Day, style: "long" | "short" = "long"): string =>
  new Intl.DateTimeFormat(lang, { weekday: style, timeZone: "UTC" }).format(
    new Date(Date.UTC(2024, 0, 1 + DAYS.indexOf(day))),
  );

export type PeriodError = { field: "start" | "end"; message: string };

/** Validation errors per period index (missing, end <= start, overlap). */
export const validateDay = (periods: Period[]): (PeriodError | null)[] => {
  const errors: (PeriodError | null)[] = periods.map((p) => {
    const s = toMinutes(p.start);
    const e = toMinutes(p.end);
    if (Number.isNaN(s) || s >= DAY_MIN) return { field: "start", message: "Enter a start time." };
    if (Number.isNaN(e)) return { field: "end", message: "Enter an end time." };
    if (e <= s) return { field: "end", message: "The end must be after the start." };
    return null;
  });
  const order = periods
    .map((p, i) => ({ i, s: toMinutes(p.start), e: toMinutes(p.end) }))
    .filter((x) => errors[x.i] === null)
    .sort((a, b) => a.s - b.s);
  for (let k = 1; k < order.length; k++) {
    const prev = order[k - 1]!;
    const cur = order[k]!;
    if (cur.s < prev.e) {
      errors[cur.i] = {
        field: "start",
        message: `Overlaps the period ${periods[prev.i]!.start}–${periods[prev.i]!.end}.`,
      };
    }
  }
  if (periods.length > MAX_PERIODS) {
    errors[MAX_PERIODS] ??= { field: "start", message: `At most ${MAX_PERIODS} periods per day.` };
  }
  return errors;
};

export const weekValid = (w: WeekSchedule): boolean =>
  DAYS.every((d) => validateDay(w[d]).every((e) => e === null));

/** Sorted copy, as the backend stores it. */
export const normalizeWeek = (w: WeekSchedule): WeekSchedule =>
  Object.fromEntries(
    DAYS.map((d) => [
      d,
      [...w[d]].sort((a, b) => toMinutes(a.start) - toMinutes(b.start)).map((p) => ({ ...p })),
    ]),
  ) as unknown as WeekSchedule;

/** A sensible next period: after the last one, two hours long. */
export const suggestPeriod = (periods: Period[]): Period | null => {
  if (periods.length >= MAX_PERIODS) return null;
  const ends = periods.map((p) => toMinutes(p.end)).filter((m) => !Number.isNaN(m));
  const start = ends.length ? Math.max(...ends) : 6 * 60;
  if (start >= DAY_MIN) return null;
  return { start: fromMinutes(start), end: fromMinutes(Math.min(DAY_MIN, start + 120)) };
};

export const weekIsEmpty = (w: WeekSchedule): boolean => DAYS.every((d) => !w[d]?.length);

/** Decorative 24 h bar with comfort periods; the accessible content lives elsewhere. */
export const renderDayBar = (periods: Period[]): TemplateResult =>
  html`<div class="day-bar" aria-hidden="true">
    ${periods.map((p) => {
      const s = toMinutes(p.start);
      const e = toMinutes(p.end);
      if (Number.isNaN(s) || Number.isNaN(e) || e <= s) return nothing;
      return html`<span
        class="period"
        style="inset-inline-start:${(s / DAY_MIN) * 100}%;inline-size:${((e - s) / DAY_MIN) * 100}%"
      ></span>`;
    })}
  </div>`;

/** Hour labels above the bars (decorative). */
export const renderHourScale = (): TemplateResult =>
  html`<div class="hour-scale" aria-hidden="true">
    ${[0, 6, 12, 18, 24].map(
      (h) => html`<span style="inset-inline-start:${(h / 24) * 100}%">${String(h).padStart(2, "0")}</span>`,
    )}
  </div>`;
