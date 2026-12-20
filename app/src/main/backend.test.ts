import { EventEmitter } from "node:events";
import { PassThrough } from "node:stream";
import type { ChildProcess } from "node:child_process";
import type { BackendStatus } from "../shared/types";
import { Backend, backendCommand, READY_PREFIX } from "./backend";

class FakeChild extends EventEmitter {
  stdin = new PassThrough();
  stdout = new PassThrough();
  stderr = new PassThrough();
  exitCode: number | null = null;
  args: string[] = [];
  kill = vi.fn(() => this.exit(null));
  ready(port: number) {
    this.stdout.write(`${READY_PREFIX}${JSON.stringify({ port })}\n`);
  }
  exit(code: number | null) {
    this.exitCode = code ?? 1;
    this.emit("exit", code);
  }
}

function setup() {
  const children: FakeChild[] = [];
  let now = 0;
  const backend = new Backend({ command: "py", args: ["-m", "songbridge"] }, "/nicht/da.log", ((_c: string, args: string[]) => {
    const c = new FakeChild();
    c.args = args;
    children.push(c);
    return c as unknown as ChildProcess;
  }) as never, () => now);
  const states: BackendStatus["state"][] = [];
  backend.on("status", (s: BackendStatus) => states.push(s.state));
  return { backend, children, states, tick: (ms: number) => (now += ms) };
}

const flush = () => new Promise((r) => setTimeout(r, 0));

describe("Backend", () => {
  it("startet mit Token und meldet den Port", async () => {
    const { backend, children } = setup();
    backend.start();
    expect(children[0].args).toEqual(expect.arrayContaining(["--desktop", "--port", "0", "--token", backend.token, "--watch-stdin"]));
    children[0].ready(51234);
    await flush();
    expect(backend.status.state).toBe("ready");
    expect(backend.baseUrl).toBe("http://127.0.0.1:51234");
  });

  it("startet nach einem Absturz neu, nach zu vielen Abstürzen Fehlerseite", async () => {
    const { backend, children, tick } = setup();
    backend.start();
    children[0].ready(1);
    await flush();
    children[0].exit(1);
    expect(children).toHaveLength(2);
    tick(1000);
    children[1].exit(1);
    expect(children).toHaveLength(3);
    tick(1000);
    children[2].exit(1);
    expect(children).toHaveLength(3);
    expect(backend.status.state).toBe("failed");
    expect(backend.status.logTail).toContain("Dienst beendet");
    backend.restart(); // Knopf „Backend neu starten“
    expect(children).toHaveLength(4);
    expect(backend.status.state).toBe("starting");
  });

  it("vereinzelte Abstürze mit Abstand führen nie zur Fehlerseite", () => {
    const { backend, children, tick } = setup();
    backend.start();
    for (let i = 0; i < 5; i++) {
      tick(61_000);
      children[children.length - 1].exit(1);
    }
    expect(backend.status.state).not.toBe("failed");
  });

  it("beim Beenden wird stdin geschlossen und nicht neu gestartet", () => {
    const { backend, children } = setup();
    backend.start();
    const ended = vi.fn();
    children[0].stdin.on("finish", ended);
    backend.stop();
    children[0].exit(0);
    return flush().then(() => {
      expect(ended).toHaveBeenCalled();
      expect(children).toHaveLength(1);
    });
  });
});

describe("backendCommand", () => {
  it("gepackt: Programm im resources-Ordner", () => {
    expect(backendCommand({ packaged: true, resourcesPath: "/r", repoRoot: "/repo", platform: "win32" }).command)
      .toMatch(/backend[\\/]songbridge-backend\.exe$/);
  });
  it("Quellcode: python -m songbridge im Repo", () => {
    const c = backendCommand({ packaged: false, resourcesPath: "/r", repoRoot: "/repo", platform: "darwin" });
    expect(c.args).toEqual(["-m", "songbridge"]);
    expect(c.cwd).toBe("/repo");
  });
});
