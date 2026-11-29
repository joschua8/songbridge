# SongBridge – Code-Review (Phase 6)

Stand: 29.11.2026 · Geprüft: `git diff 70232a1..96dec02` (ohne erzeugte `*_pb2`-Dateien und Fixture-Inhalte)
gegen `docs/architecture.md`, `docs/requirements.md`, `docs/design-spec.md`, `docs/ux-flows.md`.

Geprüft durch Lesen des Codes und kleine Skripte. `ruff check .`, `mypy` und `python -m pytest` sind lokal grün
(Linux, Python 3.13). Windows/macOS konnten nicht ausgeführt werden; die Windows-Befunde unten beruhen auf dem
bekannten Verhalten von Windows (laufende `.exe` gesperrt, `os.replace` auf eine geöffnete Datei).

## Gesamteinschätzung

Die Arbeit ist sorgfältig und hält sich eng an die Architektur. Die neuen Funktionen liegen in eigenen,
strikt typisierten Modulen, `app.py` hat nur dünne Endpunkte, und der Export ist bei unveränderten
Einstellungen byte-gleich (Golden-Master). Die Allowlist im Bundle, die strikte Validierung, die
Revisionsprüfung (409) mit pausiertem Autosave, der Host/Origin-Schutz, die Prüfung der Backup-Namen und
der Proxy-freie MCP-Client sind gut gelöst. **Kritische Befunde gibt es keine.**

Vor dem Merge auf `master` sollten **H1** (Windows: Update und laufender MCP-Prozess) und die
mittleren Befunde **M1–M4** behoben oder bewusst angenommen werden. M1 ändert bestehende Exporte, M4 kann
den Start verhindern.

---

## Hoch

### H1 – Windows: Ein laufender MCP-Prozess blockiert Auto-Update und verzögert jeden Start um 5 s
`songbridge/updater.py:175-180` und `songbridge/updater.py:192-203` (nicht geändert, aber erst durch `--mcp`
problematisch), `packaging/main.py`

**Beschreibung:** Claude Desktop startet `SongBridge.exe --mcp` und lässt den Prozess oft tagelang laufen.
Beim Update benennt die Oberfläche die laufende `SongBridge.exe` in `SongBridge.exe.old` um. Danach läuft der
MCP-Prozess (genauer: der PyInstaller-Bootloader) aus `SongBridge.exe.old`. Unter Windows kann diese Datei
nicht gelöscht werden, solange das Programm läuft.
- `cleanup_old()` versucht bei **jedem** Start zehnmal mit je 0,5 s Pause, `.old` zu löschen. Das verzögert
  den Start um etwa 5 s, und zwar jedes Mal, solange Claude offen ist.
- Beim **nächsten** Update scheitert `old.unlink()` mit `PermissionError`. Das Ergebnis ist
  „Programmdatei nicht ersetzbar …“, und das Auto-Update funktioniert nicht mehr, bis Claude beendet wird.

**Szenario:** Sonntag 9:00 Uhr. Claude Desktop ist seit Mittwoch offen. Seitdem gab es zwei Releases.
SongBridge braucht beim Start sichtbar länger, und das Update von gestern Abend wird nicht installiert.
Der Fehlertext nennt einen schreibgeschützten Ordner, was den Nutzer auf eine falsche Spur bringt.

**Vorschlag:** Lässt sich `.old` nicht löschen, die Datei unter einem eindeutigen Namen beiseitelegen, z. B.
`SongBridge.exe.old-<Zeitstempel>`, statt abzubrechen. In `cleanup_old()` alle `*.old*` einmal ohne
Warteschleife löschen und Fehler still übergehen (die Warteschleife ist nur direkt nach `--after-update`
sinnvoll). Den Fall in T35 (manueller Test) aufnehmen. Weniger Aufwand: In der ANLEITUNG darauf hinweisen,
Claude vor dem Update zu beenden. Das ist aber fehleranfällig.

---

## Mittel

### M1 – Regression im Export: Konturstärke 0,5 pt wird jetzt 1 pt
`songbridge/propresenter/export.py:216-218`

**Beschreibung:** Die Klemmung von `outline_width` wurde von `0.5…20` auf `1…20` geändert, damit die eigene
Sicherung importierbar bleibt. Bisher wurde ein gespeicherter Wert `0.5` (oder `0`) zu `0.5` geklemmt und so
exportiert. Jetzt wird er still zu `1`. Die Oberfläche bietet weiterhin `min: 0.5, step: 0.5` an
(`web/index.html:1448`). AK-0.4 verlangt, dass sich bestehende Funktionen nicht ändern. Die Golden-Tests
decken nur den Standardwert 3 ab.

**Szenario:** Eine Gemeinde hat eine dünne Kontur von 0,5 pt eingestellt. Nach dem Auto-Update ist die Kontur
auf allen neu exportierten Liedern doppelt so dick.

**Vorschlag:** Die alte Klemmung (`0.5`) beibehalten und im Feldregister `outline_width` als `float` mit
`minimum=0.5` führen. Ein gespeicherter Wert `0.5` muss dann gültig sein. Den Rundungsfall (`_coerce` rundet
int-Standardwerte) im Register so abbilden, wie der Lader ihn wirklich speichert. Alternativ die
Rundungsregel erhalten und nur `0.5` als Sonderfall zulassen. Dazu ein Regressionstest mit `outline_width: 0.5`.

### M2 – Import unter Windows: eigener Schreibpfad ohne Wiederholung bei `PermissionError`, Rücksicherung kann scheitern
`songbridge/config_bundle.py:690-721` (`_write_temp`), `:818-834` (`_restore`), `:837-867` (`_write_all`)

**Beschreibung:** `config_bundle` dupliziert die Logik aus `fileio._write`, ruft aber `os.replace` **direkt**
auf. Es fehlen die Wiederholungen bei `PermissionError` (Commit 96dec02 hat sie gerade für Windows eingeführt)
und die Sperren pro Datei aus `fileio._lock_for`. Unter Windows schlägt `os.replace` fehl, solange ein anderer
Thread die Zieldatei gerade liest. Das passiert z. B. bei `GET /api/export/settings` beim Fokuswechsel, bei
`GET /api/playlist/library` oder beim Export. `_restore` hat dasselbe Problem. Scheitert die Rücksicherung,
bleibt ein **halber Stand** zurück.

**Szenario:** Ein Nutzer importiert unter Windows eine Sicherung. Gleichzeitig lädt ein zweites Browserfenster
die Bibliothek. `os.replace(playlist_settings.json)` schlägt fehl, und der Import wird zurückgerollt. Im
ungünstigen Fall scheitert auch `_restore` für die schon ersetzte `export_settings.json`. Die Oberfläche
meldet trotzdem „es wurde nichts verändert“ (siehe N4).

**Vorschlag:** In `fileio` eine Funktion `write_temp_json(path, data, …) -> Path` und eine Funktion
`replace(tmp, path)` (mit Wiederholung und Sperre pro Datei) öffentlich machen. `config_bundle` soll beide
nutzen, auch `_restore`. Das entfernt zugleich die Duplikation.

### M3 – Über MCP lassen sich ChurchTools-Adresse und -Benutzer doch ändern (Umgehung von E8)
`songbridge/mcp/tools.py:699-715` (`import_config_apply`), `songbridge/app.py` (`config_bundle_apply`)

**Beschreibung:** E8 legt fest, dass `general.ct_url` und `ct_user` über Claude nur lesbar sind.
`update_settings` hält das ein. `import_config_apply` übernimmt aber ohne `sections`-Angabe **alle** Bereiche,
also auch `churchtools`. Der Endpunkt unterscheidet die Quelle nicht.

**Szenario:** Claude erhält eine präparierte oder falsche „Sicherung“, etwa als Anhang oder aus einem
fremden Ordner, mit `ct_url: "https://churchtools.example-phish.org"`. Nach einem beiläufigen „ja, übernimm“
im Chat ist die ChurchTools-Adresse umgestellt. Der Nutzer meldet sich danach in SongBridge an, und sein
Passwort geht an den fremden Server. Ein gespeichertes Passwort ist an die alte Adresse gebunden. Deshalb
fragt die App neu, und der Nutzer tippt das Passwort ein.

**Vorschlag:** In `config_bundle_apply` bei `_client_source() == "mcp"` den Bereich `churchtools` ablehnen oder
herausfiltern, mit dem Hinweis „ChurchTools-Zugang bitte in SongBridge selbst importieren“. Das MCP-Werkzeug
sollte `churchtools` auch aus dem `enum` von `sections` entfernen.

### M4 – Start kann an `runtime.json` scheitern
`songbridge/app.py:1692` (`write_runtime_file(args.port)`)

**Beschreibung:** Das Schreiben der Port-Datei für den MCP-Server ist nicht abgesichert. Jeder `OSError`
beendet `main()`, bevor der Server läuft. Mögliche Ursachen sind ein nicht beschreibbarer Datenordner, ein
Virenscanner unter Windows, der `runtime.json` sperrt, ein `PermissionError` nach allen Wiederholungen oder
eine volle Platte. `runtime.json` ist nur eine Komfortfunktion für Claude. Der Client fällt ohnehin auf
`127.0.0.1:5005` zurück.

**Szenario:** Ein Virenscanner unter Windows hält `runtime.json` beim Start kurz offen. SongBridge bricht mit
einem Traceback im Konsolenfenster ab, kurz vor dem Gottesdienst.

**Vorschlag:** `try: write_runtime_file(...) except OSError as exc: print(f"Hinweis: runtime.json …: {exc}")`.
Dazu ein Test, der das Schreiben scheitern lässt und prüft, dass `main()` weiterläuft.

---

## Niedrig

### N1 – `save_app_settings` läuft außerhalb der Bereichssperre: Wettlauf mit dem Import
`songbridge/app.py:718, 742, 763, 1548`; `songbridge/config_bundle.py:801`

**Beschreibung:** Anmelden, Abmelden, `PUT /api/settings` und der Auto-Update-Schalter lesen, ändern und
schreiben `app_settings.json`, ohne `settings_store._LOCK` zu halten. `config_bundle.apply` liest
`load_app_settings()` unter der Sperre und schreibt später.

**Szenario:** Ein ChurchTools-Login, der `ct_token` speichert, läuft parallel zu einem Import. Der Import
schreibt den vorher gelesenen Stand ohne den neuen Token, und der Nutzer ist beim nächsten Start abgemeldet.
Umgekehrt kann der Login den importierten Benutzer überschreiben.

**Vorschlag:** `save_app_settings` intern unter `settings_store._LOCK` ausführen (oder unter einer
gemeinsamen Sperre in `app_settings`). Lesen und Schreiben gehören in denselben kritischen Abschnitt.

### N2 – Toter Code `fileio.read_json_dict`; die Wiederholung beim Lesen ist nirgends aktiv
`songbridge/fileio.py:129-146` (Docstring `:7-10`)

**Beschreibung:** Laut Docstring wiederholen Leser einen `PermissionError` kurz. `read_json_dict` wird aber
nirgends benutzt. `load_style`, `load_settings`, `load_app_settings` und `load_aliases` liefern bei jedem
`OSError` still die **Standardwerte**. `apply_field_changes` arbeitet nach dem Muster read_all → ändern →
ganzen Bereich schreiben. Liefert das Lesen einmal Standardwerte (Windows-Sperre, kaputte Datei), schreibt
eine einzelne Claude-Änderung die ganze Formatierung auf Standard plus dieses eine Feld. Das Protokoll kennt
nur `before`/`after` des einen Feldes, Rückgängig stellt also nichts wieder her. Im eigenen Prozess sind die
Schreiber über `_LOCK` serialisiert, deshalb ist das Risiko gering.

**Vorschlag:** Entweder die Lader auf `read_json_dict` umstellen, mit unveränderter Toleranz (Tests aus
T08), oder die Funktion und den Docstring entfernen. Zusätzlich in `_write_and_log` abbrechen, wenn eine
Datei existiert, aber nicht lesbar ist, statt Standardwerte zu schreiben.

### N3 – Das Aufräumen alter Sicherungen läuft vor dem eigentlichen Schreiben
`songbridge/config_bundle.py:746` (`_prune_backups()` in `write_backup`), `:908-911`

**Beschreibung:** `write_backup` räumt sofort auf die letzten 30 Sicherungen auf, also noch **bevor**
`_write_all` gelaufen ist. Stellt der Nutzer die älteste Sicherung wieder her, wird sie gelöscht. Scheitert
danach das Schreiben, ist sie weg, obwohl nichts übernommen wurde.

**Vorschlag:** `_prune_backups()` erst nach einem erfolgreichen `_write_all` in `apply` aufrufen.

### N4 – Falsche Fehlermeldung, wenn die Rücksicherung scheitert
`songbridge/web/index.html:3367`

**Beschreibung:** Bei jedem Fehler außer 409 zeigt die Oberfläche „Import abgebrochen – es wurde nichts
verändert“ und hängt `data.error` in Klammern an. Bei `write_failed` mit nicht zurückgesetzter Datei sagt der
Server aber ausdrücklich „… ließ sich nicht zurücksetzen. Bitte die letzte Sicherung wiederherstellen.“ Die
beiden Aussagen widersprechen sich.

**Vorschlag:** Bei `code === "write_failed"` oder Status 500 nur den Servertext zeigen und auf die neue
Sicherung (`backup`) unter „Letzte Sicherungen“ verweisen.

### N5 – Eigene Sicherung kann an Steuerzeichen scheitern (alles oder nichts)
`songbridge/settings_schema.py` (`_check_text`), `songbridge/propresenter/playlist.py:104-126` (`from_dict`)

**Beschreibung:** Der tolerante Lader übernimmt Pfade und Bibliotheksnamen mit Tab oder Zeilenumbruch, die
strikte Prüfung lehnt sie ab. Per Skript nachgeprüft: `silence_dir = "C:\\x\ty"` oder
`library_order = ["a\nb"]` → Export möglich, Import der **eigenen** Datei wird komplett abgelehnt.
In der Praxis ist das selten, etwa wenn ein Pfad aus Excel/Word mit Tab eingefügt wurde.

**Vorschlag:** `from_dict` für Pfade und Listen um das Entfernen von Steuerzeichen ergänzen (ändert nur
ungültige Werte), oder beim Bauen des Bundles dieselbe Normalisierung anwenden. Dazu ein Eigenschaftstest:
Für jeden Stand, den der Lader akzeptiert, muss `load_bundle(build_bundle(read_state()))` gelingen.

### N6 – Duplikat-Zuordnungen namens „Token“ oder „Passwort“ werden beim Import verworfen
`songbridge/config_bundle.py:398-401`

**Beschreibung:** In `aliases` wird jeder Schlüssel, der kleingeschrieben `token`, `password`, `passwort`
oder `ct_token` lautet, als Anmeldedaten verworfen. Die Schlüssel sind aber Präsentationsnamen.

**Vorschlag:** Bei `aliases` die Prüfung auf Anmeldedaten weglassen. Sie enthalten per Konstruktion nur
Präsentationsnamen.

---

## Hinweise

- **`changedBy: "import"` wird nie geliefert** (`app.py` `_changed_by`). Importe und Wiederherstellungen
  stehen nicht im Änderungsprotokoll. Die Fokusprüfung der Oberfläche (`checkExternalChanges`) bemerkt einen
  Import über Claude deshalb erst beim nächsten Speichern (409). Inhaltlich bleibt alles sicher, nur der
  Hinweistext ist allgemeiner als in architecture.md 4.3 beschrieben. Vorschlag: Je Import einen
  Protokolleintrag `source: "import"` ohne Feldliste anlegen.
- **Rückgängig über MCP prüft `readonly` nicht** (`settings_store.undo`). Heute schreibt niemand
  `general.ct_url` über das Protokoll, deshalb ist das nur theoretisch. Zur Sicherheit dieselbe Prüfung wie in
  `apply_field_changes`.
- **Schlüsselbund bei jedem `get_settings`:** `GET /api/settings/schema` ruft `credentials.load_password` auf.
  Unter macOS kann das nach einem Update (neue, unsignierte Binärdatei) einen Freigabedialog des
  Schlüsselbunds auslösen, und zwar auf Claudes Anfrage hin. Für `passwordSaved` würde ein günstigerer
  Nachweis reichen, oder ein Zwischenspeicher pro Prozess.
- **Doppelte Felder `warnings` und `pathWarnings`** in der Vorschau (`app.py` `_bundle_preview`). Eines davon
  entfernen; die Architektur nennt `warnings`.
- **macOS App Translocation:** Startet SongBridge aus „Downloads“ ohne Verschieben, zeigt `sys.executable` auf
  einen zufälligen, nur lesbaren Pfad. Der Eintrag aus „Claude (MCP)“ funktioniert dann nach einem Neustart
  nicht mehr. Einen Hinweis in der Karte oder der ANLEITUNG anbringen.
- **architecture.md §8 / E2** beschreiben T34 („kein Auto-Update am Sonntag“) noch als geplant. Joschua hat
  es abgelehnt, und der Code enthält es zu Recht nicht. Den Abschnitt als „entfallen“ markieren, damit
  niemand es nachrüstet.
- **Abweichung (unkritisch):** Der MCP-Client nutzt `urllib` statt `requests` (architecture.md 7.3). Das ist
  begründet (keine Proxys, weniger Importe) und sollte nur in der Architektur nachgetragen werden.
- **CSRF-Rest (E6 akzeptiert):** Ohne `Origin` und ohne `Referer` gehen schreibende Anfragen durch. Das betrifft
  sehr alte Browser bei Formular-POSTs. Mit E6 vereinbar, hier nur zur Kenntnis.
