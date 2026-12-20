// Zugriff auf die Preload-Brücke (window.songbridge) und den Update-Status.
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { SongBridgeBridge, UpdateStatus } from "../shared/types";

const Ctx = createContext<SongBridgeBridge | null>(null);
export const BridgeProvider = ({ bridge, children }: { bridge: SongBridgeBridge; children: ReactNode }) => <Ctx.Provider value={bridge}>{children}</Ctx.Provider>;
export function useBridge(): SongBridgeBridge {
  const b = useContext(Ctx);
  if (!b) throw new Error("useBridge außerhalb von BridgeProvider");
  return b;
}

export function useUpdateStatus(): UpdateStatus | null {
  const bridge = useBridge();
  const [s, setS] = useState<UpdateStatus | null>(null);
  useEffect(() => {
    void bridge.update.status().then(setS);
    return bridge.update.onStatus(setS);
  }, [bridge]);
  return s;
}
