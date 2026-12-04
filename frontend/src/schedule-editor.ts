// Week schedule editor: decorative 24 h bars plus an accessible per-day list of comfort periods.

import { LitElement, css, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { mdiArrowLeft, mdiContentCopy, mdiDelete, mdiPlus } from "@mdi/js";
import { errorMessage, saveRoom, setRoomMode } from "./api";
import {
  MAX_PERIODS,
  cloneWeek,
  dayName,
  emptyWeek,
  normalizeWeek,
  renderDayBar,
  renderHourScale,
  suggestPeriod,
  validateDay,
  weekValid,
} from "./schedule";
import { sharedStyles } from "./styles";
import { DAYS, type Day, type HomeAssistant, type HubConfig, type Room, type WeekSchedule } from "./types";
import { fireEvent, icon, locale } from "./util";

const same = (a: WeekSchedule, b: WeekSchedule): boolean =>
  JSON.stringify(normalizeWeek(a)) === JSON.stringify(normalizeWeek(b));

export class AdlarScheduleEditor extends LitElement {
  declare hass: HomeAssistant;
  declare entryId: string;
  declare config: HubConfig;
  /** Room from the route, or null to pick the first room. */
  declare roomId: string | null;
  declare isAdmin: boolean;
  declare basePath: string;
  declare private _selected: string | null;
  declare private _draft: WeekSchedule;
  declare private _base: WeekSchedule;
  declare private _touched: Set<Day>;
  declare private _submitted: boolean;
  declare private _saving: boolean;
  declare private _message: string;
  declare private _copyFrom: Day | null;

  static override properties = {
    hass: { attribute: false },
    entryId: { attribute: false },
    config: { attribute: false },
    roomId: { attribute: false },
    isAdmin: { attribute: false },
    basePath: { attribute: false },
    _selected: { state: true },
    _draft: { state: true },
    _base: { state: true },
    _touched: { state: true },
    _submitted: { state: true },
    _saving: { state: true },
    _message: { state: true },
    _copyFrom: { state: true },
  };

  private _routeFor: string | null | undefined = undefined;

  constructor() {
    super();
    this.roomId = null;
    this.isAdmin = false;
    this.basePath = "";
    this._selected = null;
    this._draft = emptyWeek();
    this._base = emptyWeek();
    this._touched = new Set();
    this._submitted = false;
    this._saving = false;
    this._message = "";
    this._copyFrom = null;
  }

  private get _room(): Room | undefined {
    return this.config.rooms.find((r) => r.id === this._selected);
  }

  private get _dirty(): boolean {
    return !same(this._draft, this._base);
  }

  protected override willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("roomId") && this._routeFor !== this.roomId) {
      this._routeFor = this.roomId;
      this._load(this.roomId ?? this.config?.rooms[0]?.id ?? null);
    } else if (changed.has("config") && this.config) {
      if (!this._room) {
        this._load(this.config.rooms[0]?.id ?? null);
      } else if (!same(this._room.schedule, this._base) && !this._dirty) {
        // Changed elsewhere (another tab, an action) and nothing edited here: follow it.
        this._load(this._selected);
      }
    }
  }

  private _load(roomId: string | null): void {
    this._selected = roomId;
    const room = this._room;
    this._base = cloneWeek(room?.schedule ?? emptyWeek());
    this._draft = cloneWeek(this._base);
    this._touched = new Set();
    this._submitted = false;
    this._message = "";
  }

  private _lang(): string {
    return locale(this.hass);
  }

  private _setDay(day: Day, periods: WeekSchedule[Day]): void {
    this._draft = { ...this._draft, [day]: periods };
    this._message = "";
  }

  private _edit(day: Day, index: number, field: "start" | "end", raw: string): void {
    // A period ending at midnight is entered as 00:00 and stored as "24:00".
    const value = field === "end" && raw === "00:00" ? "24:00" : raw;
    this._setDay(
      day,
      this._draft[day].map((p, i) => (i === index ? { ...p, [field]: value } : p)),
    );
  }

  private async _add(day: Day): Promise<void> {
    const p = suggestPeriod(this._draft[day]);
    if (!p) return;
    this._setDay(day, [...this._draft[day], p]);
    this._message = `Period added to ${dayName(this._lang(), day)}.`;
    await this.updateComplete;
    this.renderRoot
      .querySelector<HTMLInputElement>(`#p-${day}-${this._draft[day].length - 1}-start`)
      ?.focus();
  }

  private async _remove(day: Day, index: number): Promise<void> {
    const periods = this._draft[day].filter((_, i) => i !== index);
    this._setDay(day, periods);
    this._touched = new Set(this._touched).add(day);
    this._message = `Period removed from ${dayName(this._lang(), day)}.`;
    await this.updateComplete;
    const next = Math.min(index, periods.length - 1);
    this.renderRoot
      .querySelector<HTMLElement>(next >= 0 ? `#p-${day}-${next}-remove` : `#add-${day}`)
      ?.focus();
  }

  private _touch(day: Day): void {
    if (!this._touched.has(day)) this._touched = new Set(this._touched).add(day);
  }

  // ---- copy dialogs ----

  private _openCopyDay(day: Day): void {
    this._copyFrom = day;
    const dialog = this.renderRoot.querySelector<HTMLDialogElement>("#copy-day");
    dialog?.querySelector("form")?.reset();
    dialog?.showModal();
  }

  private _copyDay(e: SubmitEvent): void {
    const from = this._copyFrom;
    const form = e.target as HTMLFormElement;
    if ((e.submitter as HTMLButtonElement | null)?.value !== "copy" || !from) return;
    const days = new FormData(form).getAll("day") as Day[];
    if (!days.length) return;
    const next = { ...this._draft };
    for (const d of days) next[d] = this._draft[from].map((p) => ({ ...p }));
    this._draft = next;
    const lang = this._lang();
    this._message = `Copied ${dayName(lang, from)} to ${days.map((d) => dayName(lang, d)).join(", ")}. Save to apply.`;
  }

  private _openCopyRooms(): void {
    if (!this._validate()) return;
    const dialog = this.renderRoot.querySelector<HTMLDialogElement>("#copy-rooms");
    dialog?.querySelector("form")?.reset();
    dialog?.showModal();
  }

  private async _copyRooms(e: SubmitEvent): Promise<void> {
    if ((e.submitter as HTMLButtonElement | null)?.value !== "copy") return;
    const ids = new FormData(e.target as HTMLFormElement).getAll("room") as string[];
    const schedule = normalizeWeek(this._draft);
    const done: string[] = [];
    this._saving = true;
    try {
      // Sequential: few rooms, and each save bumps the config on the backend.
      for (const id of ids) {
        const room = this.config.rooms.find((r) => r.id === id);
        if (!room) continue;
        const saved = await saveRoom(this.hass, this.entryId, { ...room, schedule });
        fireEvent(this, "room-saved", { room: saved });
        done.push(saved.name);
      }
      this._message = done.length ? `Schedule copied to ${done.join(", ")}.` : "";
    } catch (err) {
      this._message = done.length ? `Schedule copied to ${done.join(", ")} only.` : "";
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    } finally {
      this._saving = false;
    }
  }

  // ---- save ----

  /** Shows all errors and focuses the first invalid field; true when valid. */
  private _validate(): boolean {
    if (weekValid(this._draft)) return true;
    this._submitted = true;
    this._message = "Fix the highlighted periods first.";
    void this.updateComplete.then(() =>
      this.renderRoot.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(),
    );
    return false;
  }

  private async _submit(e: SubmitEvent): Promise<void> {
    e.preventDefault();
    const room = this._room;
    if (!room || !this._validate()) return;
    this._saving = true;
    try {
      const saved = await saveRoom(this.hass, this.entryId, {
        ...room,
        schedule: normalizeWeek(this._draft),
      });
      fireEvent(this, "room-saved", { room: saved });
      this._base = cloneWeek(saved.schedule);
      this._draft = cloneWeek(saved.schedule);
      this._touched = new Set();
      this._submitted = false;
      this._message = "Schedule saved.";
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    } finally {
      this._saving = false;
    }
  }

  private async _useAuto(): Promise<void> {
    const room = this._room;
    if (!room?.id) return;
    try {
      await setRoomMode(this.hass, this.entryId, room.id, "auto");
      fireEvent(this, "room-saved", { room: { ...room, mode: "auto" } });
      this._message = `${room.name} now follows its schedule.`;
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    }
  }

  private _selectRoom(e: Event): void {
    const select = e.target as HTMLSelectElement;
    if (this._dirty && !confirm("Discard unsaved schedule changes?")) {
      select.value = this._selected ?? "";
      return;
    }
    const id = select.value;
    this._load(id);
    this._routeFor = id;
    fireEvent(this, "hub-navigate", {
      path: `${this.basePath}/schedule/${encodeURIComponent(id)}`,
      keepFocus: true,
    });
  }

  // ---- render ----

  private _renderDay(day: Day, disabled: boolean): TemplateResult {
    const lang = this._lang();
    const name = dayName(lang, day);
    const periods = this._draft[day];
    const show = this._submitted || this._touched.has(day);
    const errors = show ? validateDay(periods) : [];
    const headId = `d-${day}`;
    return html`<li class="day" aria-labelledby=${headId}>
      <div class="day-head">
        <div class="day-title">
          <h3 id=${headId}>${name}</h3>
          <span class="muted small">
            ${periods.length ? `${periods.length} comfort period${periods.length > 1 ? "s" : ""}` : "Eco all day"}
          </span>
        </div>
        <button
          id=${`add-${day}`}
          class="btn small-btn"
          type="button"
          ?disabled=${disabled || !suggestPeriod(periods)}
          @click=${() => this._add(day)}
        >
          ${icon(mdiPlus)}<span class="btn-text">Add</span><span class="visually-hidden"> period to ${name}</span>
        </button>
        <button
          class="btn small-btn"
          type="button"
          ?disabled=${disabled}
          @click=${() => this._openCopyDay(day)}
        >
          ${icon(mdiContentCopy)}<span class="btn-text">Copy</span><span class="visually-hidden"> ${name}</span><span class="btn-text">&nbsp;to…</span>
        </button>
      </div>
      ${renderDayBar(periods)}
      ${periods.length
        ? html`<ol class="periods" @change=${() => this._touch(day)}>
            ${periods.map((p, i) => {
              const err = errors[i] ?? null;
              const base = `p-${day}-${i}`;
              const errId = `${base}-err`;
              const label = `period ${i + 1}, ${name}`;
              return html`<li>
                <div class="field">
                  <label for=${`${base}-start`}>From<span class="visually-hidden"> (${label})</span></label>
                  <input
                    id=${`${base}-start`}
                    type="time"
                    required
                    .value=${p.start}
                    aria-invalid=${err?.field === "start" ? "true" : "false"}
                    aria-describedby=${err?.field === "start" ? errId : nothing}
                    @input=${(e: Event) => this._edit(day, i, "start", (e.target as HTMLInputElement).value)}
                  />
                </div>
                <div class="field">
                  <label for=${`${base}-end`}>To<span class="visually-hidden"> (${label})</span></label>
                  <input
                    id=${`${base}-end`}
                    type="time"
                    required
                    .value=${p.end === "24:00" ? "00:00" : p.end}
                    aria-invalid=${err?.field === "end" ? "true" : "false"}
                    aria-describedby=${err?.field === "end" ? `${errId} end-hint` : "end-hint"}
                    @input=${(e: Event) => this._edit(day, i, "end", (e.target as HTMLInputElement).value)}
                  />
                </div>
                <button
                  id=${`${base}-remove`}
                  class="icon-btn remove"
                  type="button"
                  aria-label=${`Remove ${label}`}
                  ?disabled=${disabled}
                  @click=${() => this._remove(day, i)}
                >
                  ${icon(mdiDelete)}
                </button>
                ${err ? html`<p id=${errId} class="error-text">${err.message}</p>` : nothing}
              </li>`;
            })}
          </ol>`
        : nothing}
    </li>`;
  }

  protected override render(): TemplateResult {
    const rooms = this.config.rooms;
    const back = html`<button
      class="icon-btn"
      type="button"
      aria-label="Back to overview"
      @click=${() => fireEvent(this, "hub-navigate", { path: this.basePath || "/" })}
    >
      ${icon(mdiArrowLeft)}
    </button>`;
    if (!rooms.length) {
      return html`<div class="card">
        <div class="head">${back}<h2>Schedule</h2></div>
        <p>Add a room first; each room has its own week schedule.</p>
      </div>`;
    }
    const room = this._room;
    const disabled = !this.isAdmin || this._saving;
    const lang = this._lang();
    const others = rooms.filter((r) => r.id !== this._selected);

    return html`<form class="card" aria-labelledby="sched-title" novalidate @submit=${this._submit}>
        <div class="head">
          ${back}
          <h2 id="sched-title">Schedule</h2>
          <label class="visually-hidden" for="room">Room</label>
          <select id="room" class="room-select" .value=${this._selected ?? ""} @change=${this._selectRoom}>
            ${rooms.map(
              (r) => html`<option value=${r.id ?? ""} ?selected=${r.id === this._selected}>${r.name}</option>`,
            )}
          </select>
        </div>
        ${this.isAdmin
          ? nothing
          : html`<p class="banner" role="note">Only administrators can change schedules.</p>`}
        <p class="muted intro">
          Comfort periods per day; outside them the room is at its eco temperature. Up to
          ${MAX_PERIODS} periods per day.
        </p>
        ${room && room.mode !== "auto"
          ? html`<div class="banner" role="note">
              <p>${room.name} is not in Auto mode, so it does not follow this schedule yet.</p>
              ${this.isAdmin
                ? html`<button class="btn" type="button" @click=${this._useAuto}>Use schedule</button>`
                : nothing}
            </div>`
          : nothing}
        <div class="legend" aria-hidden="true">
          <span>Comfort</span><span class="eco">Eco</span>
        </div>
        <p id="end-hint" class="hint">An end time of 00:00 means midnight at the end of the day.</p>
        ${renderHourScale()}
        <fieldset class="plain" ?disabled=${disabled}>
          <legend class="visually-hidden">Week schedule for ${room?.name ?? ""}</legend>
          <ul class="days">
            ${DAYS.map((d) => this._renderDay(d, disabled))}
          </ul>
        </fieldset>
        <div class="actions">
          <p role="status" class="muted">${this._message}</p>
          ${others.length && this.isAdmin
            ? html`<button class="btn" type="button" ?disabled=${disabled} @click=${this._openCopyRooms}>
                ${icon(mdiContentCopy)} Copy to rooms…
              </button>`
            : nothing}
          ${this._dirty
            ? html`<button class="btn" type="button" ?disabled=${this._saving} @click=${() => this._load(this._selected)}>
                Discard changes
              </button>`
            : nothing}
          <button class="btn primary" type="submit" ?disabled=${disabled}>
            ${this._saving ? "Saving…" : "Save schedule"}
          </button>
        </div>
      </form>

      <dialog id="copy-day" aria-labelledby="cd-title">
        <form method="dialog" @submit=${this._copyDay}>
          <h1 id="cd-title">Copy ${this._copyFrom ? dayName(lang, this._copyFrom) : ""} to…</h1>
          <fieldset>
            <legend>Days</legend>
            ${DAYS.filter((d) => d !== this._copyFrom).map(
              (d) => html`<label class="check"><input type="checkbox" name="day" value=${d} />${dayName(lang, d)}</label>`,
            )}
          </fieldset>
          <div class="actions">
            <button class="btn" value="cancel" formnovalidate>Cancel</button>
            <button class="btn primary" value="copy">Copy</button>
          </div>
        </form>
      </dialog>

      <dialog id="copy-rooms" aria-labelledby="cr-title" aria-describedby="cr-desc">
        <form method="dialog" @submit=${this._copyRooms}>
          <h1 id="cr-title">Copy this schedule to…</h1>
          <p id="cr-desc" class="hint">
            The chosen rooms' schedules are replaced and saved now. Their modes do not change.
          </p>
          <fieldset>
            <legend>Rooms</legend>
            ${others.map(
              (r) => html`<label class="check"><input type="checkbox" name="room" value=${r.id ?? ""} />${r.name}</label>`,
            )}
          </fieldset>
          <div class="actions">
            <button class="btn" value="cancel" formnovalidate>Cancel</button>
            <button class="btn primary" value="copy">Copy and save</button>
          </div>
        </form>
      </dialog>`;
  }

  static override styles = [
    sharedStyles,
    css`
      :host {
        display: block;
        container-type: inline-size;
      }
      form.card {
        display: flex;
        flex-direction: column;
        gap: 12px;
        max-inline-size: 960px;
        padding-block-end: 0;
      }
      .head {
        display: flex;
        align-items: center;
        gap: 8px;
        margin-inline-start: -8px;
        flex-wrap: wrap;
      }
      .head h2 {
        font-size: 1.25rem;
      }
      .room-select {
        inline-size: auto;
        max-inline-size: 16rem;
        margin-inline-start: auto;
      }
      .intro,
      #end-hint,
      .banner p {
        margin: 0;
      }
      .banner {
        align-items: center;
        flex-wrap: wrap;
      }
      .banner p {
        flex: 1;
      }
      .small {
        font-size: 0.875rem;
      }
      fieldset.plain {
        border: none;
        padding: 0;
      }
      .days {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
      }
      .day {
        display: flex;
        flex-direction: column;
        gap: 6px;
        padding-block: 10px;
        border-block-end: 1px solid var(--_divider);
      }
      .day-head {
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }
      .day-title {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        column-gap: 12px;
        flex: 1;
        min-inline-size: 6rem;
      }
      .day-head h3 {
        font-size: 1rem;
        min-inline-size: 6.5rem;
      }
      .periods input {
        padding-inline: 0.4em;
      }
      .periods .remove {
        inline-size: 40px;
      }
      /* Narrow: icon-only day buttons; the visually hidden text keeps their names. */
      @container (max-width: 420px) {
        .btn-text {
          position: absolute;
          clip-path: inset(50%);
          overflow: hidden;
          inline-size: 1px;
          block-size: 1px;
          white-space: nowrap;
        }
        .small-btn {
          inline-size: 44px;
          min-block-size: 44px;
          padding: 0;
        }
        .periods li {
          gap: 4px 6px;
        }
      }
      .small-btn {
        min-block-size: 36px;
        padding-inline: 0.75em;
        font-size: 0.875rem;
      }
      .periods {
        list-style: none;
        margin: 4px 0 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .periods li {
        display: grid;
        grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
        align-items: end;
        gap: 4px 8px;
      }
      .periods .error-text {
        grid-column: 1 / -1;
      }
      @container (min-width: 600px) {
        .periods li {
          grid-template-columns: 10rem 10rem auto;
        }
      }
      .actions {
        display: flex;
        justify-content: flex-end;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
        padding-block: 12px;
        background: var(--_card);
        border-block-start: 1px solid var(--_divider);
      }
      .actions p {
        margin: 0;
        margin-inline-end: auto;
      }
      /* Keep Save in reach on wide layouts; on phones a sticky bar would eat the screen. */
      @container (min-width: 600px) {
        .actions {
          position: sticky;
          inset-block-end: 0;
        }
      }
      dialog fieldset {
        display: flex;
        flex-direction: column;
        margin-block-start: 12px;
      }
    `,
  ];
}

if (!customElements.get("adlar-schedule-editor")) {
  customElements.define("adlar-schedule-editor", AdlarScheduleEditor);
}
