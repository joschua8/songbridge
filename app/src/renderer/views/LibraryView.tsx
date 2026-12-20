// Bibliothek: alle Lieder der Liederdatenbank, Suche über Titel, Autor und Liedtext, Detail mit Aktionen.
import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, StatusBadge, Tabs } from "../../design-system/components";
import { ConfirmButton, Dialog, EmptyState, Notice, useToast } from "../../ui";
import { saveResponse, songPath } from "../api/client";
import { KEYS, useApi, useSongs, type ListMissing, type ListSong } from "../api/hooks";
import { collator } from "../../i18n";
import { Page } from "../Shell";
import { useApp, type LibFilter } from "../store";
import { errText, Highlight, Sections, SongBadge } from "./common";

export function LibraryView() {
  const { t } = useTranslation();
  const app = useApp();
  const { songs, missing, loaded, error } = useSongs();
  const [q, setQ] = useState("");
  const filter = app.libFilter;
  const query = q.trim().toLowerCase();

  const items = useMemo(() => {
    let list: (ListSong | ListMissing)[];
    if (filter === "missing") list = missing;
    else if (filter === "manual") list = songs.filter((s) => s.manual);
    else if (filter === "ct") list = songs.filter((s) => !s.manual);
    else list = [...songs, ...missing.filter((m) => !m.covered)];
    if (query) list = list.filter((s) => query.split(/\s+/).every((w) => s.hay.includes(w)));
    const c = collator();
    return [...list].sort((a, b) => c.compare(a.title, b.title));
  }, [songs, missing, filter, query]);

  const manual = songs.filter((s) => s.manual).length;
  const open = missing.filter((m) => !m.covered).length;
  const filtered = Boolean(query) || filter !== "all";
  const selected = app.selectedSong;

  return (
    <Page fill title={t("library.title")} lead={t("library.lead")}
      actions={<Button variant="secondary" icon="plus" onClick={() => app.go("upload")}>{t("library.newSong")}</Button>}>
      <div className="split">
        <div className="panel">
          <div className="panel-head">
            <input className="sb-input" type="search" value={q} placeholder={t("library.search")} aria-label={t("library.search")}
              onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && items[0]) app.showSong(items[0].id); }} />
            <Tabs<LibFilter> label={t("library.filter")} value={filter} onChange={app.setLibFilter}
              items={[{ id: "all", label: t("library.f.all") }, { id: "ct", label: "ChurchTools" }, { id: "manual", label: t("library.f.manual") }, { id: "missing", label: t("library.f.missing") }]} />
          </div>
          <div className="panel-body">
            {error ? <div className="panel-pad"><Notice kind="error">{errText(error)}</Notice></div> : (
              <ul className="list">
                {items.map((s) => {
                  const hit = s.kind === "song" ? snippet(s, query) : "";
                  return (
                    <li key={s.id}>
                      <button type="button" className="list-item" aria-current={s.id === selected} onClick={() => app.showSong(s.id)}>
                        <span className="grow">
                          <span className="item-title"><span>{s.title}</span>
                            {s.kind === "missing"
                              ? s.covered ? <StatusBadge status="synced">{t("library.covered")}</StatusBadge> : <StatusBadge status="missing">{t("library.noSng")}</StatusBadge>
                              : <SongBadge song={s} />}
                          </span>
                          {s.author && <span className="item-meta">{s.author}</span>}
                          {hit && <span className="item-hit">„<Highlight text={hit} query={q} />“</span>}
                        </span>
                      </button>
                    </li>
                  );
                })}
                {loaded && !items.length && <li className="list-empty">{t("common.noHits")}</li>}
              </ul>
            )}
          </div>
          <div className="list-foot">
            {t("library.count", { count: songs.length, manual, open })}{filtered ? ` · ${t("common.shown", { count: items.length })}` : ""}
          </div>
        </div>
        <div className="panel">
          <SongDetail id={selected} query={q} />
        </div>
      </div>
    </Page>
  );
}

function snippet(s: ListSong, q: string): string {
  if (!q || s.title.toLowerCase().includes(q) || s.author.toLowerCase().includes(q)) return "";
  for (const sec of s.sections) for (const line of sec.lines) if (line.toLowerCase().includes(q)) return line;
  return "";
}

function SongDetail({ id, query }: { id: string | null; query: string }) {
  const { t } = useTranslation();
  const app = useApp();
  const api = useApi();
  const qc = useQueryClient();
  const toast = useToast();
  const { songs, missing } = useSongs();
  const [json, setJson] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  const m = missing.find((x) => x.id === id);
  if (m) {
    return (
      <div className="detail">
        <h2>{m.title}</h2>
        <div className="meta-lines">
          {m.author && <div>{m.author}</div>}
          {m.category && <div>{t("library.category", { category: m.category })}</div>}
        </div>
        <Notice kind={m.covered ? "ok" : "warn"}>{m.covered ? t("library.missingCovered") : t("library.missingOpen")}</Notice>
        <div className="row">
          {!m.covered && <Button variant="primary" icon="upload" onClick={() => app.go("upload")}>{t("library.uploadSongSelect")}</Button>}
          {!m.covered && <Button icon="text" onClick={() => app.startFreetext({ title: m.title, author: m.author })}>{t("library.asFreetext")}</Button>}
          {m.link && <a className="sb-btn sb-btn-quiet" href={m.link} target="_blank" rel="noopener noreferrer">{t("library.openInCt")}</a>}
        </div>
      </div>
    );
  }
  const s = songs.find((x) => x.id === id);
  if (!s) return <EmptyState icon="music" title={id ? t("library.deleted") : t("library.pick")} />;

  const run = async (what: () => Promise<void>) => {
    setMsg(null);
    try { await what(); } catch (err) { setMsg({ kind: "error", text: errText(err) }); }
  };
  return (
    <div className="detail">
      <h2>{s.title} <SongBadge song={s} /></h2>
      <div className="meta-lines">
        {s.author && <div>{s.author}</div>}
        {s.ccli && <div>CCLI {s.ccli}</div>}
        {s.copyright && <div>© {s.copyright}</div>}
        <div className="caption">{t("library.fileInfo", { id: s.id, name: s.exportName })}</div>
      </div>
      <div className="row">
        <Button variant="primary" icon="edit" onClick={() => app.editSong(s.id)}>{t("library.edit")}</Button>
        <Button icon="slides" onClick={() => app.previewSong(s.id)}>{t("library.preview")}</Button>
        <Button icon="download" onClick={() => run(async () => {
          const res = await api.file(`/api/export/pro/${songPath(s.id)}`);
          const { name } = await saveResponse(res, `${s.exportName}.pro`);
          toast("ok", t("common.downloaded", { name }));
        })}>{t("library.downloadPro")}</Button>
        <Button variant="quiet" onClick={() => run(async () => {
          const res = await api.file(`/api/export/json/${songPath(s.id)}`);
          setJson(JSON.stringify(await res.json(), null, 2));
        })}>{t("library.viewJson")}</Button>
        {s.hasOriginal && (
          <ConfirmButton variant="quiet" title={t("library.restoreHint")} confirm={t("library.restoreConfirm")}
            onConfirm={() => run(async () => {
              await api.json(`/api/songs/${songPath(s.id)}/restore`, { method: "POST" });
              await qc.invalidateQueries({ queryKey: KEYS.songs });
              app.bumpSync();
              toast("ok", t("library.restored"));
            })}>{t("library.restore")}</ConfirmButton>
        )}
        {s.manual && (
          <ConfirmButton variant="danger" icon="trash" confirm={t("library.deleteConfirm")}
            onConfirm={() => run(async () => {
              await api.json(`/api/songs/${songPath(s.id)}`, { method: "DELETE" });
              await qc.invalidateQueries({ queryKey: KEYS.songs });
              app.bumpSync();
              toast("ok", t("library.deletedToast", { title: s.title }));
            })}>{t("common.delete")}</ConfirmButton>
        )}
      </div>
      {msg && <Notice kind={msg.kind}>{msg.text}</Notice>}
      <Sections sections={s.sections} langCount={s.langCount} query={query} />
      <Dialog wide open={json !== null} onClose={() => setJson(null)} title={`${s.exportName}.json`} closeLabel={t("common.close")}>
        <pre className="log">{json}</pre>
      </Dialog>
    </div>
  );
}
