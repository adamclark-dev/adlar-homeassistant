// Shapes shared with the backend websocket API (adlar_heatpump/hub/*).
// Keep in sync with custom_components/adlar_heatpump hub websocket handlers.

export type FlowControl = "valve_led" | "deficit" | "off";
/** "auto" follows the room's week schedule (comfort inside a period, eco outside). */
export type RoomMode = "auto" | "comfort" | "eco" | "off";
export type ManualMode = "comfort" | "eco" | "off";
export type ScheduledMode = "comfort" | "eco";
export type EffectiveMode =
  | "comfort"
  | "eco"
  | "off"
  | "boost"
  | "window"
  | "away"
  | "holiday"
  | "override"
  /** Optimum start: heating early so the room reaches comfort at the next comfort period. */
  | "preheat";
export type OverrideDuration = "next_change" | "2h" | "4h" | "permanent";
/** 0.13.0: "limiter" keeps the valves open (they only close above target + offset). */
export type TrvStrategy = "regulate" | "limiter";
/** 0.13.0: hub hot water schedule of Fjord water heaters. */
export type DhwScheduleMode = "off" | "cheap";

export const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
export type Day = (typeof DAYS)[number];

/** A comfort period, local wall-clock "HH:MM"; end > start, "24:00" allowed as end. */
export interface Period {
  start: string;
  end: string;
}

/** Comfort periods per weekday (max 6 per day, no overlaps, sorted); outside = eco. */
export type WeekSchedule = Record<Day, Period[]>;

export interface HubSettings {
  flow_control: FlowControl;
  valve_target_pct: number;
  flow_step_c: number;
  control_interval_min: number;
  min_run_min: number;
  min_off_min: number;
  window_open_delay_s: number;
  window_close_delay_s: number;
  boost_minutes: number;
  boost_delta_c: number;
  /** Target for rooms with use_presence while nobody is home. */
  away_temp: number;
  /** Everyone must be gone this long before the house counts as away. */
  away_delay_min: number;
  /** person / device_tracker / binary_sensor (occupancy); empty = presence off. */
  presence_entities: string[];
  /** Frost protection target while on holiday. */
  holiday_temp: number;
  /** Duration used by the panel's +/- buttons and the climate entity's set_temperature. */
  override_default: OverrideDuration;
  /** Optimum start for auto rooms, using each room's learned heat-up rate. */
  preheat_enabled: boolean;
  /** Longest pre-heat before a comfort period. */
  max_preheat_min: number;
  /** Opt-in: shift heating towards cheap electricity hours. */
  price_aware: boolean;
  /** Added to comfort/pre-heat rooms during cheap hours (0-2 °C; stores heat in the house). */
  price_preheat_c: number;
  /** Taken off eco/away rooms during expensive hours (never below 12 °C or the holiday temp). */
  price_setback_c: number;
  /** Opt-in (0.12.0): comfort rooms may drop this much in expensive hours (never below eco). */
  price_comfort_dip_c: number;
  /** Octopus Intelligent dispatching entity (0.12.0): "" = find it, "none" = off, or an entity id. */
  dispatch_entity: string;
  /** Create a room for every Home Assistant area with radiator valves and keep it in sync. */
  auto_rooms: boolean;
  /** Keep space heating off after repeated short compressor runs while rooms are comfortable. */
  cycle_guard: boolean;
  /** Longest hold of the cycle guard (min). */
  cycle_guard_max_off_min: number;
  /** 0.12.1: true = switch heating off as soon as no room calls (on/off thermostat rule). */
  heat_off_when_satisfied: boolean;
  /** 0.12.1: every room this far above its target before heating switches off (°C). */
  heat_off_margin_c: number;
  /** 0.12.1: ...continuously for this long (min). */
  heat_off_delay_min: number;
  /** 0.12.1: no heating at or above this outdoor temperature when no room calls (°C). */
  heat_off_outdoor_c: number;
  /** 0.13.0: how the TRVs are driven (default "regulate"). */
  trv_strategy: TrvStrategy;
  /** 0.13.0: limiter: TRV setpoint = room target + this (0.5-4 °C). */
  trv_limiter_offset_c: number;
  /** 0.13.0: a dispatch counts only while this entity is on: "" = find it, "none" = not required, or an entity id. */
  dispatch_charging_entity: string;
  /** 0.13.0: Fjord hot water schedule ("off" = the hub leaves the Fjord alone). */
  dhw_schedule: DhwScheduleMode;
  /** 0.13.0: tank target in cheap periods (40-60 °C). */
  dhw_target_c: number;
  /** 0.13.0: also use the electric heater in cheap periods. */
  dhw_allow_heater: boolean;
  /** 0.13.0: outside cheap periods, top up with the heat pump below this (0 = off, else 25-45 °C). */
  dhw_topup_below_c: number;
  /** 0.13.0: weekly legionella heat-up in a cheap period. */
  dhw_legionella: boolean;
  dhw_legionella_day: Day;
  /** 0.13.0: legionella temperature (55-65 °C, heat pump + electric heater). */
  dhw_legionella_c: number;
  /** Weekly report delivery: "" (off), "persistent" or a notify.<name> action. */
  report_notify: string;
  report_day: ReportDay;
  /** Local time "HH:MM". */
  report_time: string;
}

// ---- weekly report (0.10.0) ----

export type ReportDay = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";

export interface ReportMetrics {
  days: number;
  electricity_kwh: number | null;
  heat_kwh: number | null;
  scop: number | null;
  cost: number | null;
  cost_per_kwh_heat: number | null;
  cheap_share_pct: number | null;
  outdoor: number | null;
  flow: number | null;
  return: number | null;
  starts_per_day: number | null;
  median_run_min: number | null;
  defrost_min: number | null;
  mean_integral: number | null;
  /** 0.11.0: "ledger" = scop / heat from the energy ledger, "daily_stats" = older estimate. */
  cop_source?: "ledger" | "daily_stats";
  space_heating_cop?: number | null;
  hot_water_cop?: number | null;
  standby_kwh?: number | null;
  defrost_heat_kwh?: number | null;
  /** COP of all heat pumps together (plus extra power sensors). */
  system_cop?: number | null;
}

export interface ReportDayRow {
  date: string;
  electricity_kwh?: number | null;
  heat_kwh?: number | null;
  cop?: number | null;
  cost?: number | null;
  outdoor?: number | null;
  flow?: number | null;
  starts?: number;
  heater_kwh?: number | null;
  hw_heat_kwh?: number | null;
}

export interface ReportRoom {
  id: string;
  name: string;
  hours: number | null;
  mean_temp: number | null;
  cold_pct: number | null;
  warm_pct: number | null;
  previous_cold_pct: number | null;
  previous_mean_temp: number | null;
}

export interface CurveChange {
  at: string;
  from: { atMinus15: number; atPlus15: number };
  to: { atMinus15: number; atPlus15: number };
  reason: string;
}

export interface WaterHeaterMetrics {
  electricity_kwh: number | null;
  heat_kwh: number | null;
  hot_water_cop: number | null;
  cycles: number;
  heater_kwh: number | null;
  heater_share_pct: number | null;
  cost: number | null;
  /** 0.11.0: Σheat ÷ Σelectricity of the water heater's energy ledger. */
  ledger_cop?: number | null;
}

// ---- energy-based COP (0.11.0) ----

export interface CopFigures {
  heat_kwh: number | null;
  electricity_kwh: number | null;
  defrost_heat_kwh: number | null;
  standby_kwh: number | null;
  estimated_heat_kwh: number | null;
  hours: number;
  cop: number | null;
  space_heating_cop: number | null;
  hot_water_cop: number | null;
  space_heating_heat_kwh: number | null;
  hot_water_heat_kwh: number | null;
  cooling_kwh: number | null;
}

export type CopWindow = "24h" | "7d" | "30d";

export interface CopDay extends CopFigures {
  /** Local date YYYY-MM-DD. */
  date: string;
}

export interface CopResult {
  /** Space heating / hot water figures apply (the heat pump heats a tank). */
  split: boolean;
  windows: Record<CopWindow, CopFigures>;
  system: {
    devices: string[];
    extra_power: boolean;
    not_included: string[];
    windows: Record<CopWindow, CopFigures>;
  };
  days: CopDay[];
}

export interface WeeklyReport {
  title: string;
  panel_path: string;
  weeks_back: number;
  period: {
    start: string;
    end: string;
    previous_start: string;
    previous_end: string;
    partial: boolean;
  };
  has_data: boolean;
  current: ReportMetrics;
  previous: ReportMetrics;
  days: ReportDayRow[];
  rooms: ReportRoom[];
  curve_changes: CurveChange[];
  water_heaters: {
    title: string;
    current: WaterHeaterMetrics;
    previous: WaterHeaterMetrics;
    days: ReportDayRow[];
  }[];
  recommendation: { key: string; text: string; room?: string; value?: number };
}

export interface HolidayState {
  enabled: boolean;
  /** ISO date-time; null = until switched off. */
  until: string | null;
}

export interface Room {
  /** uuid hex; omitted when creating a room. */
  id?: string;
  name: string;
  area_id: string | null;
  trvs: string[];
  temperature_sensor: string | null;
  /** TRV entity_id -> number/sensor entity_id holding valve %. */
  valve_entities: Record<string, string>;
  window_sensors: string[];
  comfort_temp: number;
  eco_temp: number;
  mode: RoomMode;
  weight: number;
  trv_compensation: boolean;
  schedule: WeekSchedule;
  /** Drop to the away temperature while nobody is home. */
  use_presence: boolean;
  /** Devices (TRVs, sensors, valves) come from the area and are kept in sync with it. */
  follow_area: boolean;
  /** Created automatically from its area (informational). */
  auto_created: boolean;
  /** Area name seen at the last sync (the room follows renames while its name equals it). */
  area_name?: string | null;
  /** "auto": write the room sensor's temperature into TRVs that support an external sensor. */
  trv_external_sensor?: ExternalSensorSetting;
}

export type ExternalSensorSetting = "auto" | "off";

export interface HubConfig {
  enabled: boolean;
  rooms: Room[];
  settings: HubSettings;
  holiday: HolidayState;
  /** Areas marked "Don't manage": no room is created for them. */
  excluded_areas: string[];
}

export interface HubEntry {
  entry_id: string;
  title: string;
}

export interface HeatPumpStatus {
  available: boolean | null;
  power: boolean | null;
  mode: string | null;
  compressor_running: boolean | null;
  defrost: boolean | null;
  flow_temp: number | null;
  return_temp: number | null;
  outdoor_temp: number | null;
  setpoint: number | null;
  cop: number | null;
  power_w: number | null;
  daily_cost: number | null;
}

/** Timestamps are accepted as ISO strings or epoch (s or ms); see util.parseTime. */
export type Timestamp = string | number | null;

export interface FlowStatus {
  adjustment_c: number | null;
  reason: string | null;
  next_step_at: Timestamp;
  /** 0.12.1: "satisfied" = off as soon as no room calls, "warm" = off when clearly warm. */
  heat_off_rule?: "satisfied" | "warm";
  /** 0.12.1: since when every room is warm by the margin (null = not warm). */
  warm_since?: Timestamp;
  heat_off_by_hub?: boolean;
  /** 0.12.1: why the hub switched heating off (null while it is not off by the hub). */
  heat_off_reason?: HeatOffReason | null;
}

export type HeatOffReason = "satisfied" | "rooms_warm" | "rooms_off" | "outdoor_warm" | "cycle_guard";

export interface TrvStatus {
  entity_id: string;
  name: string;
  available: boolean;
  temperature: number | null;
  setpoint: number | null;
  hvac_mode: string | null;
  valve_pct: number | null;
  conflict: string | null;
  external_sensor?: TrvExternalSensor | null;
}

/** The TRV regulates on the room sensor's temperature written into it (0.10.0). */
export interface TrvExternalSensor {
  /** The TRV has an external-sensor input (e.g. Sonoff TRVZB). */
  supported: boolean;
  /** The TRV uses the room temperature (setpoint compensation is off). */
  active: boolean;
  last_written: Timestamp;
}

/** Compressor cycles and the cycle guard (0.10.0). */
export interface CyclingStatus {
  running: boolean | null;
  starts_24h: number;
  starts_2h: number;
  median_run_min: number | null;
  median_off_min: number | null;
  guard_enabled: boolean;
  guard_active: boolean;
  guard_since: Timestamp;
  guard_until: Timestamp;
}

export interface RoomStatus {
  id: string;
  name: string;
  area_id: string | null;
  temperature: number | null;
  target: number | null;
  mode: RoomMode;
  effective_mode: EffectiveMode;
  boost_until: Timestamp;
  calling: boolean;
  window_open: boolean;
  valve_pct: number | null;
  deficit: number | null;
  trvs: TrvStatus[];
  /** What the schedule asks for right now (auto rooms), else null. */
  scheduled_mode?: ScheduledMode | null;
  next_change?: NextChange | null;
  override?: RoomOverride | null;
  use_presence?: boolean;
  learning?: RoomLearning | null;
  preheat?: PreheatStatus | null;
  /** Price-aware adjustment applied to the target right now (°C; 0 when none). */
  price_adjust_c?: number | null;
  /** 0.13.0: the TRV strategy applied to this room right now. */
  trv_strategy?: TrvStrategy;
  /** Last 5 pre-heat accuracy entries (full list via room/insights). */
  accuracy?: AccuracyEntry[];
  /** Entity ids the panel queries from the recorder (null when the entity does not exist). */
  entities?: RoomEntities | null;
}

export type LearningConfidence = "low" | "medium" | "high";

export interface RoomLearning {
  /** Learned heat-up rate at the current indoor-outdoor difference; 1.0 default when low. */
  rate_c_per_h: number | null;
  samples: number;
  confidence: LearningConfidence;
  /** The measured heat-ups (room/insights only). */
  points?: LearningPoint[];
}

export interface LearningPoint {
  at: Timestamp;
  rate_c_per_h: number;
  /** Indoor minus outdoor temperature at the start of the heat-up (°C). */
  delta_t: number | null;
}

export interface PreheatStatus {
  active: boolean;
  /** When pre-heat starts (or started) for the coming comfort period. */
  start_at: Timestamp;
  /** The comfort period start it heats towards. */
  for_change_at: Timestamp;
}

export interface AccuracyEntry {
  change_at: Timestamp;
  /** null = not reached within 2 hours of the comfort start. */
  reached_at: Timestamp;
  /** Negative = early; null when not reached. */
  minutes_late: number | null;
}

export interface RoomEntities {
  climate: string | null;
  valve: string | null;
  calling: string | null;
  /** Heat-up rate sensor. */
  rate?: string | null;
}

/** adlar_heatpump/hub/room/insights result. */
export interface RoomInsights {
  learning: RoomLearning | null;
  accuracy: AccuracyEntry[];
}

export type PriceLevel = "cheap" | "normal" | "expensive";

export interface PriceStatus {
  enabled: boolean;
  /** null = no price data for this slot. */
  level: PriceLevel | null;
  /** 0.12.0: "dispatch" while Octopus Intelligent dispatch makes electricity cheap. */
  source?: "tariff" | "dispatch" | null;
  /** 0.12.0: weighted price adjustment of the rooms (°C; > 0 storing heat, < 0 comfort dip). */
  boost_c?: number | null;
  /** 0.12.0: end of the current price level, when known. */
  until?: Timestamp;
  /** 0.12.0: the dispatching entity in use (null = none found / off). */
  dispatch_entity?: string | null;
  /** 0.13.0: why the running dispatch is not counted as cheap (null = not ignored). */
  dispatch_ignored_reason?: "boost" | "not_charging" | null;
  /** 0.13.0: the charging entity a dispatch needs (null = not required). */
  charging_entity?: string | null;
}

export interface HouseEntities {
  demand: string | null;
  flow_adjustment: string | null;
  flow_temp: string | null;
  return_temp: string | null;
  outdoor_temp: string | null;
  energy_today: string | null;
  cost_today: string | null;
}

export interface NextChange {
  at: Timestamp;
  mode: ScheduledMode;
}

export interface RoomOverride {
  target: number | null;
  mode: ManualMode | null;
  /** null = permanent (until cleared). */
  until: Timestamp;
}

export interface PresenceStatus {
  configured: boolean;
  home: boolean;
  away_since: Timestamp;
}

export interface HubWarning {
  key: string;
  room_id?: string;
  entity_id?: string;
  curve?: string;
  /** trv_not_responding (0.11.0): ISO start of the outage. */
  since?: string;
  /** trv_not_responding (0.11.0): ISO time the TRV was last heard of. */
  last_seen?: string;
  /** "last_seen": the device's last-seen sensor; "last_report": the entity's last report. */
  last_seen_kind?: "last_seen" | "last_report";
}

export interface HubStatus {
  enabled: boolean;
  heat_pump: HeatPumpStatus | null;
  demand_pct: number | null;
  demand_room_id: string | null;
  flow: FlowStatus | null;
  rooms: RoomStatus[];
  warnings: HubWarning[];
  cycling?: CyclingStatus | null;
  presence?: PresenceStatus | null;
  holiday?: { enabled: boolean; until: Timestamp } | null;
  /** Bumped on every config change; the panel re-fetches the config when it changes. */
  config_version?: number;
  price?: PriceStatus | null;
  entities?: HouseEntities | null;
  /** Areas with radiator valves (or a room / exclusion), from the last area sync. */
  areas?: AreaStatus[];
  /** Fjord hot water heat pumps of other config entries (read only). */
  water_heaters?: WaterHeaterStatus[];
}

export type WaterHeaterMode = "eco" | "auto" | "boost";

export interface WaterHeaterEntities {
  water_heater: string | null;
  water_temp: string | null;
  setpoint: string | null;
  power: string | null;
  energy: string | null;
  energy_today: string | null;
  cost_today: string | null;
  cop_7d: string | null;
}

export type WaterHeaterScheduleState = "cheap_heating" | "waiting" | "topup" | "legionella" | "off";

/** 0.13.0: the hub's hot water schedule of one Fjord. */
export interface WaterHeaterSchedule {
  mode: DhwScheduleMode;
  state: WaterHeaterScheduleState;
  /** Start of the next cheap period (ISO), null while heating or unknown. */
  next_start: Timestamp;
  /** Tank temperature the current / next period heats to. */
  target: number | null;
  /** Changed on the unit mid-period: respected until the next period. */
  user_override: boolean;
}

/** A Fjord hot water heat pump; shown by the hub, heated on its schedule when that is on (0.13.0). */
export interface WaterHeaterStatus {
  entry_id: string;
  title: string;
  model: string;
  /** Home Assistant device registry id (for the device page link). */
  device_id: string | null;
  available: boolean;
  power: boolean | null;
  work_mode: WaterHeaterMode | null;
  water_temp: number | null;
  setpoint: number | null;
  compressor_running: boolean | null;
  heater_running: boolean | null;
  defrost: boolean | null;
  /** The compressor stopped to protect itself (live problem). */
  fault_active: boolean | null;
  /** Last fault code in the controller's log (e.g. ERR_23_LP), null when none. */
  fault: string | null;
  power_w: number | null;
  energy_today_kwh: number | null;
  cost_today: number | null;
  cop_last_cycle: number | null;
  cop_7d: number | null;
  schedule?: WaterHeaterSchedule | null;
  entities: WaterHeaterEntities;
}

export interface AreaStatus {
  area_id: string;
  name: string;
  trv_count: number;
  /** The room linked to this area, if any. */
  room_id: string | null;
  excluded: boolean;
}

/** adlar_heatpump/hub/areas/sync result. */
export interface AreaSyncResult {
  config: HubConfig;
  created: string[];
  removed: string[];
}

/** A subscription event: a status push, or {closed: true} when the backend ends it. */
export interface StatusMessage {
  status?: HubStatus;
  closed?: boolean;
}

export interface AreaSuggestion {
  trvs: string[];
  temperature_sensors: string[];
  window_sensors: string[];
  valve_entities: Record<string, string>;
}

// ---- Minimal Home Assistant frontend types (only what the panel uses) ----

export interface HassEntity {
  entity_id: string;
  state: string;
  attributes: Record<string, unknown> & {
    friendly_name?: string;
    device_class?: string;
    unit_of_measurement?: string;
  };
}

export interface HassEntityRegistryDisplayEntry {
  entity_id: string;
  platform?: string;
  device_id?: string | null;
  area_id?: string | null;
  hidden?: boolean;
}

export interface HassDevice {
  id: string;
  area_id?: string | null;
}

export interface HassArea {
  area_id: string;
  name: string;
}

export type UnsubscribeFunc = () => Promise<void> | void;

export interface HassConnection {
  connected?: boolean;
  /** home-assistant-js-websocket events: "ready" (after a reconnect), "disconnected", ... */
  addEventListener?(event: string, cb: (...args: unknown[]) => void): void;
  removeEventListener?(event: string, cb: (...args: unknown[]) => void): void;
  subscribeMessage<T>(
    callback: (message: T) => void,
    message: Record<string, unknown> & { type: string },
    options?: { resubscribe?: boolean },
  ): Promise<UnsubscribeFunc>;
}

export interface HomeAssistant {
  states: Record<string, HassEntity>;
  entities?: Record<string, HassEntityRegistryDisplayEntry>;
  devices?: Record<string, HassDevice>;
  areas?: Record<string, HassArea>;
  user?: { is_admin: boolean; name?: string };
  language?: string;
  locale?: { language?: string };
  themes?: { darkMode?: boolean };
  /** Registered actions per domain (used to list notify.* targets). */
  services?: Record<string, Record<string, unknown>>;
  config: { currency?: string; unit_system?: { temperature?: string } };
  connection: HassConnection;
  callWS<T>(message: Record<string, unknown> & { type: string }): Promise<T>;
}

export interface PanelRoute {
  prefix: string;
  path: string;
}

export interface WsError {
  code?: string;
  message?: string;
}

// ---- Recorder websocket shapes (HA 2026.11 core: history/websocket_api.py,
// recorder/websocket_api.py, recorder/models/state.py row_to_compressed_state) ----

/**
 * One row of `history/history_during_period` (compressed state format): `s` state, `a`
 * attributes (absent with no_attributes, and on all but the first row with minimal_response
 * for non-attribute domains), `lu` last_updated epoch seconds, `lc` last_changed only when it
 * differs from lu.
 */
export interface HistoryState {
  s: string;
  a?: Record<string, unknown>;
  lu: number;
  lc?: number;
}

/** entity_id -> rows in time order; `{}` when nothing was recorded. */
export type HistoryResult = Record<string, HistoryState[]>;

export type StatisticsPeriod = "5minute" | "hour" | "day" | "week" | "month" | "year";
export type StatisticType = "change" | "last_reset" | "max" | "mean" | "min" | "state" | "sum";

/** One row of `recorder/statistics_during_period`; start/end are epoch milliseconds. */
export interface StatisticValue {
  start: number;
  end: number;
  change?: number | null;
  max?: number | null;
  mean?: number | null;
  min?: number | null;
  state?: number | null;
  sum?: number | null;
  last_reset?: number | null;
}

/** statistic_id -> rows; ids without statistics are missing. */
export type StatisticsResult = Record<string, StatisticValue[]>;
