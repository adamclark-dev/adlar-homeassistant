// Typed wrappers around the adlar_heatpump/hub/* websocket commands.
// Every command carries entry_id; writes are admin-only on the backend.

import type {
  AreaSuggestion,
  HomeAssistant,
  HubConfig,
  HubEntry,
  HubSettings,
  HubStatus,
  Room,
  RoomMode,
  UnsubscribeFunc,
  WsError,
} from "./types";

const P = "adlar_heatpump/hub";

export const fetchEntries = async (hass: HomeAssistant): Promise<HubEntry[]> =>
  (await hass.callWS<{ entries: HubEntry[] }>({ type: `${P}/entries` })).entries;

export const fetchConfig = async (hass: HomeAssistant, entryId: string): Promise<HubConfig> =>
  (await hass.callWS<{ config: HubConfig }>({ type: `${P}/config/get`, entry_id: entryId }))
    .config;

export const saveSettings = async (
  hass: HomeAssistant,
  entryId: string,
  settings: HubSettings,
): Promise<HubConfig> =>
  (
    await hass.callWS<{ config: HubConfig }>({
      type: `${P}/settings/save`,
      entry_id: entryId,
      settings,
    })
  ).config;

export const setEnabled = async (
  hass: HomeAssistant,
  entryId: string,
  enabled: boolean,
): Promise<HubConfig> =>
  (
    await hass.callWS<{ config: HubConfig }>({
      type: `${P}/enabled/set`,
      entry_id: entryId,
      enabled,
    })
  ).config;

export const saveRoom = async (hass: HomeAssistant, entryId: string, room: Room): Promise<Room> =>
  (await hass.callWS<{ room: Room }>({ type: `${P}/room/save`, entry_id: entryId, room })).room;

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

export const subscribeStatus = (
  hass: HomeAssistant,
  entryId: string,
  callback: (status: HubStatus) => void,
): Promise<UnsubscribeFunc> =>
  hass.connection.subscribeMessage<{ status: HubStatus }>(
    (msg) => callback(msg.status),
    { type: `${P}/subscribe`, entry_id: entryId },
  );

export const errorMessage = (err: unknown): string => {
  if (err && typeof err === "object") {
    const e = err as WsError;
    if (e.message) return e.code ? `${e.message} (${e.code})` : e.message;
  }
  return String(err);
};
