import { spawn, type ChildProcess, type SpawnOptions } from "node:child_process";
import { randomBytes } from "node:crypto";
import { EventEmitter } from "node:events";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { BackendStatus } from "../shared/types";

export const READY_PREFIX = "SONGBRIDGE_READY ";
const START_TIMEOUT_MS = 60_000;
const SLOW_AFTER_MS = 10_000;
/** So viele Abstürze innerhalb von CRASH_WINDOW_MS werden still mit Neustart beantwortet, danach Fehlerseite. */
const AUTO_RESTARTS = 2;
const CRASH_WINDOW_MS = 60_000;

export interface BackendCommand {
  command: string;
  args: string[];
  cwd?: string;
}

/** Wo liegt das Backend? Gepackt: resources/backend/songbridge-backend[.exe]; aus dem Quellcode: python -m songbridge. */
export function backendCommand(opts: { packaged: boolean; resourcesPath: string; repoRoot: string; platform: string }): BackendCommand {
  if (opts.packaged) {
    const exe = opts.platform === "win32" ? "songbridge-backend.exe" : "songbridge-backend";
    return { command: join(opts.resourcesPath, "backend", exe), args: [] };
  }
  const python = process.env.SONGBRIDGE_PYTHON || (opts.platform === "win32" ? "python" : "python3");
  return { command: python, args: ["-m", "songbridge"], cwd: opts.repoRoot };
}

type Spawn = (command: string, args: string[], options: SpawnOptions) => ChildProcess;

/**
 * Startet und überwacht den Python-Dienst.
 * Ereignis „status“ bei jeder Änderung. Stürzt der Dienst ab, wird er neu gestartet; nach zu vielen Abstürzen
 * kurz hintereinander bleibt er aus („failed“), bis jemand „Backend neu starten“ drückt.
 */
export class Backend extends EventEmitter {
  private child?: ChildProcess;
  private crashes: number[] = [];
  private stopping = false;
  private timers: NodeJS.Timeout[] = [];
  private tail: string[] = [];
  readonly token = randomBytes(24).toString("hex");
  status: BackendStatus;

  constructor(
    private readonly cmd: BackendCommand,
    private readonly logFile: string,
    private readonly spawnFn: Spawn = spawn,
    private readonly now: () => number = Date.now,
  ) {
    super();
    this.status = { state: "starting", logFile };
  }

  get baseUrl(): string | undefined {
    return this.status.port ? `http://127.0.0.1:${this.status.port}` : undefined;
  }

  start(): void {
    this.stopping = false;
    this.clearTimers();
    this.set({ state: this.status.state === "ready" ? "restarting" : "starting", port: undefined, slow: false });
    const args = [...this.cmd.args, "--desktop", "--port", "0", "--token", this.token, "--watch-stdin"];
    const child = this.spawnFn(this.cmd.command, args, {
      cwd: this.cmd.cwd,
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
      env: { ...process.env, PYTHONUNBUFFERED: "1", PYTHONIOENCODING: "utf-8" },
    });
    this.child = child;
    let buffer = "";
    child.stdout?.setEncoding("utf8");
    child.stdout?.on("data", (chunk: string) => {
      buffer += chunk;
      let nl: number;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, nl).trim();
        buffer = buffer.slice(nl + 1);
        this.remember(line);
        if (line.startsWith(READY_PREFIX) && this.child === child) this.onReady(line);
      }
    });
    child.stderr?.setEncoding("utf8");
    child.stderr?.on("data", (chunk: string) => chunk.split("\n").forEach((l) => l.trim() && this.remember(l)));
    child.on("error", (err) => {
      this.remember(`Start fehlgeschlagen: ${err.message}`);
      if (this.child === child) this.onExit(null);
    });
    child.on("exit", (code) => {
      if (this.child === child) this.onExit(code);
    });
    this.timers.push(
      setTimeout(() => this.status.state !== "ready" && this.set({ slow: true }), SLOW_AFTER_MS),
      setTimeout(() => {
        if (this.status.state !== "ready" && this.child === child) {
          this.remember("Der Dienst hat sich nicht rechtzeitig gemeldet.");
          child.kill();
        }
      }, START_TIMEOUT_MS),
    );
  }

  /** „Backend neu starten“ auf der Fehlerseite: Zählung zurücksetzen und frisch starten. */
  restart(): void {
    this.crashes = [];
    this.kill();
    this.start();
  }

  stop(): void {
    this.stopping = true;
    this.clearTimers();
    this.kill();
  }

  private kill(): void {
    const child = this.child;
    this.child = undefined;
    if (!child || child.exitCode !== null) return;
    child.stdin?.end(); // der Dienst beendet sich selbst, sobald stdin endet
    const force = setTimeout(() => child.kill("SIGKILL"), 3000);
    child.once("exit", () => clearTimeout(force));
  }

  private onReady(line: string): void {
    try {
      const { port } = JSON.parse(line.slice(READY_PREFIX.length)) as { port: number };
      this.clearTimers();
      this.set({ state: "ready", port, token: this.token, slow: false });
    } catch {
      this.remember(`Unverständliche Bereit-Meldung: ${line}`);
    }
  }

  private onExit(code: number | null): void {
    this.child = undefined;
    this.clearTimers();
    if (this.stopping) return;
    this.remember(`Dienst beendet (Code ${code ?? "–"}).`);
    const t = this.now();
    this.crashes = [...this.crashes.filter((c) => t - c < CRASH_WINDOW_MS), t];
    if (this.crashes.length > AUTO_RESTARTS) {
      this.set({ state: "failed", port: undefined, logTail: this.logTail() });
      return;
    }
    this.start();
  }

  private remember(line: string): void {
    this.tail = [...this.tail, line].slice(-40);
  }

  /** Ende der Logdatei und dazu, was der Prozess selbst ausgegeben hat (z. B. ein Absturz vor dem Logging). */
  private logTail(): string {
    let file = "";
    try {
      if (existsSync(this.logFile)) file = readFileSync(this.logFile, "utf8").trim().split("\n").slice(-20).join("\n");
    } catch {
      /* Protokoll nicht lesbar */
    }
    return [file, this.tail.join("\n")].filter(Boolean).join("\n…\n");
  }

  private set(patch: Partial<BackendStatus>): void {
    this.status = { ...this.status, ...patch };
    this.emit("status", this.status);
  }

  private clearTimers(): void {
    this.timers.forEach(clearTimeout);
    this.timers = [];
  }
}
