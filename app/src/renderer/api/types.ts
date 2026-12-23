// Antworten des Python-Backends (songbridge/app.py, tools.py). Nur die Felder, die die Oberfläche nutzt.

export interface Section { label: string; lines: string[] }

export interface Song {
  id: string;
  title: string;
  exportName: string;
  author: string;
  ccli: string;
  copyright: string;
  manual: boolean;
  edited: boolean;
  hasOriginal: boolean;
  langCount: number;
  folder: string;
  sections: Section[];
}

export interface MissingSong { ctId: string; title: string; author: string; category: string; covered: boolean; link: string }
export interface SongsResponse { songs: Song[]; missing: MissingSong[] }
export interface SongDetail extends Song { freetext: string }

export interface UploadResult {
  file: string; ok?: boolean; id?: string; title?: string; warnings?: string[];
  skipped?: boolean; conflict?: boolean; existingId?: string; error?: string;
}

export interface FreetextInput { title: string; author: string; copyright: string; ccli: string; text: string; bilingual: boolean; bilingualTouched: boolean }
export interface FreetextPreview { detected?: { bilingual: boolean; reason: string }; warnings: string[]; sections: Section[]; langCount: number }

export interface FontInfo { name: string; css: string; windows: boolean }
export type ExportStyle = Record<string, unknown> & {
  slide_break: "lines" | "paragraph";
  hotkeys: Record<string, string>;
  margin_left: number; margin_top: number; margin_right: number; margin_bottom: number;
  shrink_to_fit: boolean; outline: boolean; shadow: boolean;
};
export interface ExportSettings { style: ExportStyle; defaults: ExportStyle; fonts: FontInfo[] }
export interface PreviewPara { kind: "main" | "translation" | "title" | "meta" | "spacer" | "gap"; text: string }
export interface PreviewGroup { name: string; color: string; hotkey: string; title: boolean; slides: PreviewPara[][] }
export interface PreviewResponse { title: string; exportName: string; notes: string; groups: PreviewGroup[] }

export interface CtStatus { loggedIn: boolean; user: string; url: string; autoError?: string }
export interface AppSettings {
  ctUrl: string; ctUser: string; ctTokenSaved: boolean; ctPasswordSaved: boolean; songsDir: string; defaultUrl: string; ct: CtStatus;
  language: "" | "de" | "en"; theme: "system" | "dark" | "light"; autoUpdate: boolean;
}

export interface CtEvent { id: number; name: string; calendar: string; start: string; canceled: boolean }
export interface MatchDoc { rel: string; library: string; name: string }
export interface PlanItem {
  id: string | number;
  type: "header" | "normal" | "song" | "media" | "macro";
  title: string;
  start?: string;
  before?: boolean;
  duration?: number;
  responsible?: string;
  note?: string;
  auto?: "" | "vaterunser" | "stille" | "pdf" | "skipped";
  error?: string;
  match?: { status: "exact" | "normalized" | "similar" | "missing"; doc?: MatchDoc | null; candidates?: MatchDoc[] };
  song?: { arrangement?: string };
  tech_note?: string;
  media?: { source: "silence" | "ct"; kind: "slides" | "pro" | "pdf" | "image" | "video" | "audio"; count?: number; name?: string } | null;
  macro?: { uuid: string; name: string } | null;
  position?: "before" | "after";
  target?: string;
  macros?: { uuid?: string; name: string; on: boolean }[];
}
export interface PlanResponse { agenda: { isFinal: boolean }; items: PlanItem[]; playlistName: string; libraryFound: boolean; notes: string[] }

export interface MacroRule { match: string; uuid: string; name: string; mode: "header" | "slide-before" | "slide-after" }
export interface PlaylistSettings {
  song_library: string; show_root: string; silence_dir: string; pp_api: string; macros_file: string;
  macro_rules: MacroRule[]; header_color: string; item_color: string; library_order: string[];
  include_items: boolean; include_before?: boolean; add_lords_prayer: boolean; add_silence: boolean; convert_pdfs: boolean;
  macros_enabled: boolean; embed_songs: boolean;
  [key: string]: unknown;
}
export interface LibraryResponse {
  settings: PlaylistSettings; docs: MatchDoc[]; libraries: string[]; root: string; detected: string;
  songDir: string; songDirOk: boolean; songDirCount: number; libraryDirs: { name: string; path: string }[];
  silenceCount: number; macros: { uuid: string; name: string }[]; macrosFile: string; macrosError: string;
}

export interface SyncItem { rel: string; title: string; status: "new" | "changed" | "unchanged" | "unknown"; reason?: string; arrangement?: string }
export interface SyncPlan {
  items: SyncItem[];
  missing: { titel: string; kategorie: string; autor: string; link: string }[];
  removed: { title: string; rel: string; arrangement?: string }[];
  counts: { new: number; changed: number; unchanged: number; unknown: number; missing: number; removed: number; songs: number };
  checked: number;
}
export interface ImportSummary { ok?: boolean; error?: string; downloaded: number; skipped: number; missing: number; failed: { title: string; error: string }[]; deleted?: number }
export interface ImportState { running: boolean; log: string[]; next: number; summary: ImportSummary | null }

export interface DiffRow {
  id: string; title: string; status: "db_only" | "different" | "same" | "pp_only" | "error";
  manual?: boolean; pp?: { file: string; modified: number } | null; proName?: string; note?: string; onlyDb: string[]; onlyPp: string[];
}
export interface DiffResponse { dir: string; rows: DiffRow[] }
export interface WriteResult { written: string[]; failed: string[]; dir: string; backup?: string }

export interface DupeLine { k: "text" | "group" | "slide"; text: string }
export interface DupePair { op: "same" | "change" | "del" | "add"; l?: DupeLine; r?: DupeLine }
export type DupeStatus = "identical" | "layout" | "minor" | "text";
export interface DupeFile {
  path: string; file: string; library: string; modified: number; slides: number; lines: number; size: number; error?: string;
  keep: boolean; status?: DupeStatus; arrangement?: string[]; format?: Record<string, unknown>; pairs?: DupePair[];
}
/** duplicate: gleicher Liedtext. name: nur der Name ist gleich – kein Duplikat, wird nie gesammelt ausgewählt. */
export interface DupeGroup { kind: "duplicate" | "name"; title: string; status: DupeStatus; files: DupeFile[] }
export interface DupesResponse { dirs: { library: string; path: string }[]; groups: DupeGroup[] }
export interface DupesDeleteResult { moved: string[]; failed: string[]; backup: string }

export interface ToolInfo { ytdlp: boolean; ffmpeg: boolean; soffice: boolean }
export interface YoutubeJob { id: string; status: "queued" | "running" | "done" | "error"; progress?: number; title?: string; filename?: string; error?: string; speed?: string; eta?: string }
export interface FontsResponse { settings: { auto_replace: boolean; overrides: Record<string, string> }; installed: string[]; installedCount: number }
export interface FontScan { files?: number; fonts: { name: string; installed: boolean; replacement?: string; reason?: string; count: number; docs?: string[] }[] }
export interface FontFixResult { changed: number; replacements: unknown; backup?: string }
