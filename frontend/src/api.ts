// Typed wrappers around the adlar_heatpump/hub/* websocket commands.
// Every command carries entry_id; writes are admin-only on the backend.

import {
  DAYS,
  type AreaSuggestion,
  type AreaSyncResult,
  type CopResult,
  type HomeAssistant,
  type HubConfig,
  type HubEntry,
  type HubSettings,
  type ManualMode,
  type OverrideDuration,
  type Room,
  type RoomInsights,
  type RoomMode,
  type StatusMessage,
  type UnsubscribeFunc,
  type WeekSchedule,
  type WeeklyReport,
  type WsError,
} from "./types";

const P = "adlar_heatpump/hub";

const emptyWeek = (): WeekSchedule =>
  Object.fromEntries(DAYS.map((d) => [d, []])) as unknown as WeekSchedule;

/** Fill fields added in 0.7.0 with their documented defaults (defensive; the backend sends them). */
export const normalizeRoom = (room: Room): Room => ({
  ...room,
  schedule: { ...emptyWeek(), ...(room.schedule ?? {}) },
  use_presence: room.use_presence ?? true,
  follow_area: room.follow_area ?? false,
  auto_created: room.auto_created ?? false,
});

const SETTINGS_DEFAULTS: Pick<
  HubSettings,
  | "away_temp"
  | "away_delay_min"
  | "presence_entities"
  | "holiday_temp"
  | "override_default"
  | "preheat_enabled"
  | "max_preheat_min"
  | "price_aware"
  | "price_preheat_c"
  | "price_setback_c"
  | "price_comfort_dip_c"
  | "dispatch_entity"
  | "auto_rooms"
  | "heat_off_when_satisfied"
  | "heat_off_margin_c"
  | "heat_off_delay_min"
  | "heat_off_outdoor_c"
  | "trv_strategy"
  | "trv_limiter_offset_c"
  | "dispatch_charging_entity"
  | "dhw_schedule"
  | "dhw_target_c"
  | "dhw_allow_heater"
  | "dhw_topup_below_c"
  | "dhw_legionella"
  | "dhw_legionella_day"
  | "dhw_legionella_c"
  | "report_notify"
  | "report_day"
  | "report_time"
> = {
  away_temp: 16,
  away_delay_min: 15,
  presence_entities: [],
  holiday_temp: 12,
  override_default: "next_change",
  preheat_enabled: true,
  max_preheat_min: 180,
  price_aware: false,
  price_preheat_c: 0.5,
  price_setback_c: 1,
  price_comfort_dip_c: 0,
  dispatch_entity: "",
  auto_rooms: true,
  heat_off_when_satisfied: false,
  heat_off_margin_c: 0.5,
  heat_off_delay_min: 30,
  heat_off_outdoor_c: 16,
  trv_strategy: "regulate",
  trv_limiter_offset_c: 1.5,
  dispatch_charging_entity: "",
  dhw_schedule: "off",
  dhw_target_c: 50,
  dhw_allow_heater: false,
  dhw_topup_below_c: 0,
  dhw_legionella: true,
  dhw_legionella_day: "sun",
  dhw_legionella_c: 60,
  report_notify: "",
  report_day: "sun",
  report_time: "18:00",
};

const normalizeConfig = (config: HubConfig): HubConfig => ({
  ...config,
  rooms: config.rooms.map(normalizeRoom),
  settings: { ...SETTINGS_DEFAULTS, ...config.settings },
  holiday: config.holiday ?? { enabled: false, until: null },
  excluded_areas: config.excluded_areas ?? [],
});

export const fetchEntries = async (hass: HomeAssistant): Promise<HubEntry[]> =>
  (await hass.callWS<{ entries: HubEntry[] }>({ type: `${P}/entries` })).entries;

export const fetchConfig = async (hass: HomeAssistant, entryId: string): Promise<HubConfig> =>
  normalizeConfig(
    (await hass.callWS<{ config: HubConfig }>({ type: `${P}/config/get`, entry_id: entryId }))
      .config,
  );

export const saveSettings = async (
  hass: HomeAssistant,
  entryId: string,
  settings: HubSettings,
): Promise<HubConfig> =>
  normalizeConfig(
    (
      await hass.callWS<{ config: HubConfig }>({
        type: `${P}/settings/save`,
        entry_id: entryId,
        settings,
      })
    ).config,
  );

export const setEnabled = async (
  hass: HomeAssistant,
  entryId: string,
  enabled: boolean,
): Promise<HubConfig> =>
  normalizeConfig(
    (
      await hass.callWS<{ config: HubConfig }>({
        type: `${P}/enabled/set`,
        entry_id: entryId,
        enabled,
      })
    ).config,
  );

/** Holiday mode; until is an ISO date-time or null (indefinite). */
export const setHoliday = async (
  hass: HomeAssistant,
  entryId: string,
  enabled: boolean,
  until: string | null,
): Promise<HubConfig> =>
  normalizeConfig(
    (
      await hass.callWS<{ config: HubConfig }>({
        type: `${P}/holiday/set`,
        entry_id: entryId,
        enabled,
        until,
      })
    ).config,
  );

export const saveRoom = async (hass: HomeAssistant, entryId: string, room: Room): Promise<Room> =>
  normalizeRoom(
    (await hass.callWS<{ room: Room }>({ type: `${P}/room/save`, entry_id: entryId, room })).room,
  );

export interface OverrideRequest {
  target?: number;
  mode?: ManualMode;
  duration?: OverrideDuration;
}

/** Temporary override of a room's target or mode; the backend computes its end. */
export const setOverride = async (
  hass: HomeAssistant,
  entryId: string,
  roomId: string,
  req: OverrideRequest,
): Promise<Room> =>
  normalizeRoom(
    (
      await hass.callWS<{ room: Room }>({
        type: `${P}/room/override`,
        entry_id: entryId,
        room_id: roomId,
        ...req,
      })
    ).room,
  );

export const clearOverride = async (
  hass: HomeAssistant,
  entryId: string,
  roomId: string,
): Promise<Room> =>
  normalizeRoom(
    (
      await hass.callWS<{ room: Room }>({
        type: `${P}/room/override`,
        entry_id: entryId,
        room_id: roomId,
        clear: true,
      })
    ).room,
  );

export const deleteRoom = async (
  hass: HomeAssistant,
  entryId: string,
  roomId: string,
): Promise<void> => {
  await hass.callWS({ type: `${P}/room/delete`, entry_id: entryId, room_id: roomId });
};

/** Start a boost (backend default length when minutes is omitted); minutes 0 cancels. */
export const boostRoom = async (
  hass: HomeAssistant,
  entryId: string,
  roomId: string,
  minutes?: number,
): Promise<void> => {
  await hass.callWS({
    type: `${P}/room/boost`,
    entry_id: entryId,
    room_id: roomId,
    ...(minutes === undefined ? {} : { minutes }),
  });
};

export const setRoomMode = async (
  hass: HomeAssistant,
  entryId: string,
  roomId: string,
  mode: RoomMode,
): Promise<void> => {
  await hass.callWS({ type: `${P}/room/mode`, entry_id: entryId, room_id: roomId, mode });
};

export const suggestArea = async (
  hass: HomeAssistant,
  entryId: string,
  areaId: string,
): Promise<AreaSuggestion> =>
  hass.callWS<AreaSuggestion>({ type: `${P}/area/suggest`, entry_id: entryId, area_id: areaId });

/** Create / update / remove the rooms that come from areas now (needs auto_rooms on). */
export const syncAreas = async (hass: HomeAssistant, entryId: string): Promise<AreaSyncResult> => {
  const res = await hass.callWS<AreaSyncResult>({ type: `${P}/areas/sync`, entry_id: entryId });
  return { ...res, config: normalizeConfig(res.config) };
};

/** Mark an area "Don't manage" (its area room is deleted) or manage it again. */
export const setAreaExcluded = async (
  hass: HomeAssistant,
  entryId: string,
  areaId: string,
  excluded: boolean,
): Promise<HubConfig> =>
  normalizeConfig(
    (
      await hass.callWS<{ config: HubConfig }>({
        type: `${P}/areas/exclude`,
        entry_id: entryId,
        area_id: areaId,
        excluded,
      })
    ).config,
  );

/** Weekly report: this week (weeksBack 0) or n weeks ago, compared with the week before. */
export const fetchReport = async (
  hass: HomeAssistant,
  entryId: string,
  weeksBack = 0,
): Promise<WeeklyReport> =>
  hass.callWS<WeeklyReport>({ type: `${P}/report`, entry_id: entryId, weeks_back: weeksBack });

/** Energy-based COP (ledger): 24 h / 7 d / 30 d, system and per day for the last `days` days. */
export const fetchCop = async (hass: HomeAssistant, entryId: string, days = 30): Promise<CopResult> =>
  hass.callWS<CopResult>({ type: `${P}/cop`, entry_id: entryId, days });

/** Learned heat-up rate and the full pre-heat accuracy log of one room. */
export const fetchRoomInsights = async (
  hass: HomeAssistant,
  entryId: string,
  roomId: string,
): Promise<RoomInsights> => {
  const res = await hass.callWS<Partial<RoomInsights>>({
    type: `${P}/room/insights`,
    entry_id: entryId,
    room_id: roomId,
  });
  return { learning: res.learning ?? null, accuracy: res.accuracy ?? [] };
};

/** Forget the learned heat-up rate of one room, or of every room when roomId is omitted. */
export const resetLearning = async (
  hass: HomeAssistant,
  entryId: string,
  roomId?: string,
): Promise<void> => {
  await hass.callWS({
    type: `${P}/learning/reset`,
    entry_id: entryId,
    ...(roomId === undefined ? {} : { room_id: roomId }),
  });
};

/**
 * Status subscription. The backend ends it with an event `{closed: true}` when the hub stops or
 * reloads (an error result after the subscription started is dropped by the HA websocket
 * client, so the event is what the panel relies on to resubscribe).
 */
export const subscribeStatus = (
  hass: HomeAssistant,
  entryId: string,
  callback: (msg: StatusMessage) => void,
): Promise<UnsubscribeFunc> =>
  hass.connection.subscribeMessage<StatusMessage>(callback, {
    type: `${P}/subscribe`,
    entry_id: entryId,
  });

export const errorMessage = (err: unknown): string => {
  if (err && typeof err === "object") {
    const e = err as WsError;
    if (e.message) return e.code ? `${e.message} (${e.code})` : e.message;
  }
  return String(err);
};
