// Gemeinsamer Zustand der Oberfläche: aktuelle Ansicht, Sprünge zwischen Ansichten, Stand des Synchronisierens.
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import type { IconName } from "../design-system/components";

export type ViewId = "plan" | "songs" | "upload" | "freetext" | "export" | "import" | "ppdiff" | "dupes" | "tools" | "settings";
export type NavId = "plan" | "songs" | "new" | "export" | "sync" | "tools" | "settings";

export type NavGroup = "service" | "songs" | "sync" | "tools" | "foot";
/** Seitenleiste wie in der bisherigen Oberfläche: Gottesdienst, Lieder, Abgleich, Werkzeuge; Einstellungen unten. */
export const NAV: { id: NavId; icon: IconName; views: ViewId[]; group: NavGroup }[] = [
  { id: "plan", icon: "calendar", views: ["plan"], group: "service" },
  { id: "songs", icon: "music", views: ["songs"], group: "songs" },
  { id: "new", icon: "plus", views: ["upload", "freetext"], group: "songs" },
  { id: "export", icon: "slides", views: ["export"], group: "songs" },
  { id: "sync", icon: "sync", views: ["import", "ppdiff", "dupes"], group: "sync" },
  { id: "tools", icon: "tools", views: ["tools"], group: "tools" },
  { id: "settings", icon: "settings", views: ["settings"], group: "foot" },
];
const ALL_VIEWS = NAV.flatMap((n) => n.views);
export const navOf = (v: ViewId): NavId => NAV.find((n) => n.views.includes(v))!.id;

export type LibFilter = "all" | "ct" | "manual" | "missing";
/** Stand eines Synchronisieren-Schritts für die Badges und den Zähler in der Seitenleiste. */
export interface PipeState { todo: number; text: string; tone: "pending" | "ok" | "todo" }

export const store = {
  get(k: string): string | null {
    try { return localStorage.getItem(k); } catch { return null; }
  },
  set(k: string, v: string): void {
    try { localStorage.setItem(k, v); } catch { /* privat */ }
  },
  json<T>(k: string, fallback: T): T {
    try { return (JSON.parse(localStorage.getItem(k) || "null") as T) ?? fallback; } catch { return fallback; }
  },
};

interface AppState {
  view: ViewId;
  go(v: ViewId): void;
  /** Menüpunkt öffnen: zuletzt gezeigte Unteransicht. */
  openNav(n: NavId): void;
  visited: Set<NavId>;

  editing: string | null;
  editSong(id: string): void;
  endEdit(): void;
  prefill: { n: number; title?: string; author?: string } | null;
  startFreetext(p: { title?: string; author?: string }): void;

  selectedSong: string | null;
  showSong(id: string | null): void;
  libFilter: LibFilter;
  setLibFilter(f: LibFilter): void;

  exportFocus: string | null;
  previewSong(id: string, jump?: boolean): void;

  pipe: Partial<Record<"import" | "ppdiff" | "dupes", PipeState>>;
  setPipe(k: "import" | "ppdiff" | "dupes", s: PipeState | undefined): void;
  /** Wird erhöht, wenn sich Lieder oder Bibliothek geändert haben -> Abgleich und Duplikate neu laden. */
  syncEpoch: number;
  bumpSync(): void;
  /** Bibliothek/Regeln geändert: geladenen Ablaufplan neu zuordnen. */
  planEpoch: number;
  bumpPlan(): void;
}

const Ctx = createContext<AppState | null>(null);
export const useApp = () => {
  const s = useContext(Ctx);
  if (!s) throw new Error("useApp außerhalb von AppStateProvider");
  return s;
};

export function AppStateProvider({ children, initial }: { children: ReactNode; initial: ViewId }) {
  const saved = store.get("tab") as ViewId | null;
  const [view, setView] = useState<ViewId>(saved && ALL_VIEWS.includes(saved) && saved !== "freetext" ? saved : initial);
  const [visited, setVisited] = useState<Set<NavId>>(() => new Set([navOf(view)]));
  const [lastView, setLastView] = useState<Partial<Record<NavId, ViewId>>>(() => store.json("navlast", {}));
  const [prefill, setPrefill] = useState<AppState["prefill"]>(null);
  const [selectedSong, setSelectedSong] = useState<string | null>(null);
  const [libFilter, setLibFilter] = useState<LibFilter>("all");
  const [exportFocus, setExportFocus] = useState<string | null>(null);
  const [pipe, setPipeState] = useState<AppState["pipe"]>({});
  const [syncEpoch, setSyncEpoch] = useState(0);
  const [planEpoch, setPlanEpoch] = useState(0);

  const go = useCallback((v: ViewId) => {
    const nav = navOf(v);
    setView(v);
    setVisited((s) => (s.has(nav) ? s : new Set([...s, nav])));
    setLastView((l) => {
      const next = { ...l, [nav]: v };
      store.set("navlast", JSON.stringify(next));
      return next;
    });
    store.set("tab", v);
  }, []);

  const [editing, setEditing] = useState<string | null>(null);
  const openNav = useCallback((n: NavId) => {
    const def = NAV.find((x) => x.id === n)!;
    const last = lastView[n];
    go(!last || !def.views.includes(last) || (last === "freetext" && editing) ? def.views[0] : last);
  }, [go, lastView, editing]);

  // Feste Referenzen: Ansichten nutzen sie in Effekten. Mit neuen Funktionen bei jeder Änderung liefen diese endlos.
  const setPipe = useCallback<AppState["setPipe"]>((k, s) => setPipeState((p) => ({ ...p, [k]: s })), []);
  const bumpSync = useCallback(() => setSyncEpoch((n) => n + 1), []);
  const bumpPlan = useCallback(() => setPlanEpoch((n) => n + 1), []);

  const value = useMemo<AppState>(() => ({
    view, go, openNav, visited,
    editing,
    editSong: (id) => { setEditing(id); go("freetext"); },
    endEdit: () => setEditing(null),
    prefill,
    startFreetext: (p) => { setEditing(null); setPrefill((old) => ({ n: (old?.n ?? 0) + 1, ...p })); go("freetext"); },
    selectedSong,
    showSong: (id) => { setSelectedSong(id); go("songs"); },
    libFilter, setLibFilter,
    exportFocus,
    previewSong: (id, jump = true) => { setExportFocus(id); if (jump) go("export"); },
    pipe,
    setPipe,
    syncEpoch,
    bumpSync,
    planEpoch,
    bumpPlan,
  }), [view, go, openNav, visited, editing, prefill, selectedSong, libFilter, exportFocus, pipe, setPipe, syncEpoch, bumpSync, planEpoch, bumpPlan]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
