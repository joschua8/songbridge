# SongBridge – Programm starten

*English version: [GUIDE.md](GUIDE.md)*

SongBridge ist ein einzelnes Programm, eine Python-Installation braucht es nicht.
Nach dem Start öffnet sich der Browser mit der Oberfläche (http://127.0.0.1:5005).
Das Terminal-Fenster dabei offen lassen; wenn man es schließt, wird das Programm beendet.

## macOS

1. ZIP entpacken, die Datei `SongBridge` z. B. in den Ordner „Programme“ legen.
2. Beim **ersten Start** mit **Rechtsklick → Öffnen** starten und „Öffnen“ bestätigen
   (das Programm ist nicht bei Apple signiert, deshalb fragt macOS nach).
   Falls macOS das Öffnen trotzdem verweigert: Systemeinstellungen → Datenschutz & Sicherheit →
   „Dennoch öffnen“. Oder im Terminal einmalig:
   `xattr -d com.apple.quarantine /Pfad/zu/SongBridge`
3. Danach reicht ein Doppelklick.

Fertige Programmversionen gibt es nur für Macs mit **Apple Silicon** (ab Ende 2020, M1/M2/M3/M4).
Unter Apple-Menü → „Über diesen Mac“ steht, welcher Chip verbaut ist. Für Macs mit Intel-Prozessor werden
keine neuen Versionen mehr gebaut.

## Windows

1. ZIP entpacken, `SongBridge.exe` doppelklicken.
2. Falls „Der Computer wurde durch Windows geschützt“ erscheint: „Weitere Informationen“ →
   „Trotzdem ausführen“.

## Updates

Das Programm aktualisiert sich selbst: Beim Start schaut es auf GitHub nach einer neueren Version,
lädt sie, ersetzt die Programmdatei und startet neu. Läuft es länger, erscheint oben ein Hinweis
„Neue Version verfügbar – Jetzt aktualisieren“. Abschalten und von Hand prüfen unter
**Einstellungen → Programm-Updates**. Die Programmdatei muss dafür in einem Ordner liegen, in den
du schreiben darfst (z. B. Desktop, Downloads, Programme).

## Wo liegen meine Daten?

Im Ordner **SongBridge** in deinem Benutzerordner
(macOS: `/Users/<Name>/SongBridge`, Windows: `C:\Users\<Name>\SongBridge`).
Gibt es von früher schon einen Ordner **Liedbruecke** oder **Liederverwaltung**, wird dieser weiter benutzt.

- `songs/` – die Liederdatenbank (.sng-Dateien)
- `app_settings.json`, `playlist_settings.json`, `export_settings.json` – Einstellungen
- `backup/` – Sicherungen überschriebener ProPresenter-Dateien und ersetzter Lieder
  (unter `backup/einstellungen/` die automatischen Sicherungen der Einstellungen)

Zum Umziehen auf einen anderen Rechner einfach diesen Ordner mitkopieren.
Ein anderer Ort lässt sich über die Umgebungsvariable `SONGBRIDGE_DATA` einstellen.

Die ProPresenter-Bibliothek, den Ordner mit den Stille-Bildern und die ChurchTools-Anmeldung
stellst du in der Oberfläche unter **Einstellungen** ein.

Mit dem Häkchen **„Passwort speichern“** beim Anmelden merkt sich SongBridge das ChurchTools-Passwort im
Schlüsselbund des Computers (macOS-Schlüsselbund bzw. Windows-Anmeldeinformationsverwaltung) und meldet sich
bei jedem Start – auch nach einem Neustart des Computers – automatisch an. Unter Einstellungen lässt sich die
gespeicherte Anmeldung wieder löschen. Ist bei ChurchTools die Zwei-Faktor-Anmeldung aktiv, geht das automatische
Anmelden nur mit einem gespeicherten Login-Token.

## Einstellungen sichern und wiederherstellen

Unter **Einstellungen → Sicherung & Wiederherstellung** sicherst du alle Einstellungen in einer einzigen Datei –
z. B. vor einer Neuinstallation, für einen neuen Rechner oder einfach für den Notfall.

**Sichern:** Auf **Einstellungen exportieren** klicken. Der Browser lädt eine Datei
`SongBridge-Einstellungen-JJJJ-MM-TT.json` herunter (meist in den Ordner „Downloads“). Leg sie an einen sicheren
Ort, z. B. auf einen USB-Stick oder in einen Cloud-Ordner.

- **Enthalten:** Formatierung (auch die Titelfolie), Playlist & Makro-Regeln, ProPresenter-Ordner,
  ChurchTools-Adresse und Benutzer, Auto-Update, Duplikat-Zuordnungen.
- **Nicht enthalten:** Passwörter, Login-Tokens, Lieder. Nach dem Import meldest du dich bei ChurchTools neu an.
  Die Lieder liegen im Ordner `songs/` – den bei Bedarf einfach mitkopieren (oder in ChurchTools den
  Lieder-Import neu laufen lassen).

**Wiederherstellen aus einer Datei:** Auf **Einstellungen importieren …** klicken und die Datei auswählen.
SongBridge prüft sie zuerst und zeigt im Fenster „Einstellungen importieren?“, was sich ändern würde – je Bereich
„ändert sich“, „gleich“ oder „nicht in Datei“. Mit den Häkchen wählst du, welche Bereiche übernommen werden.
Bis du auf **Importieren** klickst, wird nichts verändert; **Abbrechen** lässt alles, wie es ist. Ist die Datei
kaputt oder keine Einstellungsdatei, erscheint eine Fehlermeldung und es wird ebenfalls nichts verändert.

**Automatische Sicherungen:** Vor jedem Import (und vor jedem Wiederherstellen) legt SongBridge den bisherigen
Stand automatisch im Datenordner unter `backup/einstellungen/` ab. Die Liste dazu findest du in der Karte unter
**Letzte Sicherungen**. Bei einer Sicherung auf **Wiederherstellen** klicken, dann noch einmal auf
„Wirklich wiederherstellen? Nochmal klicken“ – es öffnet sich dasselbe Vorschau-Fenster
(„Sicherung wiederherstellen?“). So kannst du einen Import jederzeit rückgängig machen. Die letzten 30 Sicherungen
werden aufbewahrt.

**Umzug auf einen neuen Rechner:** Die Ordner von ProPresenter (Bibliothek, Stille-Bilder, Makro-Datei) heißen auf
dem neuen Rechner oft anders. Gibt es einen Pfad aus der Datei dort nicht, zeigt SongBridge den Hinweis „… gibt es auf
diesem Rechner nicht – SongBridge sucht automatisch“. Mit **Pfad leeren** lässt du SongBridge den Ordner selbst
suchen, mit **Zu ProPresenter ▸** springst du zum Feld und trägst den richtigen Ordner ein. Betroffene Felder sind
mit „fehlt“ markiert.

## Lieder ohne ChurchTools hinzufügen

Unter **Lieder → Hochladen** Dateien aus CCLI SongSelect (`.usr` oder `.txt`) oder SongBeamer-Dateien
(`.sng`) hineinziehen. Gibt es ein Lied mit gleichem Titel schon, fragt SongBridge nach: ersetzen
(das alte Lied wird in `backup/ersetzt/` gesichert), als Kopie speichern oder überspringen.

Ohne Datei geht es über **Lieder → Freitext**: Titel und Liedtext eintragen. Wichtig für die richtige
Aufteilung: Leerzeile zwischen den Abschnitten, der Name des Abschnitts (`Strophe 1`, `Refrain`,
`Bridge` …) allein in der ersten Zeile, Wiederholungen nur als Name (z. B. `Refrain`) statt den Text
noch einmal zu tippen. Eine Zeile nur mit `--` beginnt innerhalb eines Abschnitts eine neue Folie.

**Zweisprachige Lieder:** In jedem Abschnitt abwechselnd eine Zeile Original und darunter ihre Übersetzung schreiben
und das Häkchen **„Zweisprachig (Zeilen abwechselnd: Original / Übersetzung)“** setzen. Erkennt SongBridge, dass
sich deutsche und englische Zeilen abwechseln, setzt es das Häkchen selbst und zeigt einen Hinweis; die
Übersetzungszeilen erscheinen in der Vorschau kursiv, damit du die Zuordnung prüfen kannst. Ein von Hand gesetztes
oder entferntes Häkchen ändert SongBridge nicht mehr. Beim Export bekommt die Übersetzung die Formatierung
„Übersetzung (2. Sprache)“, und Original und Übersetzung bleiben auf derselben Folie. Die Anleitung mit Beispiel steht direkt über dem Textfeld, rechts daneben
siehst du sofort, wie das Lied gespeichert wird.

## Lieder bearbeiten

Jedes Lied hat in der Bibliothek den Knopf **Bearbeiten** – auch Lieder aus ChurchTools. Der Text
öffnet sich im gleichen Format wie beim Freitext. Bearbeitete ChurchTools-Lieder tragen die Markierung
„bearbeitet“: Der Lieder-Import überschreibt sie nicht mehr, auch wenn sich das Lied in ChurchTools ändert.
Mit **Original wiederherstellen** holst du die ursprüngliche ChurchTools-Fassung zurück (sie wird beim
ersten Bearbeiten unter `backup/originale/` gesichert).

## Folienumbruch beim Export

Unter **ProPresenter → Export & Formatierung → Folie → Folienumbruch** legst du fest, wie der Liedtext auf
Folien verteilt wird:

- **Zeilenzahl:** Jeder Abschnitt wird auf Folien mit höchstens „Zeilen pro Folie“ Zeilen verteilt.
  Mit **„An Satzenden umbrechen“** (standardmäßig an) beginnt eine neue Folie bevorzugt nach einem Satzende
  (`.` `!` `?`), sonst nach `;`/`:`, sonst nach einem Komma – mitten im Satz nur, wenn es nicht anders geht.
  Lieder ohne Satzzeichen werden wie bisher gleichmäßig aufgeteilt.
- **Absatz:** Jeder Absatz der Lieddatei wird genau eine Folie. Passt der Text nicht in die Textbox,
  verkleinert ProPresenter die Schrift automatisch.

## Makros im Ablaufplan

Unter **Einstellungen → Makros** liest SongBridge die Makros aus ProPresenter. Am zuverlässigsten über das
**ProPresenter-Netzwerk**: in ProPresenter unter *Einstellungen → Netzwerk* „Netzwerk aktivieren“ anhaken und den
dort angezeigten Port (z. B. `localhost:1025`) in SongBridge eintragen. So kommen die Makros immer mit ihren
aktuellen Kennungen – neuere ProPresenter-Versionen speichern Makros in einer Datenbank und haben dabei neue
Kennungen vergeben. Ohne Netzwerk sucht SongBridge die Makro-Datenbank bzw. die ältere Datei „Macros“ im
ProPresenter-Ordner; du kannst den Pfad auch selbst eintragen.

Bestehende Regeln mit alten Kennungen werden über den **Makronamen** zugeordnet. Gibt es ein Makro nicht mehr,
lässt SongBridge es weg, statt einen ungültigen Verweis in die Playlist zu schreiben.

Mit dem Häkchen **Makros in Playlists einfügen** (in den Einstellungen und neben dem Ablaufplan unter *Automatisch
einfügen*) schaltest du alle Makros ab, ohne die Regeln zu löschen.

Darunter legst du **Regeln** an: *Ablaufpunkt enthält* (z. B. „Begrüßung“) → *Makro* → *Art*:

- **an die Kopfzeile:** Das Makro wird beim Anklicken der Kopfzeile in ProPresenter ausgelöst (wie die Timer).
  Ein rosa Ablaufpunkt mit Makro wird dafür automatisch übernommen.
- **eigene Folie davor / danach:** Eine eigene Playlist-Zeile mit einer leeren Folie, die beim Anklicken das Makro auslöst.

Im Ablaufplan erscheinen die Makros als Chip (⚡) am Ablaufpunkt bzw. als eigene Zeile – beides lässt sich vor dem
Export per Häkchen ab- oder anwählen.

## Duplikate in ProPresenter finden

**ProPresenter → Duplikate** zeigt Lieder, die in der ProPresenter-Lieder-Bibliothek mehrfach vorhanden sind:
gleicher Name (auch „Lied (2)“, „Lied - Kopie“, „Lied copy“) oder gleicher Liedtext unter anderem Namen. Mit
„Alle Bibliotheken durchsuchen“ werden alle Bibliotheken einbezogen.

Je Gruppe schlägt SongBridge eine Datei zum Behalten vor (grün „behalten“). Jede andere Datei wird **nebeneinander**
damit verglichen, wie bei Git: links die Datei zum Behalten, rechts die Kopie. Verglichen wird Zeichen für Zeichen
(auch Satzzeichen), dazu Folienaufteilung, Arrangement und Formatierung (Schriften, Größen, Farben, Kontur).
Rot = nur links, grün = nur rechts, gelb = geändert (geänderte Wörter markiert). Jede Kopie ist markiert als
**identisch** (gar kein Unterschied), **nur Formatierung/Aufbau anders** oder **Text anders**.
„Gleiche Zeilen einklappen“ blendet unveränderte Zeilen aus.

„Identische auswählen“ hakt nur Kopien ohne jeden Unterschied an, „Alle Duplikate auswählen“ alle Dateien außer den
vorgeschlagenen; „… löschen“ muss zweimal geklickt werden. Gelöschte Präsentationen werden sofort aus dem Ordner der
ProPresenter-Bibliothek entfernt; eine Sicherheitskopie bleibt in `backup/geloescht/` im Datenordner. Zeigt
ProPresenter ein gelöschtes Lied noch an, ProPresenter einmal neu starten.

Der **Abgleich** merkt sich, welche Datei statt eines gelöschten Duplikats behalten wurde: Das Lied gilt dann als
vorhanden („Duplikat entfernt“) und wird nicht wieder als fehlend gemeldet. Außerdem findet der Abgleich Lieder,
die in ProPresenter unter einem anderen Namen, aber mit gleichem Text liegen.

## Textformatierung

Unter **ProPresenter → Export & Formatierung** gibt es neben Schrift, Größe und Farbe auch **Kontur** (an/aus,
Stärke, Farbe), **Schatten** (Farbe, Unschärfe, Abstand, Deckkraft) und **Abstände** (Zeichen- und Zeilenabstand).
Die Vorschau zeigt das sofort; vorhandene Präsentationen ändern sich erst nach erneutem Export (der Abgleich vergleicht nur den Text, nicht die Formatierung).

**Titelfolie:** Mit dem Häkchen **Titelfolie vor dem Liedtext** bekommt jedes Lied vorn eine Folie mit dem Titel.
Im Abschnitt **Titelfolie** stellst du dafür eine eigene **Schriftart**, **Farbe** sowie **Fett**, **Kursiv** und
**Großbuchstaben** ein. Bei Fett, Kursiv und Großbuchstaben gibt es jeweils drei Knöpfe: **Liedtext** (übernimmt die
Einstellung des Liedtexts), **An** und **Aus**. Schriftart „Wie Liedtext“ und das Häkchen „wie Liedtext“ bei der
Farbe bedeuten dasselbe: Die Titelfolie sieht aus wie der Liedtext und ändert sich mit, wenn du den Liedtext umstellst.
Ein Punkt neben einem Feld zeigt, dass dort etwas Eigenes eingestellt ist. **Titelfolie wieder wie Liedtext** setzt
alle Felder auf einmal zurück. Ohne das Häkchen „Titelfolie vor dem Liedtext“ sind die Felder gesperrt.

## PowerPoint-Dateien im Ablaufplan

Präsentationen (.pptx/.ppt), die in ChurchTools am Termin hängen, werden für die Playlist in Bilder
umgewandelt. Dafür braucht es **LibreOffice** (kostenlos, libreoffice.org) oder – nur unter
Windows – ein installiertes **Microsoft PowerPoint**. Bilder, Videos und Audio gehen ohne.
Die Dateien stehen ganz oben in der Playlist.

**PDFs** am Termin erscheinen im Ablaufplan als Zeile mit leerem Häkchen. Hakst du sie an, lädt SongBridge das PDF
beim Export und macht aus jeder Seite eine Folie. Sollen alle PDFs automatisch umgewandelt werden, rechts
„PDFs am Termin automatisch umwandeln“ einschalten. Nicht angehakte PDFs und andere Dateien (z. B. .docx) werden
nicht heruntergeladen; ihre Namen stehen in einer orangen Kopfzeile am Ende der Playlist, damit nichts übersehen wird.

Standardmäßig werden aus dem Ablaufplan nur die roten Überschriften als Kopfzeilen übernommen. Normale
Ablaufpunkte (rosa) kommen mit „Auch normale Ablaufpunkte (rosa) übernehmen“ (rechts) dazu – oder einzeln per
Häkchen im Ablauf.

## Technik-Notizen aus ChurchTools

Notizen, die im Ablaufplan in der Spalte der Dienstgruppe **Technik** stehen, übernimmt SongBridge in die
**Notizen des Liedes** in ProPresenter. Im Ablaufplan erscheinen sie unter dem Lied mit 🔧. Das geht nur mit
dem Häkchen **Lieder in die Playlist-Datei packen**, denn die Notizen gehören zur Lied-Datei. Beim Import
ersetzt ProPresenter das Lied in der Bibliothek; Lieder ohne Technik-Notiz kommen dabei mit leeren Notizen,
so bleibt keine Notiz vom letzten Gottesdienst stehen.

## Lieder in der Playlist (Windows)

Unter Windows zeigt ProPresenter die Lieder einer Playlist nur an, wenn sie in der Datei mitgeliefert
werden. Deshalb ist dort „Lieder in die Playlist-Datei packen“ (Ablaufplan, rechts) eingeschaltet.
Beim Öffnen fragt ProPresenter dann, ob vorhandene Präsentationen ersetzt werden sollen.
Unter macOS bleibt das Häkchen aus – dort reicht der Verweis auf die Bibliothek.

Fragt ProPresenter unter Windows nach einer **Ersatzschrift**, sind die Lieder in einer Schrift formatiert, die es
unter Windows nicht gibt (z. B. Helvetica). Wähle unter **ProPresenter → Export & Formatierung** eine Schrift mit
dem Zusatz „(auch Windows)“, z. B. Arial, exportiere die Lieder neu und ersetze sie in der ProPresenter-Bibliothek.

## Claude einbinden

SongBridge kann mit **Claude** (dem KI-Assistenten von Anthropic) zusammenarbeiten. Dann sagst du Claude z. B.
„Mach die Titelfolie fett“, und Claude stellt das in SongBridge ein. Technisch heißt das „MCP-Server“; daher der Name
der Karte **Claude (MCP)** unter **Einstellungen**.

**Was Claude kann:**

- Einstellungen lesen und ändern – Formatierung (Liedtext und Titelfolie), Folienumbruch, Playlist- und Makro-Regeln
  usw.
- Lieder in der Liederdatenbank suchen und anzeigen und eine Vorschau mit den aktuellen Einstellungen erzeugen.
- Die Einstellungsdatei exportieren (sie landet im Ordner „Downloads“) und eine Einstellungsdatei importieren –
  vor dem Import zeigt Claude, was sich ändert, und fragt nach.

**Was Claude nicht kann:** nichts löschen, nichts in die ProPresenter-Bibliothek schreiben, ProPresenter nicht live
steuern. Passwörter und Login-Tokens sieht Claude nie, und ChurchTools-Adresse und Benutzer kann Claude nur lesen.

### Einrichten

Claude muss **auf demselben Rechner** laufen wie SongBridge: das Programm **Claude Desktop** oder **Claude Code**.
Claude im Browser (claude.ai) und Claude-Projekte in der Cloud können SongBridge nicht erreichen.

1. In SongBridge **Einstellungen → Claude (MCP)** öffnen und **Einrichten (Claude Desktop / Claude Code)** aufklappen.
2. **Claude Desktop:** In Claude *Einstellungen → Entwickler → Konfiguration bearbeiten*. Es öffnet sich die Datei
   `claude_desktop_config.json` (die Karte zeigt, wo sie liegt). Den Eintrag aus der Karte mit **Kopieren** übernehmen
   und in die Datei einfügen. Steht in der Datei schon etwas, nur den Teil `"songbridge": { … }` in `"mcpServers"`
   ergänzen. Datei speichern und Claude **ganz beenden und neu starten**. Im Chat erscheint dann „songbridge“ in der
   Werkzeugliste.
3. **Claude Code:** den Befehl aus der Karte (er beginnt mit `claude mcp add songbridge`) kopieren und im Terminal
   ausführen.

Der Eintrag enthält den Pfad zur SongBridge-Programmdatei. Verschiebst du die Datei in einen anderen Ordner, den
Eintrag in Claude neu aus der Karte kopieren.

Sobald Claude SongBridge benutzt hat, steht in der Karte „Status: bereit – zuletzt verwendet …“.

### Beispiele

- „Mach die Titelfolie fett.“
- „Der Titel soll in Großbuchstaben und gelb sein, der Liedtext bleibt, wie er ist.“
- „Zeig mir, wie *Großer Gott, wir loben dich* mit den aktuellen Einstellungen aussieht.“
- „Höchstens drei Zeilen pro Folie.“
- „Sichere meine Einstellungen.“
- „Mach die letzte Änderung rückgängig.“

Ist eine Bitte unklar (z. B. „größer“ – Titel oder Liedtext?), fragt Claude nach. Wie bei Änderungen in der
Oberfläche gilt: Vorhandene Präsentationen in ProPresenter ändern sich erst, wenn du sie neu exportierst.

### Rückgängig machen

Jede Änderung durch Claude steht in der Karte **Claude (MCP)** unter **Letzte Änderungen** – mit Uhrzeit und
„vorher → nachher“. Mit **Rückgängig** stellst du den alten Wert wieder her. Hast du denselben Wert inzwischen selbst
geändert, fragt SongBridge nach („Seitdem erneut geändert – trotzdem? Nochmal klicken“). Du kannst Claude auch einfach
bitten, die Änderung rückgängig zu machen. Hat Claude gerade etwas geändert, während du dieselbe Seite offen hast,
zeigt SongBridge einen Hinweis statt deine Eingabe still zu überschreiben.

### Wenn es nicht klappt

- **SongBridge läuft nicht:** Claude startet SongBridge nicht selbst, sondern meldet „SongBridge ist nicht gestartet.
  Bitte SongBridge öffnen und es dann erneut versuchen.“ Also SongBridge wie gewohnt öffnen und Claude die Bitte noch
  einmal schicken.
- **Nach einem Update** meldet Claude evtl. „SongBridge wurde aktualisiert – bitte Claude neu starten.“ Dann Claude
  ganz beenden und neu öffnen. **macOS:** Nach einem Update die neue SongBridge-Datei zuerst selbst einmal öffnen
  (beim ersten Mal wieder mit Rechtsklick → Öffnen); sonst kann macOS die Datei blockieren, wenn Claude sie startet.
  Danach Claude neu starten.
- **Windows:** Beim Start von Claude kann kurz ein schwarzes Konsolenfenster von SongBridge aufgehen. Das ist die
  Verbindung zu Claude – das Fenster einfach offen bzw. im Hintergrund lassen. Die normale SongBridge-Oberfläche
  musst du trotzdem selbst starten.
