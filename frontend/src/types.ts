// Shapes shared with the backend websocket API (adlar_heatpump/hub/*).
// Keep in sync with custom_components/adlar_heatpump hub websocket handlers.

export type FlowControl = "valve_led" | "deficit" | "off";
export type RoomMode = "comfort" | "eco" | "off";
export type EffectiveMode = "comfort" | "eco" | "off" | "boost" | "window";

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
}

export interface HubConfig {
  enabled: boolean;
  rooms: Room[];
  settings: HubSettings;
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
}

export interface TrvStatus {
  entity_id: string;
  name: string;
  available: boolean;
  temperature: number | null;
  setpoint: number | null;
  hvac_mode: string | null;
  valve_pct: number | null;
  conflict: string | null;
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
}

export interface HubWarning {
  key: string;
  room_id?: string;
  entity_id?: string;
}

export interface HubStatus {
  enabled: boolean;
  heat_pump: HeatPumpStatus | null;
  demand_pct: number | null;
  demand_room_id: string | null;
  flow: FlowStatus | null;
  rooms: RoomStatus[];
  warnings: HubWarning[];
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
