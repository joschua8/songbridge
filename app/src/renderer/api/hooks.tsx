// Daten, die mehrere Ansichten brauchen (TanStack Query hält sie zwischen den Ansichten aktuell).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useMemo, type ReactNode } from "react";
import type { Api } from "./client";
import type { AppSettings, CtStatus, ExportSettings, LibraryResponse, MissingSong, Song, SongsResponse } from "./types";

const ApiCtx = createContext<Api | null>(null);
export function ApiProvider({ api, children }: { api: Api; children: ReactNode }) {
  return <ApiCtx.Provider value={api}>{children}</ApiCtx.Provider>;
}
export function useApi(): Api {
  const api = useContext(ApiCtx);
  if (!api) throw new Error("useApi außerhalb von ApiProvider");
  return api;
}

export type ListSong = Song & { kind: "song"; hay: string };
export type ListMissing = MissingSong & { kind: "missing"; id: string; hay: string };

export const KEYS = {
  songs: ["songs"], ct: ["ct"], library: ["library"], settings: ["settings"], exportSettings: ["export-settings"],
  fonts: ["fonts"], toolInfo: ["tool-info"],
} as const;

export function useSongs() {
  const api = useApi();
  const q = useQuery({ queryKey: KEYS.songs, queryFn: () => api.json<SongsResponse>("/api/songs") });
  const data = useMemo(() => {
    const songs: ListSong[] = (q.data?.songs ?? []).map((s) => ({
      ...s, kind: "song",
      hay: `${s.title} ${s.exportName || ""} ${s.author} ${s.sections.map((x) => x.lines.join(" ")).join(" ")}`.toLowerCase(),
    }));
    const missing: ListMissing[] = (q.data?.missing ?? []).map((m) => ({
      ...m, kind: "missing", id: `missing:${m.ctId}`, hay: `${m.title} ${m.author}`.toLowerCase(),
    }));
    return { songs, missing };
  }, [q.data]);
  return { ...data, loaded: q.isSuccess, error: q.error, refetch: q.refetch };
}

export function useCt() {
  const api = useApi();
  const q = useQuery({ queryKey: KEYS.ct, queryFn: () => api.json<CtStatus>("/api/ct/status") });
  return q.data ?? { loggedIn: false, user: "", url: "" };
}

export function useSetCt() {
  const qc = useQueryClient();
  return (s: CtStatus) => qc.setQueryData(KEYS.ct, s);
}

/** Die ChurchTools-Anmeldung ist abgelaufen (401/needsLogin): Status neu holen. */
export function useHandleLoginError() {
  const qc = useQueryClient();
  return (err: unknown): boolean => {
    const e = err as { needsLogin?: boolean };
    if (!e?.needsLogin) return false;
    qc.setQueryData(KEYS.ct, { loggedIn: false, user: "", url: "" });
    return true;
  };
}

export function useLibrary() {
  const api = useApi();
  return useQuery({ queryKey: KEYS.library, queryFn: () => api.json<LibraryResponse>("/api/playlist/library") });
}

export function useAppSettings() {
  const api = useApi();
  return useQuery({ queryKey: KEYS.settings, queryFn: () => api.json<AppSettings>("/api/settings") });
}

export function useExportSettings() {
  const api = useApi();
  return useQuery({ queryKey: KEYS.exportSettings, queryFn: () => api.json<ExportSettings>("/api/export/settings"), staleTime: Infinity });
}

/**
 * Playlist-/Ordner-Einstellungen speichern (PUT /api/playlist/settings). rematch: Lieder im geladenen Ablaufplan
 * neu zuordnen (Bibliothek, Reihenfolge, Makroregeln geändert).
 */
export function useSaveLibrary(onSaved?: (rematch: boolean) => void) {
  const api = useApi();
  const qc = useQueryClient();
  return async (patch: Partial<LibraryResponse["settings"]>, rematch = false): Promise<LibraryResponse> => {
    const cur = qc.getQueryData<LibraryResponse>(KEYS.library);
    try {
      const res = await api.json<LibraryResponse>("/api/playlist/settings", { method: "PUT", body: { ...(cur?.settings ?? {}), ...patch } });
      qc.setQueryData(KEYS.library, res);
      onSaved?.(rematch);
      return res;
    } catch (err) {
      await qc.invalidateQueries({ queryKey: KEYS.library });
      throw err;
    }
  };
}
