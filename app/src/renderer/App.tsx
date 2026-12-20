import { useEffect, useState } from "react";
import type { BackendStatus, SongBridgeBridge } from "../shared/types";
import logoUrl from "../design-system/assets/Logo/songbridge-logo-dunkel.svg";

/**
 * Stufe 1: Diese Seite zeigt nur den Ladebildschirm und die Fehlerseite (docs/desktop-app/02-design.md).
 * Sobald der Dienst bereit ist, lädt das Fenster die bisherige Oberfläche. In Stufe 2 wird hier die neue
 * React-Oberfläche aufgebaut.
 */
export function App({ bridge }: { bridge: SongBridgeBridge }) {
  const [status, setStatus] = useState<BackendStatus | null>(null);
  useEffect(() => {
    void bridge.backend.status().then(setStatus);
    return bridge.backend.onStatus(setStatus);
  }, [bridge]);

  if (status?.state === "failed") return <ErrorPage status={status} bridge={bridge} />;
  return <Loading slow={Boolean(status?.slow)} />;
}

export function Loading({ slow }: { slow: boolean }) {
  return (
    <main className="center" aria-busy="true">
      <img src={logoUrl} alt="SongBridge" className="logo" />
      <p className="subtle">SongBridge wird gestartet</p>
      {slow && <p className="subtle">Das dauert länger als sonst.</p>}
    </main>
  );
}

export function ErrorPage({ status, bridge }: { status: BackendStatus; bridge: SongBridgeBridge }) {
  const [restarting, setRestarting] = useState(false);
  return (
    <main className="page">
      <span className="badge danger" role="status">
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 3 2.5 20h19L12 3Z" /><path d="M12 10v4" /><path d="M12 17.5v.01" />
        </svg>
        Backend nicht erreichbar
      </span>
      <h1>SongBridge konnte den Hintergrunddienst nicht starten.</h1>
      <div className="actions">
        <button className="btn primary" disabled={restarting} onClick={() => { setRestarting(true); void bridge.backend.restart(); }}>
          Backend neu starten
        </button>
        <button className="btn secondary" onClick={() => void bridge.openLogs()}>Ordner öffnen</button>
      </div>
      <p className="muted">Logdatei: <code>{status.logFile}</code></p>
      {status.logTail && <pre className="log">{status.logTail}</pre>}
    </main>
  );
}
