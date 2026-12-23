# Tests

GitHub führt alle Tests bei jedem Push und Pull Request auf `develop` und `master` aus. Ein Release von `master` entsteht
nur, wenn alles grün ist. In der fertigen App sind die Tests nicht enthalten.

| Was | Wo | Start |
|---|---|---|
| Lied-Konvertierung: jede Zeile, Abschnitt, Reihenfolge, Umlaute, Übersetzung, Titel, Copyright | `tests/test_song_conversion.py` | `python -m pytest tests` |
| Duplikate: nur gleicher Liedtext zählt, nichts fehlt, nichts ist falsch gemeldet | `tests/test_duplicates.py` | wie oben |
| PowerPoint-Aufbereitung | `tests/test_pptx_prep.py`, `tests/test_check_pptx.py` | wie oben |
| End-to-End: die echte App mit nachgebautem ChurchTools | `app/e2e/` | in `app/`: `npm run e2e` |

Einmalig einrichten: `pip install -r requirements.txt pytest python-pptx`, in `app/` `npm ci`.

Das Repo ist öffentlich. Echte Lieder und echte PowerPoints dürfen nicht hinein, Testlieder sind selbst geschrieben.

## Mit echten Dateien prüfen (nur auf dem eigenen Computer)

**PowerPoints:** alle in einen Ordner legen, dann

    python tests/check_pptx.py ~/Desktop/PowerPoints --last 100

Daneben entsteht `PowerPoints_pruefung` mit einer Übersicht (Vorher/Nachher-Bilder, Auffälliges zuerst) und den fertigen
Dateien im Ordner `fertig`. Die Originale bleiben unverändert. Bilder brauchen PowerPoint (Windows) oder LibreOffice. Unter
Windows rechnet PowerPoint selbst, auf dem Mac der eingebaute Renderer. Am aussagekräftigsten ist deshalb der
ProPresenter-PC.

Den Import in ProPresenter kann der Test nicht auslösen. Darum die ersten fünf Dateien der Übersicht von Hand importieren.
Was dort schiefgeht, als kleine nachgebaute Folie in `tests/make_stolpersteine.py` ergänzen.

**Lieder und Duplikate:**

    python tests/check_songs.py ~/SongBridge/songs --library "/pfad/zu/ProPresenter/Libraries/Songs"

Vergleicht jedes Lied nach der Umwandlung mit dem Rohtext und prüft jede gemeldete Duplikat-Gruppe nach. Es wird nichts
verändert.
