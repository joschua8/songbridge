// Nachgebautes ChurchTools: nur die Endpunkte, die SongBridge benutzt. Läuft auf 127.0.0.1, nie gegen echte Daten.
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";

export interface FakeSong { id: number; name: string; sng?: string }

export const LOGIN = { username: "erika", password: "geheim" };

export async function startChurchTools(songs: FakeSong[]) {
  const requests: string[] = [];
  const server = createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://x");
    requests.push(`${req.method} ${url.pathname}`);
    const json = (status: number, body: unknown) => {
      res.writeHead(status, { "Content-Type": "application/json" });
      res.end(JSON.stringify(body));
    };
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
      const loggedIn = (req.headers.cookie ?? "").includes("ct=ok");
      if (url.pathname === "/api/login" && req.method === "POST") {
        const { username, password } = JSON.parse(body) as typeof LOGIN;
        if (username !== LOGIN.username || password !== LOGIN.password) return json(400, { message: "Falsches Passwort" });
        res.setHeader("Set-Cookie", "ct=ok; Path=/");
        return json(200, { data: { status: "success", personId: 7 } });
      }
      if (!loggedIn) return json(401, { message: "Nicht angemeldet" });
      if (url.pathname === "/api/whoami") return json(200, { data: { id: 7, firstName: "Erika", lastName: "Beispiel" } });
      if (url.pathname === "/api/events") return json(200, { data: [], meta: { pagination: { lastPage: 1 } } });
      if (url.pathname === "/api/songs") {
        return json(200, {
          data: songs.map((s) => ({
            id: s.id, name: s.name, category: { name: "Lieder" }, author: "",
            arrangements: [{
              id: s.id * 10, name: "Standard-Arrangement", isDefault: true,
              files: s.sng === undefined ? [] : [{ id: s.id * 100, name: `${s.name}.sng`, fileUrl: `http://${req.headers.host}/files/${s.id}` }],
            }],
          })),
          meta: { pagination: { lastPage: 1 } },
        });
      }
      const song = songs.find((s) => url.pathname === `/files/${s.id}`);
      if (song?.sng === undefined) return json(404, { message: "Nicht gefunden" });
      res.end("\ufeff" + song.sng);
    });
  });
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  return {
    url: `http://127.0.0.1:${(server.address() as AddressInfo).port}`,
    requests,
    close: () => new Promise<void>((r) => { server.closeAllConnections(); server.close(() => r()); }),
  };
}
