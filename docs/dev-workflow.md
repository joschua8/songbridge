# Entwicklungs-Workflow (für Implementer)

SongBridge wird sonntagmorgens im Gottesdienst produktiv eingesetzt. Bestehendes Verhalten darf sich
nur ändern, wenn das Arbeitspaket es ausdrücklich verlangt.

## Ablauf pro Arbeitspaket

1. Lies dein Paket in `docs/tasks.md` und die dort bzw. in `docs/architecture.md` genannten Abschnitte.
   Bei Bedarf: `docs/requirements.md`, `docs/ux-flows.md`, `docs/design-spec.md`.
2. Bearbeite **nur** dein Paket und nur die dort genannten Dateien (plus Tests).
3. Schreibe Unit-Tests für alles Neue/Geänderte.
4. Führe alle Prüfungen aus (müssen grün sein, ab T03):
   ```sh
   ruff check .
   mypy
   python -m pytest
   ```
   Lokal liegt eine fertige Umgebung unter `/home/user/venv` (`/home/user/venv/bin/…`); sonst
   `pip install -r requirements-dev.txt`. CI nutzt Python 3.12.
5. Hake das Paket in `docs/tasks.md` ab (`- [x]`).
6. Ein Commit pro Paket: `T<NN>: <kurze Beschreibung>`. Nicht pushen, nicht auf `master`.

## Rückmeldung

Commit-Hash, die ausgeführten Befehle mit Ergebnis (bestanden/Anzahl Funde), Abweichungen vom Plan
mit Begründung, offene Punkte.
