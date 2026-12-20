// Zugriff auf das Python-Backend (http://127.0.0.1:<port>). Jede Anfrage trägt den Zugangsschlüssel als Header.

export interface ApiErrorBody {
  error?: string | { code: string; params?: Record<string, unknown>; message: string };
  needsLogin?: boolean;
  needsTotp?: boolean;
  needsSettings?: boolean;
  conflict?: boolean;
  existingId?: string;
  [key: string]: unknown;
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly data: ApiErrorBody = {}, readonly code = "") {
    super(message);
  }
  /** Endpunkt gibt es in dieser Version nicht (Werkzeuge). */
  get notAvailable(): boolean {
    return this.status === 404 || this.status === 405 || this.status === 501;
  }
  get needsLogin(): boolean {
    return Boolean(this.data.needsLogin) || this.status === 401;
  }
}

export function errorFrom(status: number, data: ApiErrorBody): ApiError {
  const e = data.error;
  if (typeof e === "string") return new ApiError(e, status, data);
  if (e && typeof e === "object") return new ApiError(e.message, status, data, e.code);
  return new ApiError(`HTTP ${status}`, status, data);
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  form?: FormData;
  signal?: AbortSignal;
}

export interface Api {
  baseUrl: string;
  json<T>(path: string, opts?: RequestOptions): Promise<T>;
  /** Antwort mit Datei (Download); wirft bei Fehlerstatus. */
  file(path: string, opts?: RequestOptions): Promise<Response>;
}

export function createApi(baseUrl: string, token: string, fetchImpl: typeof fetch = (...a) => fetch(...a)): Api {
  async function raw(path: string, opts: RequestOptions = {}): Promise<Response> {
    const headers: Record<string, string> = { "X-SongBridge-Token": token };
    let body: BodyInit | undefined;
    if (opts.form) body = opts.form;
    else if (opts.body !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(opts.body);
    }
    const res = await fetchImpl(baseUrl + path, { method: opts.method ?? (body ? "POST" : "GET"), headers, body, signal: opts.signal });
    if (!res.ok) throw errorFrom(res.status, (await res.json().catch(() => ({}))) as ApiErrorBody);
    return res;
  }
  return {
    baseUrl,
    async json<T>(path: string, opts?: RequestOptions) {
      const res = await raw(path, opts);
      return (await res.json().catch(() => ({}))) as T;
    },
    file: raw,
  };
}

/** Lied-ID (relativer Pfad) für die URL kodieren, Schrägstriche bleiben. */
export const songPath = (id: string) => id.split("/").map(encodeURIComponent).join("/");

/** Dateiname aus Content-Disposition: filename* (UTF-8, mit Umlauten) vor dem ASCII-Ersatz filename=. */
export function dispositionName(res: Response, fallback: string): string {
  const h = res.headers.get("Content-Disposition") || "";
  const star = h.match(/filename\*=UTF-8''([^;]+)/i);
  if (star) {
    try {
      return decodeURIComponent(star[1]);
    } catch {
      /* Rückfall unten */
    }
  }
  const plain = h.match(/filename="?([^";]+)/i);
  return plain ? plain[1] : fallback;
}

/** URL-codiertes JSON aus einem Antwort-Header (X-Playlist-Notes u. ä.). */
export function headerJson<T>(res: Response, name: string, fallback: T): T {
  try {
    return JSON.parse(decodeURIComponent(res.headers.get(name) || "")) as T;
  } catch {
    return fallback;
  }
}

/** Antwort als Datei speichern. Electron zeigt dazu den Speichern-Dialog (main/index.ts, will-download). */
export async function saveResponse(res: Response, fallback: string): Promise<{ name: string; size: number }> {
  const blob = await res.blob();
  const name = dispositionName(res, fallback);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
  return { name, size: blob.size };
}
