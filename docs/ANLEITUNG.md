# SongBridge – Programm starten

*English version: [GUIDE.md](GUIDE.md)*

SongBridge ist ein Programm mit eigenem Fenster. Außer SongBridge selbst muss nichts installiert werden,
auch kein Python. Schließt du das Fenster, wird SongBridge beendet.

## Windows

1. Bei [Releases](https://github.com/joschua8/songbridge/releases/latest) die Datei
   `SongBridge-Setup-<Version>.exe` herunterladen und doppelklicken.
2. Falls „Der Computer wurde durch Windows geschützt“ erscheint: „Weitere Informationen“ →
   „Trotzdem ausführen“. Das kommt nur bei der ersten Installation, weil das Programm nicht signiert ist.
3. SongBridge installiert sich für deinen Benutzer (ohne Administratorrechte) und legt eine Verknüpfung
   auf dem Desktop und im Startmenü an.

## macOS

1. Bei [Releases](https://github.com/joschua8/songbridge/releases/latest) die Datei
   `SongBridge-<Version>-mac-arm64.dmg` herunterladen, öffnen und SongBridge in den Ordner „Programme“ ziehen.
2. Beim **ersten Start** mit **Rechtsklick → Öffnen** starten und „Öffnen“ bestätigen
   (das Programm ist nicht bei Apple registriert, deshalb fragt macOS nach).
   Falls macOS das Öffnen trotzdem verweigert: Systemeinstellungen → Datenschutz & Sicherheit →
   „Dennoch öffnen“.
3. Danach reicht ein Klick im Dock oder im Launchpad.

Fertige Programmversionen gibt es nur für Macs mit **Apple Silicon** (ab Ende 2020, M1/M2/M3/M4).
Unter Apple-Menü → „Über diesen Mac“ steht, welcher Chip verbaut ist.

## Umstieg von der alten Version

Die frühere SongBridge war eine einzelne Programmdatei, die den Browser geöffnet hat. Sie zeigt oben den
Hinweis **„Neue SongBridge verfügbar“** mit dem Knopf **Installer herunterladen**. Einmal installieren wie oben
beschrieben, danach die alte Programmdatei löschen. Lieder, Einstellungen und die ChurchTools-Anmeldung werden
übernommen, weil beide Versionen denselben Datenordner benutzen.

## Updates

SongBridge sucht kurz nach dem Start und danach alle 6 Stunden nach einer neuen Version und lädt sie im
Hintergrund. Ist sie fertig geladen, erscheint unten rechts **„Update bereit“** mit zwei Knöpfen:

- **Neu starten** installiert die neue Version sofort. Läuft gerade eine längere Aktion (z. B. eine Playlist
  wird erstellt), wartet SongBridge, bis sie fertig ist.
- **Später** blendet den Hinweis aus. Ein Punkt neben „Einstellungen“ erinnert daran, und beim nächsten Beenden
  wird das Update automatisch installiert.

Abschalten und von Hand suchen geht unter **Einstellungen → Programm-Updates** oder im Menü
**Nach Updates suchen**. Auf dem Mac muss SongBridge in einem Ordner liegen, in den du schreiben darfst
(z. B. „Programme“), sonst bietet es die neue Version nur zum Herunterladen an.

Protokolle für die Fehlersuche liegen im Datenordner unter `logs/` (Menü **Hilfe → Protokolle öffnen**).

## Wo liegen meine Daten?

Im Ordner **SongBridge** in deinem Benutzerordner
(macOS: `/Users/<Name>/SongBridge`, Windows: `C:\Users\<Name>\SongBridge`).
Gibt es von früher schon einen Ordner **Liedbruecke** oder **Liederverwaltung**, wird dieser weiter benutzt.

- `songs/` – die Liederdatenbank (.sng-Dateien)
- `app_settings.json`, `playlist_settings.json`, `export_settings.json` – Einstellungen
- `backup/` – Sicherungen überschriebener ProPresenter-Dateien und ersetzter Lieder

Zum Umziehen auf einen anderen Rechner einfach diesen Ordner mitkopieren.
Ein anderer Ort lässt sich über die Umgebungsvariable `SONGBRIDGE_DATA` einstellen.

Die ProPresenter-Bibliothek, den Ordner mit den Stille-Bildern und die ChurchTools-Anmeldung
stellst du in der Oberfläche unter **Einstellungen** ein.

Mit dem Häkchen **„Passwort speichern“** beim Anmelden merkt sich SongBridge das ChurchTools-Passwort im
Schlüsselbund des Computers (macOS-Schlüsselbund bzw. Windows-Anmeldeinformationsverwaltung) und meldet sich
bei jedem Start – auch nach einem Neustart des Computers – automatisch an. Unter Einstellungen lässt sich die
gespeicherte Anmeldung wieder löschen. Ist bei ChurchTools die Zwei-Faktor-Anmeldung aktiv, geht das automatische
Anmelden nur mit einem gespeicherten Login-Token.

## Lieder ohne ChurchTools hinzufügen

Unter **Lieder → Neues Lied → Datei hochladen** Dateien aus CCLI SongSelect (`.usr` oder `.txt`) oder SongBeamer-Dateien
(`.sng`) hineinziehen. Gibt es ein Lied mit gleichem Titel schon, fragt SongBridge nach: ersetzen
(das alte Lied wird in `backup/ersetzt/` gesichert), als Kopie speichern oder überspringen.

Ohne Datei geht es über **Lieder → Neues Lied → Text eingeben**: Titel und Liedtext eintragen. Wichtig für die richtige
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

Unter **Lieder → Formatierung & Export → Folie → Folienumbruch** legst du fest, wie der Liedtext auf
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

**Abgleich → Synchronisieren → ③ Duplikate** zeigt Lieder, die in der ProPresenter-Lieder-Bibliothek mehrfach vorhanden sind:
Als Duplikat gilt nur **gleicher Liedtext**, egal unter welchem Namen. Haben zwei Dateien nur denselben Namen (auch
„Lied (2)“, „Lied - Kopie“, „Lied copy“), aber anderen Text, stehen sie getrennt unter „Gleicher Name, anderer Text“. Mit
„Alle Bibliotheken durchsuchen“ werden alle Bibliotheken einbezogen.

Je Gruppe schlägt SongBridge eine Datei zum Behalten vor (grün „behalten“). Jede andere Datei wird **nebeneinander**
damit verglichen, wie bei Git: links die Datei zum Behalten, rechts die Kopie. Verglichen wird Zeichen für Zeichen
(auch Satzzeichen), dazu Folienaufteilung, Arrangement und Formatierung (Schriften, Größen, Farben, Kontur).
Rot = nur links, grün = nur rechts, gelb = geändert (geänderte Wörter markiert). Jede Kopie ist markiert als
**Identisch** (gar kein Unterschied), **Nur Gestaltung** (gleicher Text, andere Formatierung) oder **Gleicher Liedtext**
(nur Titelfolie, Satzzeichen oder Zeilenfolge anders).
„Gleiche Zeilen einklappen“ blendet unveränderte Zeilen aus.

„Identische wählen“ hakt nur Kopien ohne jeden Unterschied an, „Alle Kopien wählen“ alle Duplikate außer den
vorgeschlagenen. Dateien unter „Gleicher Name, anderer Text“ werden dabei nie angehakt, das geht nur einzeln. „… löschen“ muss zweimal geklickt werden. Gelöschte Präsentationen werden sofort aus dem Ordner der
ProPresenter-Bibliothek entfernt; eine Sicherheitskopie bleibt in `backup/geloescht/` im Datenordner. Zeigt
ProPresenter ein gelöschtes Lied noch an, ProPresenter einmal neu starten.

Der **Abgleich** merkt sich, welche Datei statt eines gelöschten Duplikats behalten wurde: Das Lied gilt dann als
vorhanden („Duplikat entfernt“) und wird nicht wieder als fehlend gemeldet. Außerdem findet der Abgleich Lieder,
die in ProPresenter unter einem anderen Namen, aber mit gleichem Text liegen.

## Textformatierung

Unter **Lieder → Formatierung & Export** gibt es neben Schrift, Größe und Farbe auch **Kontur** (an/aus,
Stärke, Farbe), **Schatten** (Farbe, Unschärfe, Abstand, Deckkraft) und **Abstände** (Zeichen- und Zeilenabstand).
Die Vorschau zeigt das sofort; vorhandene Präsentationen ändern sich erst nach erneutem Export (der Abgleich vergleicht nur den Text, nicht die Formatierung).

## PowerPoint-Dateien im Ablaufplan

Präsentationen (.pptx/.ppt), die in ChurchTools am Termin hängen, werden für die Playlist in Bilder
umgewandelt. Dafür braucht es **LibreOffice** (kostenlos, libreoffice.org) oder – nur unter
Windows – ein installiertes **Microsoft PowerPoint**. Bilder, Videos und Audio gehen ohne.
Die Dateien stehen ganz oben in der Playlist.

Jede PowerPoint (.pptx) hat im Ablaufplan einen Umschalter **Bilder | PowerPoint**:

| Modus | Ergebnis |
|---|---|
| **PowerPoint** (Standard) | Die Datei wird wie mit „PowerPoint für ProPresenter vorbereiten“ aufbereitet (Hintergrund je Folie als Bild, Text bearbeitbar, Schriften ersetzt, Animationen als einzelne Folien). Der Download ist dann ein **ZIP** mit der Playlist und dem Ordner `PowerPoint`. In der Playlist steht an ihrer Stelle „PowerPoint hier einfügen: …“ – die `_propresenter.pptx` aus dem ZIP dort in ProPresenter hineinziehen und als Präsentation importieren. |
| **Bilder** | Jede Folie wird ein Bild – Text nicht bearbeitbar, dafür ohne Importschritt. |

Die zuletzt gewählte Variante gilt als Standard für die nächsten Pläne. Alte .ppt- und Keynote-Dateien gehen nur als Bilder.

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
unter Windows nicht gibt (z. B. Helvetica). Wähle unter **Lieder → Formatierung & Export** eine Schrift mit
dem Zusatz „(auch Windows)“, z. B. Arial, exportiere die Lieder neu und ersetze sie in der ProPresenter-Bibliothek.

## Werkzeuge (Medien & Schriften)

Unter **Werkzeuge → Medien & Schriften** gibt es Helfer, die du jederzeit selbst ausführen kannst:

| Werkzeug | Was es macht |
|---|---|
| **PDF / PowerPoint → Bilder** | Datei hineinziehen → als ZIP mit Bildern oder direkt als ProPresenter-Präsentation (`.pro`). PowerPoint/Keynote brauchen LibreOffice. |
| **Video von YouTube laden** | Adresse einfügen → Video oder nur Ton wird in den Ordner `Downloads` im SongBridge-Datenordner geladen. Nur Videos verwenden, für die ihr die Rechte habt. Ohne ffmpeg höchstens 720p. |
| **PowerPoint für ProPresenter vorbereiten** | `.pptx` hineinziehen → `<Name>_propresenter.pptx` + Bericht. Siehe unten. |

**Schriften beim Playlist-Export:** Fehlende Schriften werden immer automatisch ersetzt, in mitgepackten Liedern, in
`.pro`-Dateien am ChurchTools-Termin und in PowerPoint-Dateien vor dem Umwandeln. Was ersetzt wurde, steht nach dem
Download unter „Hinweise“. Die Dateien in der ProPresenter-Bibliothek bleiben unverändert. Unter macOS werden Lieder
nicht mitgepackt, dort werden ihre Schriften also nicht ersetzt.

## PowerPoint für ProPresenter vorbereiten

Importiert ProPresenter eine `.pptx` „als Präsentation“, sehen viele Folien kaputt aus (falsche Zuschnitte, blaue
Flächen, kaputte Verläufe, falsche Schriften). „Als Bilder“ ist keine Lösung, weil der Text dann nicht mehr
bearbeitbar ist. Unter **Werkzeuge → PowerPoint für ProPresenter vorbereiten** entsteht deshalb eine korrigierte
Kopie (das Original bleibt unverändert):

* **Hintergrund:** Alles, was kein Text ist (Bilder, Formen, Verläufe, Logos, Folienhintergrund aus Folie/Layout/
  Master), wird je Folie zu **einem** Bild (1920×1080 bei 16:9) und als unterstes Element eingesetzt.
  Füllungen/Rahmen von Textfeldern wandern mit ins Bild. Folien, die nur Text auf einfarbigem Grund haben,
  bleiben unverändert.
* **Text:** bleibt bearbeitbar, an gleicher Stelle. Was PowerPoint sonst vom Layout erbt (Position, Größe,
  Design-Schriften wie „+mj-lt“, Schemafarben), wird fest an die Folie geschrieben. „Text bei Überlauf verkleinern“
  wird in echte Schriftgrößen/Zeilenabstände umgerechnet.
* **Schriften:** fehlende Schriften werden ersetzt (bevorzugt metrisch gleiche: Calibri → Carlito,
  Cambria → Caladea, Arial → Arimo/Liberation Sans). Ist die fehlende Schrift in der PowerPoint eingebettet
  (z. B. bei Canva), wird eine etwa gleich breite Ersatzschrift gesucht. Sieht der Ersatz anders aus, zeigt SongBridge
  eine Warnung mit Schrift und Foliennummern, auch im Ablaufplan. ProPresenter selbst meldet das nicht. Für das
  Original-Aussehen die Schrift installieren und die PowerPoint noch einmal vorbereiten. Steckt die Schrift vollständig
  in der PowerPoint und ist sie dafür freigegeben, fragt SongBridge vor dem Herunterladen: **Schriften installieren
  und herunterladen** oder **Ohne Installation herunterladen**. Am besten auf dem Rechner vorbereiten, auf dem ProPresenter läuft: SongBridge richtet sich nach dessen
  Schriften.
* **Umbrüche wie im Original:** Der Text soll nicht öfter umbrechen als in der PowerPoint und nie mitten im Wort. Das
  Feld wird dafür etwas breiter, sonst die Schrift kleiner. Text in Gruppen wird dazu aus der Gruppe geholt.
* **Text passt sicher ins Feld:** jeder Text wird ausgemessen und darf höchstens 85 % der Feldhöhe und 95 % der
  Breite brauchen (Reserve, weil ProPresenter etwas anders setzt). Sonst wird zuerst das Feld vergrößert (innerhalb
  der Folie), „kein Umbruch“ wird zu einem passend breiten Feld mit Umbruch, zu lange Wörter bekommen ein breiteres
  Feld, Tabellenzeilen werden so hoch wie ihr Inhalt. Erst wenn das nicht reicht, wird die Schrift schrittweise
  verkleinert (höchstens bis 50 %, sonst Warnung im Bericht).
* **Animationen:** Folien mit Klick-Animationen (Erscheinen/Verschwinden) werden in **eine Folie je Klick**
  aufgeteilt; jede zeigt genau das, was nach diesem Klick zu sehen ist (inkl. eigenem Hintergrundbild). Absatzweise
  eingeblendeter Text bleibt an seinem Platz, die noch nicht erschienenen Absätze sind unsichtbar. Hervorhebungen
  und Animationspfade lassen sich als Standbild nicht darstellen und entfallen (steht im Bericht). Abschalten:
  `"split_animations": false` in den Einstellungen.
* **Text vom Folienmaster** (z. B. ein Motto oben rechts auf jeder Folie) wird als bearbeitbares Textfeld auf die
  Folie geholt und nicht ins Hintergrundbild gemalt.
* **Bericht:** kurz gehalten. Oben „Bitte prüfen“ mit dem, was man auf den Folien sehen könnte (stark verkleinerte
  Schrift, sichtbar ersetzte Schriften, Grafik jetzt hinter Text …), darunter eine knappe Liste, was
  automatisch erledigt wurde.

* **Abweichungen anzeigen:** Nach dem Vorbereiten vergleicht dieser Knopf das Ergebnis mit dem Original und zeigt die
  auffälligen Folien vorher/nachher nebeneinander, Fehler zuerst: verlorener Text, Textfeld außerhalb der Folie, Text
  passt nicht, Schrift stark verkleinert, sichtbar anderes Aussehen. **Alle Folien zeigen** blendet auch die übrigen
  ein, samt Hinweisen wie ersetzten Schriften. Bilder
  brauchen PowerPoint (Windows) oder LibreOffice, ohne stehen nur die Befunde da. „Vorher“ ist immer deine
  Original-PowerPoint, mit den darin eingebetteten Schriften. Fehlt eine Schrift ganz, steht das über den Bildern. Es ist ein Vergleich in PowerPoint
  bzw. LibreOffice, nicht in ProPresenter.

**Gerendert** wird unter Windows mit PowerPoint (am originalgetreuesten, PowerPoint muss installiert sein), sonst
mit einem eingebauten Python-Renderer. Was der nicht kann (z. B. EMF-Vektorgrafiken), bleibt als eigenes Element
erhalten und steht im Bericht.

Für Fortgeschrittene geht das auch auf der Kommandozeile (im Quellcode-Ordner):

```
python -m songbridge.pptx_prep Willkommensfolien.pptx            # -> Willkommensfolien_propresenter.pptx
python -m songbridge.pptx_prep Datei.pptx --renderer python       # powerpoint | libreoffice | python | auto
python -m songbridge.pptx_prep Datei.pptx --font-dir ~/ProPresenter-Schriften   # Schriftordner des ProPresenter-PCs
```

Einstellungen (optional) in `pptx_propresenter.json` im SongBridge-Datenordner, Beispiel:
[`docs/pptx_propresenter.example.json`](pptx_propresenter.example.json). Eigene Schriftzuordnungen aus
`font_settings.json` (`{"overrides": {"Fehlende Schrift": "Ersatz"}}`) gelten hier ebenfalls.
