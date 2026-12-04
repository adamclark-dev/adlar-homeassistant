// Pickers and switches that use Home Assistant's own elements when they are registered and fall
// back to fully usable native controls otherwise. HA lazy-loads ha-selector & co., so in a
// custom panel they may be missing until another HA view has loaded them.

import { LitElement, css, html, nothing, type TemplateResult } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import { live } from "lit/directives/live.js";
import { sharedStyles } from "./styles";
import type { HomeAssistant, HassEntity } from "./types";
import { areaName, entityArea, entityName, fireEvent, haDefined, nextId } from "./util";

const HA_ELEMENTS = ["ha-selector", "ha-switch"] as const;

let loadStarted = false;

/**
 * Best effort: ask HA to load the config panel's automation editor chunk, which registers
 * ha-selector and the entity/area pickers. Relies on HA frontend internals, so every step is
 * guarded; on any failure the native fallbacks simply stay in use.
 */
export const loadHaElements = async (): Promise<void> => {
  if (loadStarted || haDefined("ha-selector")) return;
  loadStarted = true;
  try {
    type Route = { load?: () => Promise<unknown> };
    type Router = { routerOptions?: { routes?: Record<string, Route> } };
    await Promise.race([
      customElements.whenDefined("partial-panel-resolver"),
      new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), 5000)),
    ]);
    const resolver = document.createElement("partial-panel-resolver") as HTMLElement &
      Router & { hass?: unknown; _updateRoutes?: () => void };
    resolver.hass = { panels: [{ url_path: "tmp", component_name: "config" }] };
    resolver._updateRoutes?.();
    await resolver.routerOptions?.routes?.tmp?.load?.();
    await customElements.whenDefined("ha-panel-config");
    const config = document.createElement("ha-panel-config") as HTMLElement & Router;
    await config.routerOptions?.routes?.automation?.load?.();
  } catch {
    // Native fallbacks remain in use.
  }
};

/** Re-render `host` once any HA element it may use becomes defined. */
export const watchHaElements = (host: { requestUpdate(): void }): void => {
  for (const tag of HA_ELEMENTS) {
    if (!haDefined(tag)) void customElements.whenDefined(tag).then(() => host.requestUpdate());
  }
};

export interface SwitchOptions {
  id: string;
  checked: boolean;
  disabled?: boolean;
  /** id of the element that labels the switch (visible text). */
  labelledby: string;
  onChange: (checked: boolean) => void;
}

/** ha-switch when available, else a native checkbox with role="switch". */
export const renderSwitch = (o: SwitchOptions): TemplateResult =>
  haDefined("ha-switch")
    ? html`<ha-switch
        id=${o.id}
        .checked=${live(o.checked)}
        ?disabled=${o.disabled ?? false}
        aria-labelledby=${o.labelledby}
        @change=${(e: Event) => o.onChange((e.target as HTMLInputElement).checked)}
      ></ha-switch>`
    : html`<input
        id=${o.id}
        class="switch"
        type="checkbox"
        role="switch"
        .checked=${live(o.checked)}
        ?disabled=${o.disabled ?? false}
        aria-labelledby=${o.labelledby}
        @change=${(e: Event) => o.onChange((e.target as HTMLInputElement).checked)}
      />`;

/** Entity filter used both for the ha-selector config and the native option list. */
export interface EntityFilter {
  domain: string;
  device_class?: string[];
  /** Native fallback only: required unit_of_measurement. */
  unit?: string;
}

type Value = string | string[] | null;

/**
 * <adlar-picker kind="entity|area"> fires `value-changed` with detail.value
 * (string | null for single, string[] for multiple).
 */
export class AdlarPicker extends LitElement {
  declare hass: HomeAssistant;
  declare kind: "entity" | "area";
  declare label: string;
  declare helper: string;
  declare value: Value;
  declare multiple: boolean;
  declare disabled: boolean;
  declare filters: EntityFilter[];
  declare exclude: string[];
  /** Native fallback: list entities in this area first. */
  declare areaId: string | null;
  declare private _query: string;

  static override properties = {
    hass: { attribute: false },
    kind: {},
    label: {},
    helper: {},
    value: { attribute: false },
    multiple: { type: Boolean },
    disabled: { type: Boolean },
    filters: { attribute: false },
    exclude: { attribute: false },
    areaId: { attribute: false },
    _query: { state: true },
  };

  private readonly _id = nextId("picker");

  constructor() {
    super();
    this.kind = "entity";
    this.label = "";
    this.helper = "";
    this.value = null;
    this.multiple = false;
    this.disabled = false;
    this.filters = [];
    this.exclude = [];
    this.areaId = null;
    this._query = "";
  }

  override connectedCallback(): void {
    super.connectedCallback();
    if (!haDefined("ha-selector")) {
      void customElements.whenDefined("ha-selector").then(() => this.requestUpdate());
    }
  }

  private _emit(value: Value): void {
    this.value = value;
    fireEvent(this, "value-changed", { value }, { composed: false });
  }

  protected override render(): TemplateResult {
    return haDefined("ha-selector") ? this._renderHa() : this._renderNative();
  }

  private _selector(): Record<string, unknown> {
    if (this.kind === "area") return { area: {} };
    const filter = this.filters.flatMap((f) =>
      f.device_class?.length
        ? f.device_class.map((dc) => ({ domain: f.domain, device_class: dc }))
        : [{ domain: f.domain }],
    );
    return {
      entity: {
        multiple: this.multiple,
        filter,
        ...(this.exclude.length ? { exclude_entities: this.exclude } : {}),
      },
    };
  }

  private _renderHa(): TemplateResult {
    const value = this.multiple ? (Array.isArray(this.value) ? this.value : []) : this.value;
    return html`<ha-selector
      .hass=${this.hass}
      .selector=${this._selector()}
      .value=${value ?? undefined}
      .label=${this.label}
      .helper=${this.helper || undefined}
      .disabled=${this.disabled}
      .required=${false}
      @value-changed=${(e: CustomEvent<{ value: unknown }>) => {
        e.stopPropagation();
        const v = e.detail.value;
        if (this.multiple) this._emit(Array.isArray(v) ? (v as string[]) : []);
        else this._emit(typeof v === "string" && v ? v : null);
      }}
    ></ha-selector>`;
  }

  private _matches(entity: HassEntity): boolean {
    const [domain] = entity.entity_id.split(".");
    if (this.exclude.includes(entity.entity_id)) return false;
    if (this.hass.entities?.[entity.entity_id]?.hidden) return false;
    return this.filters.some(
      (f) =>
        f.domain === domain &&
        (!f.device_class?.length ||
          f.device_class.includes(entity.attributes.device_class ?? "")) &&
        (!f.unit || entity.attributes.unit_of_measurement === f.unit),
    );
  }

  private _options(): { value: string; label: string; inArea: boolean }[] {
    if (this.kind === "area") {
      return Object.values(this.hass.areas ?? {})
        .map((a) => ({ value: a.area_id, label: a.name, inArea: false }))
        .sort((a, b) => a.label.localeCompare(b.label));
    }
    const selected = new Set(Array.isArray(this.value) ? this.value : this.value ? [this.value] : []);
    const opts = Object.values(this.hass.states)
      .filter((e) => this._matches(e) || selected.has(e.entity_id))
      .map((e) => ({
        value: e.entity_id,
        label: entityName(this.hass, e.entity_id),
        inArea: !!this.areaId && entityArea(this.hass, e.entity_id) === this.areaId,
      }));
    // Selected entities that no longer exist stay visible so they can be removed.
    for (const id of selected) {
      if (!this.hass.states[id]) opts.push({ value: id, label: id, inArea: false });
    }
    return opts.sort(
      (a, b) => Number(b.inArea) - Number(a.inArea) || a.label.localeCompare(b.label),
    );
  }

  private _renderNative(): TemplateResult {
    const helperId = `${this._id}-help`;
    const opts = this._options();
    const helper = this.helper
      ? html`<span id=${helperId} class="hint">${this.helper}</span>`
      : nothing;

    if (!this.multiple) {
      const current = typeof this.value === "string" ? this.value : "";
      return html`<div class="field">
        <label for=${this._id}>${this.label}</label>
        <select
          id=${this._id}
          ?disabled=${this.disabled}
          aria-describedby=${ifDefined(this.helper ? helperId : undefined)}
          @change=${(e: Event) => {
            const v = (e.target as HTMLSelectElement).value;
            this._emit(v || null);
          }}
        >
          <option value="" ?selected=${current === ""}>— None —</option>
          ${opts.map(
            (o) =>
              html`<option value=${o.value} ?selected=${o.value === current}>
                ${o.label}${o.inArea ? ` (${areaName(this.hass, this.areaId)})` : ""}
              </option>`,
          )}
        </select>
        ${helper}
      </div>`;
    }

    const selected = new Set(Array.isArray(this.value) ? this.value : []);
    const q = this._query.trim().toLowerCase();
    const shown = opts.filter(
      (o) =>
        selected.has(o.value) ||
        !q ||
        o.label.toLowerCase().includes(q) ||
        o.value.toLowerCase().includes(q),
    );
    // Selected first, then area matches, then the rest.
    shown.sort((a, b) => Number(selected.has(b.value)) - Number(selected.has(a.value)));

    return html`<fieldset
      class="multi"
      ?disabled=${this.disabled}
      aria-describedby=${ifDefined(this.helper ? helperId : undefined)}
    >
      <legend>${this.label}</legend>
      ${helper}
      ${opts.length > 8
        ? html`<label class="visually-hidden" for=${`${this._id}-q`}>Filter ${this.label}</label>
            <input
              id=${`${this._id}-q`}
              type="search"
              placeholder="Filter…"
              autocomplete="off"
              spellcheck="false"
              .value=${this._query}
              @input=${(e: Event) => (this._query = (e.target as HTMLInputElement).value)}
            />`
        : nothing}
      ${shown.length === 0
        ? html`<p class="hint">No matching entities.</p>`
        : html`<ul class="options">
            ${shown.map((o, i) => {
              const id = `${this._id}-${i}`;
              return html`<li>
                <input
                  id=${id}
                  type="checkbox"
                  .checked=${selected.has(o.value)}
                  @change=${(e: Event) => {
                    const next = new Set(selected);
                    if ((e.target as HTMLInputElement).checked) next.add(o.value);
                    else next.delete(o.value);
                    this._emit(opts.map((x) => x.value).filter((v) => next.has(v)));
                  }}
                />
                <label for=${id}>
                  ${o.label}
                  <span class="hint">${o.value}${o.inArea ? " · in this area" : ""}</span>
                </label>
              </li>`;
            })}
          </ul>`}
    </fieldset>`;
  }

  static override styles = [
    sharedStyles,
    css`
      :host {
        display: block;
      }
      fieldset.multi {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .options {
        list-style: none;
        margin: 0;
        padding: 0;
        max-block-size: 16rem;
        overflow-y: auto;
        overscroll-behavior: contain;
      }
      .options li {
        display: flex;
        align-items: center;
        gap: 0.6rem;
        min-block-size: 44px;
        padding-inline: 4px;
        border-radius: 6px;
      }
      .options li:hover {
        background: color-mix(in srgb, var(--_accent) 6%, transparent);
      }
      .options label {
        display: flex;
        flex-direction: column;
        flex: 1;
        min-inline-size: 0;
        padding-block: 6px;
        cursor: pointer;
        overflow-wrap: anywhere;
      }
    `,
  ];
}

if (!customElements.get("adlar-picker")) customElements.define("adlar-picker", AdlarPicker);

declare global {
  interface HTMLElementTagNameMap {
    "adlar-picker": AdlarPicker;
  }
}
