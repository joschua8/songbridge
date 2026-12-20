import type { SongBridgeBridge } from "../shared/types";

declare global {
  interface Window {
    songbridge: SongBridgeBridge;
  }
}

