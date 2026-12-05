// "Heating" sidebar panel for the adlar_heatpump heating hub.
// Registered by the integration via panel_custom as <adlar-heating-panel>.

import { LitElement, css, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { mdiClose, mdiMenu } from "@mdi/js";
import { errorMessage, fetchConfig, fetchEntries, subscribeStatus } from "./api";
import { loadHaElements, watchHaElements } from "./controls";
import { sharedStyles } from "./styles";
import type {
  HomeAssistant,
  HubConfig,
  HubEntry,
  HubStatus,
  PanelRoute,
  Room,
  UnsubscribeFunc,
} from "./types";
import { fireEvent, haDefined, icon, navigate } from "./util";
import "./overview";
import "./room-editor";
import "./settings";
import "./schedule-editor";
import "./insights";
import "./report";

const ENTRY_KEY = "adlar-heating-panel:entry";

type View =
  | { name: "overview" }
  | { name: "settings" }
  | { name: "room"; roomId: string | null }
  | { name: "schedule"; roomId: string | null }
  | { name: "insights" }
  | { name: "report" }
  | { name: "room-insights"; roomId: string };

const RETRY_MIN_MS = 1000;
const RETRY_MAX_MS = 30000;

const readStoredEntry = (): string | null => {
  try {
    return localStorage.getItem(ENTRY_KEY);
  } catch {
    return null;
  }
};

const storeEntry = (entryId: string): void => {
  try {
    localStorage.setItem(ENTRY_KEY, entryId);
  } catch {
    // Storage blocked: the choice simply is not remembered.
  }
};

export class AdlarHeatingPanel extends LitElement {
  declare hass: HomeAssistant;
  declare narrow: boolean;
  declare route: PanelRoute | undefined;
  declare panel: unknown;
  declare private _entries: HubEntry[] | null;
  declare private _entryId: string | null;
  declare private _config: HubConfig | null;
  declare private _status: HubStatus | null;
  declare private _error: string;
  declare private _loadError: string;
  /** Set while the live status subscription is being re-established. */
  declare private _reconnecting: boolean;
  /** Used only when HA does not pass a route (should not happen in a panel). */
  declare private _localPath: string;

  static override properties = {
    hass: { attribute: false },
    narrow: { type: Boolean },
    route: { attribute: false },
    panel: { attribute: false },
    _entries: { state: true },
    _entryId: { state: true },
    _config: { state: true },
    _status: { state: true },
    _error: { state: true },
    _loadError: { state: true },
    _reconnecting: { state: true },
    _localPath: { state: true },
  };

  private _unsub: Promise<UnsubscribeFunc> | null = null;
  private _subscribedEntry: string | null = null;
  private _entriesRequested = false;
  private _retryTimer: ReturnType<typeof setTimeout> | undefined;
  private _retryDelay = 0;
  /** Re-fetch the config on the next status push (after a resubscribe). */
  private _refreshOnStatus = false;
  private _configVersion: number | undefined;
  private _configSeq = 0;
  private readonly _onReady = (): void => {
    // HA websocket reconnected: the hub may have reloaded meanwhile, so start afresh.
    this._retryDelay = 0;
    this._resubscribe();
  };
  private _readyConn: HomeAssistant["connection"] | null = null;

  constructor() {
    super();
    this.narrow = false;
    this._entries = null;
    this._entryId = null;
    this._config = null;
    this._status = null;
    this._error = "";
    this._loadError = "";
    this._localPath = "";
    this._reconnecting = false;
    watchHaElements(this);
  }

  override connectedCallback(): void {
    super.connectedCallback();
    void loadHaElements();
    if (this.hass && this._entryId) this._subscribe();
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    clearTimeout(this._retryTimer);
    this._retryTimer = undefined;
    this._unsubscribe();
    this._readyConn?.removeEventListener?.("ready", this._onReady);
    this._readyConn = null;
  }

  protected override willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("hass") && this.hass) {
      if (!this._entriesRequested) {
        this._entriesRequested = true;
        void this._loadEntries();
      }
      const conn = this.hass.connection;
      if (this.isConnected && conn !== this._readyConn) {
        this._readyConn?.removeEventListener?.("ready", this._onReady);
        conn.addEventListener?.("ready", this._onReady);
        this._readyConn = conn;
      }
    }
  }

  // ---- data ----

  private async _loadEntries(): Promise<void> {
    try {
      const entries = await fetchEntries(this.hass);
      this._entries = entries;
      const stored = readStoredEntry();
      const pick = entries.find((e) => e.entry_id === stored) ?? entries[0];
      if (pick) await this._selectEntry(pick.entry_id);
    } catch (err) {
      this._loadError = errorMessage(err);
      this._entries = [];
    }
  }

  private async _selectEntry(entryId: string): Promise<void> {
    this._entryId = entryId;
    this._config = null;
    this._status = null;
    this._loadError = "";
    this._configVersion = undefined;
    this._retryDelay = 0;
    storeEntry(entryId);
    this._resubscribe();
    await this._loadConfig(true);
  }

  /** Fetch the config; the latest request wins. `initial` shows failures as a load error. */
  private async _loadConfig(initial = false): Promise<void> {
    const entryId = this._entryId;
    if (!entryId) return;
    const seq = ++this._configSeq;
    try {
      const config = await fetchConfig(this.hass, entryId);
      if (seq === this._configSeq && this._entryId === entryId) {
        this._config = config;
        this._loadError = "";
      }
    } catch (err) {
      if (seq !== this._configSeq || this._entryId !== entryId) return;
      if (initial || !this._config) this._loadError = errorMessage(err);
      // Later refreshes keep the last known config; the next status push retries.
      else this._refreshOnStatus = true;
    }
  }

  private _onStatus(status: HubStatus): void {
    if (this._reconnecting) this._reconnecting = false;
    this._retryDelay = 0;
    const version = status.config_version;
    const changed =
      version !== undefined && this._configVersion !== undefined && version !== this._configVersion;
    this._configVersion = version;
    if (this._refreshOnStatus || changed) {
      this._refreshOnStatus = false;
      void this._loadConfig();
    }
    this._status = status;
  }

  private _subscribe(): void {
    const entryId = this._entryId;
    if (!entryId || !this.hass || !this.isConnected) return;
    if (this._unsub && this._subscribedEntry === entryId) return;
    this._unsubscribe();
    clearTimeout(this._retryTimer);
    this._retryTimer = undefined;
    this._subscribedEntry = entryId;
    const unsub = subscribeStatus(this.hass, entryId, (msg) => {
      if (this._unsub !== unsub) return;
      if (msg.closed || !msg.status) this._lost(unsub);
      else this._onStatus(msg.status);
    });
    this._unsub = unsub;
    unsub.catch(() => {
      if (this._unsub === unsub) this._lost(unsub);
    });
  }

  /** Drop the current subscription and subscribe again now (config re-fetched on first push). */
  private _resubscribe(): void {
    this._unsubscribe();
    this._refreshOnStatus = this._config !== null;
    this._subscribe();
  }

  /** The subscription ended or failed: retry with exponential backoff and jitter. */
  private _lost(unsub: Promise<UnsubscribeFunc>): void {
    if (this._unsub !== unsub) return;
    this._unsub = null;
    this._subscribedEntry = null;
    unsub.then((fn) => fn()).catch(() => undefined);
    this._reconnecting = true;
    this._refreshOnStatus = true;
    this._retryDelay = this._retryDelay
      ? Math.min(this._retryDelay * 2, RETRY_MAX_MS)
      : RETRY_MIN_MS;
    const delay = this._retryDelay * (0.8 + Math.random() * 0.4);
    clearTimeout(this._retryTimer);
    this._retryTimer = setTimeout(() => {
      this._retryTimer = undefined;
      this._subscribe();
    }, delay);
  }

  private _unsubscribe(): void {
    const unsub = this._unsub;
    this._unsub = null;
    this._subscribedEntry = null;
    if (unsub) {
      unsub.then((fn) => fn()).catch(() => undefined);
    }
  }

  private _onRoomSaved(room: Room): void {
    if (!this._config || !room.id) return;
    const rooms = this._config.rooms.some((r) => r.id === room.id)
      ? this._config.rooms.map((r) => (r.id === room.id ? room : r))
      : [...this._config.rooms, room];
    this._config = { ...this._config, rooms };
  }

  private _onRoomDeleted(roomId: string): void {
    if (!this._config) return;
    this._config = { ...this._config, rooms: this._config.rooms.filter((r) => r.id !== roomId) };
  }

  // ---- routing ----

  private get _basePath(): string {
    return this.route?.prefix ?? "";
  }

  private get _path(): string {
    return this.route ? this.route.path : this._localPath;
  }

  private _view(): View {
    const parts = this._path.split("/").filter(Boolean);
    if (parts[0] === "settings") return { name: "settings" };
    if (parts[0] === "schedule") {
      return { name: "schedule", roomId: parts[1] ? decodeURIComponent(parts[1]) : null };
    }
    if (parts[0] === "insights") return { name: "insights" };
    if (parts[0] === "report") return { name: "report" };
    if (parts[0] === "room" && parts[1] && parts[2] === "insights") {
      return { name: "room-insights", roomId: decodeURIComponent(parts[1]) };
    }
    if (parts[0] === "room") {
      const id = parts[1] ? decodeURIComponent(parts[1]) : "new";
      return { name: "room", roomId: id === "new" ? null : id };
    }
    return { name: "overview" };
  }

  private _go(path: string, keepFocus = false): void {
    if (this.route) {
      navigate(path);
    } else {
      this._localPath = path.slice(this._basePath.length);
    }
    if (keepFocus) return;
    // Move focus to the new view's main region for keyboard and screen reader users.
    void this.updateComplete.then(() =>
      this.renderRoot.querySelector<HTMLElement>("main")?.focus({ preventScroll: false }),
    );
  }

  private _linkClick(e: MouseEvent, href: string): void {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    this._go(href);
  }

  // ---- render ----

  private _renderMenuButton(): TemplateResult | typeof nothing {
    if (!this.narrow) return nothing;
    if (haDefined("ha-menu-button")) {
      return html`<ha-menu-button .hass=${this.hass} .narrow=${this.narrow}></ha-menu-button>`;
    }
    return html`<button
      class="icon-btn"
      type="button"
      aria-label="Open sidebar"
      @click=${() => fireEvent(this, "hass-toggle-menu")}
    >
      ${icon(mdiMenu)}
    </button>`;
  }

  private _renderHeader(view: View): TemplateResult {
    const base = this._basePath;
    const tabs = [
      { href: base || "/", label: "Overview", current: view.name === "overview" || view.name === "room" },
      { href: `${base}/schedule`, label: "Schedule", current: view.name === "schedule" },
      {
        href: `${base}/insights`,
        label: "Insights",
        current: view.name === "insights" || view.name === "room-insights",
      },
      { href: `${base}/report`, label: "Report", current: view.name === "report" },
      { href: `${base}/settings`, label: "Settings", current: view.name === "settings" },
    ];
    const entries = this._entries ?? [];
    return html`<header class="toolbar">
      ${this._renderMenuButton()}
      <h1 class="title">Heating</h1>
      ${entries.length > 1
        ? html`<label class="visually-hidden" for="entry">Heat pump</label>
            <select
              id="entry"
              class="entry"
              @change=${(e: Event) => this._selectEntry((e.target as HTMLSelectElement).value)}
            >
              ${entries.map(
                (en) =>
                  html`<option value=${en.entry_id} ?selected=${en.entry_id === this._entryId}>
                    ${en.title}
                  </option>`,
              )}
            </select>`
        : nothing}
      <nav aria-label="Heating panel">
        ${tabs.map(
          (t) => html`<a
            href=${t.href}
            aria-current=${t.current ? "page" : "false"}
            @click=${(e: MouseEvent) => this._linkClick(e, t.href)}
            >${t.label}</a
          >`,
        )}
      </nav>
    </header>`;
  }

  private _renderBody(view: View): TemplateResult {
    if (this._entries === null || (this._entryId && !this._config && !this._loadError)) {
      return html`<p class="center muted" role="status">Loading…</p>`;
    }
    if (this._loadError) {
      return html`<div class="banner error" role="alert">
        <div>
          <p><strong>The heating hub could not be loaded.</strong></p>
          <p>${this._loadError}</p>
        </div>
      </div>`;
    }
    if (!this._entryId || !this._config) {
      return html`<div class="card">
        <h2>No heating hub</h2>
        <p class="muted">
          The heating hub is available for Adlar Aurora heat pumps with space heating. Add an Aurora
          with the Adlar Heat Pump integration to get started.
        </p>
      </div>`;
    }
    const isAdmin = this.hass.user?.is_admin ?? false;
    switch (view.name) {
      case "settings":
        return html`<adlar-hub-settings
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .isAdmin=${isAdmin}
          .basePath=${this._basePath}
        ></adlar-hub-settings>`;
      case "schedule":
        return html`<adlar-schedule-editor
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .roomId=${view.roomId}
          .isAdmin=${isAdmin}
          .basePath=${this._basePath}
        ></adlar-schedule-editor>`;
      case "insights":
        return html`<adlar-hub-insights
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .isAdmin=${isAdmin}
          .basePath=${this._basePath}
        ></adlar-hub-insights>`;
      case "report":
        return html`<adlar-hub-report
          .hass=${this.hass}
          .entryId=${this._entryId}
          .basePath=${this._basePath}
        ></adlar-hub-report>`;
      case "room-insights":
        return html`<adlar-room-insights
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .roomId=${view.roomId}
          .isAdmin=${isAdmin}
          .basePath=${this._basePath}
        ></adlar-room-insights>`;
      case "room":
        return html`<adlar-room-editor
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .roomId=${view.roomId}
          .isAdmin=${isAdmin}
          .basePath=${this._basePath}
        ></adlar-room-editor>`;
      default:
        return html`<adlar-hub-overview
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .isAdmin=${isAdmin}
          .basePath=${this._basePath}
        ></adlar-hub-overview>`;
    }
  }

  protected override render(): TemplateResult {
    const view = this._view();
    return html`
      ${this._renderHeader(view)}
      <main
        tabindex="-1"
        @hub-error=${(e: CustomEvent<{ message: string }>) => (this._error = e.detail.message)}
        @hub-navigate=${(e: CustomEvent<{ path: string; keepFocus?: boolean }>) =>
          this._go(e.detail.path, e.detail.keepFocus)}
        @config-changed=${(e: CustomEvent<{ config: HubConfig }>) => (this._config = e.detail.config)}
        @room-saved=${(e: CustomEvent<{ room: Room }>) => this._onRoomSaved(e.detail.room)}
        @room-deleted=${(e: CustomEvent<{ roomId: string }>) => this._onRoomDeleted(e.detail.roomId)}
      >
        <div class="alert-slot" role="alert">${this._error
          ? html`<div class="banner error">
              <p>${this._error}</p>
              <button
                class="icon-btn dismiss"
                type="button"
                aria-label="Dismiss error"
                @click=${() => (this._error = "")}
              >
                ${icon(mdiClose)}
              </button>
            </div>`
          : nothing}</div>
        <p class="reconnect muted" role="status">${this._reconnecting
          ? "Live status lost; reconnecting to the heating hub…"
          : ""}</p>
        ${this._renderBody(view)}
      </main>
    `;
  }

  static override styles = [
    sharedStyles,
    css`
      :host {
        display: block;
        min-block-size: 100dvh;
        background: var(--_bg);
      }
      .toolbar {
        position: sticky;
        inset-block-start: 0;
        z-index: 2;
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 4px 12px;
        min-block-size: var(--header-height, 56px);
        padding-inline: max(8px, env(safe-area-inset-left)) 16px;
        background: var(--app-header-background-color, var(--primary-color, #03a9f4));
        color: var(--app-header-text-color, var(--text-primary-color, #fff));
        border-block-end: var(--app-header-border-bottom, none);
      }
      .toolbar :focus-visible {
        outline-color: currentColor;
      }
      .title {
        font-size: 1.25rem;
        font-weight: 400;
        margin-inline-start: 8px;
      }
      .entry {
        inline-size: auto;
        max-inline-size: 14rem;
        min-block-size: 36px;
        padding-block: 0.2em;
        color: inherit;
        background: color-mix(in srgb, currentColor 12%, transparent);
        border-color: color-mix(in srgb, currentColor 40%, transparent);
      }
      .entry option {
        color: var(--_fg);
        background: var(--_card);
      }
      nav {
        display: flex;
        gap: 4px;
        margin-inline-start: auto;
      }
      nav a {
        display: inline-flex;
        align-items: center;
        min-block-size: 44px;
        padding-inline: 12px;
        color: inherit;
        text-decoration: none;
        border-block-end: 2px solid transparent;
        opacity: 0.85;
      }
      nav a[aria-current="page"] {
        border-block-end-color: currentColor;
        opacity: 1;
        font-weight: 500;
      }
      nav a:hover {
        opacity: 1;
      }
      main {
        display: flex;
        flex-direction: column;
        gap: 16px;
        padding: 16px;
        padding-inline: max(16px, env(safe-area-inset-left)) max(16px, env(safe-area-inset-right));
        max-inline-size: 1400px;
        margin-inline: auto;
      }
      main:focus {
        outline: none;
      }
      .alert-slot:empty,
      .reconnect:empty {
        display: none;
      }
      .reconnect {
        margin: 0;
      }
      .banner p {
        margin: 0;
        flex: 1;
      }
      .banner.error > div {
        display: flex;
        flex-direction: column;
        gap: 4px;
      }
      .dismiss {
        margin: -10px -6px -10px 0;
      }
      .center {
        text-align: center;
        padding-block: 32px;
      }
      .card h2 {
        font-size: 1.25rem;
        margin-block-end: 8px;
      }
      .card p {
        margin: 0;
      }
    `,
  ];
}

if (!customElements.get("adlar-heating-panel")) {
  customElements.define("adlar-heating-panel", AdlarHeatingPanel);
}

declare global {
  interface HTMLElementTagNameMap {
    "adlar-heating-panel": AdlarHeatingPanel;
  }
}
