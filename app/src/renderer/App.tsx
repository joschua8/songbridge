import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { BackendStatus, SongBridgeBridge } from "../shared/types";
import { Button, Logo, StatusBadge } from "../design-system/components";
import { ToastProvider } from "../ui";
import { createApi } from "./api/client";
import { ApiProvider } from "./api/hooks";
import { BridgeProvider } from "./bridge";
import { Shell } from "./Shell";

/**
 * Wurzel der Oberfläche: Ladebildschirm, bis der Hintergrunddienst bereit ist, die Fehlerseite, wenn er nicht
 * startet (02-design.md), sonst die App.
 */
export function App({ bridge }: { bridge: SongBridgeBridge }) {
  const [status, setStatus] = useState<BackendStatus | null>(null);
  useEffect(() => {
    void bridge.backend.status().then(setStatus);
    return bridge.backend.onStatus(setStatus);
  }, [bridge]);

  const api = useMemo(
    () => (status?.state === "ready" && status.port && status.token ? createApi(`http://127.0.0.1:${status.port}`, status.token) : null),
    [status?.state, status?.port, status?.token],
  );
  const queryClient = useMemo(() => new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } }), []);
  // Neuer Port nach einem Neustart des Dienstes: alles neu laden.
  useEffect(() => { if (api) void queryClient.invalidateQueries(); }, [api, queryClient]);

  if (status?.state === "failed") return <ErrorPage status={status} bridge={bridge} />;
  if (!api) return <Loading slow={Boolean(status?.slow)} />;
  return (
    <BridgeProvider bridge={bridge}>
      <QueryClientProvider client={queryClient}>
        <ApiProvider api={api}>
          <ToastRoot />
        </ApiProvider>
      </QueryClientProvider>
    </BridgeProvider>
  );
}

function ToastRoot() {
  const { t } = useTranslation();
  return <ToastProvider region={t("app.messages")}><Shell /></ToastProvider>;
}

export function Loading({ slow }: { slow: boolean }) {
  const { t } = useTranslation();
  return (
    <main className="boot" aria-busy="true">
      <Logo size={56} wordmark />
      <p className="subtle">{t("boot.starting")}</p>
      {slow && <p className="subtle">{t("boot.slow")}</p>}
    </main>
  );
}

export function ErrorPage({ status, bridge }: { status: BackendStatus; bridge: SongBridgeBridge }) {
  const { t } = useTranslation();
  const [restarting, setRestarting] = useState(false);
  return (
    <main className="boot-error">
      <StatusBadge status="missing">{t("boot.errorBadge")}</StatusBadge>
      <h1>{t("boot.errorTitle")}</h1>
      <div className="row">
        <Button variant="primary" disabled={restarting} onClick={() => { setRestarting(true); void bridge.backend.restart(); }}>
          {t("boot.restart")}
        </Button>
        <Button onClick={() => void bridge.openLogs()}>{t("boot.openFolder")}</Button>
      </div>
      <p className="muted">{t("boot.logFile")} <code>{status.logFile}</code></p>
      {status.logTail && <pre className="log">{status.logTail}</pre>}
    </main>
  );
}
