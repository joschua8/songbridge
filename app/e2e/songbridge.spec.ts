import { copyFileSync, existsSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, nav, py, repo, setLibrary, test } from "./app";
import { LOGIN, startChurchTools } from "./churchtools";

// Selbst geschriebene Texte (öffentliches Repo)
const MORGEN = `#LangCount=1
#Title=Grüße am Morgen
#Author=Erika Beispiel
#VerseOrder=Verse 1,Chorus 1,Verse 2,Chorus 1
---
Verse 1
Früh am Morgen geht die Tür,
Licht fällt auf den Straßenstein.
---
Chorus 1
Komm, wir gehen los,
der Weg ist groß.
---
Verse 2
Mittags steht die Sonne still.
`;
const ABEND = "#Title=Abend\n---\nVerse 1\nLeise wird der Tag\nund die Lampe brennt\nbis zum Morgen hin\n";

const READ_PRO = `
from songs import read_pro
p = read_pro(Path(sys.argv[1]).read_bytes())
print(json.dumps({"groups": {n: g.lines for n, g in p.groups.items()}, "arrangement": p.arrangement}))`;

const WRITE_PRO = `
from songs import sng, write_pro
for name, title, lines in json.loads(sys.argv[2]):
    write_pro(Path(sys.argv[1]) / f"{name}.pro", sng(title, [("Verse 1", lines)]))
print("null")`;

test("Lieder aus ChurchTools holen und nach ProPresenter schreiben", async ({ sb }) => {
  const { page, library } = sb;
  const ct = await startChurchTools([{ id: 1, name: "Grüße am Morgen", sng: MORGEN }, { id: 2, name: "Abend", sng: ABEND }, { id: 3, name: "Nur Noten" }]);
  try {
    await setLibrary(sb);
    await page.getByLabel("Adresse", { exact: true }).fill(ct.url);
    await page.getByLabel("Benutzername oder E-Mail").fill(LOGIN.username);
    await page.getByLabel("Passwort", { exact: true }).fill("falsch");
    await page.getByText("Passwort merken").click();
    await page.getByRole("button", { name: "Anmelden", exact: true }).click();
    await expect(page.getByText("Falsches Passwort")).toBeVisible();
    await page.getByLabel("Passwort", { exact: true }).fill(LOGIN.password);
    await page.getByRole("button", { name: "Anmelden", exact: true }).click();
    await expect(page.getByText("Angemeldet als Erika Beispiel")).toBeVisible();
    await expect(page.locator(".settings").getByText(/^Angemeldet/)).toHaveCount(1);

    await nav(page, "sync");
    await page.getByRole("button", { name: "Prüfen", exact: true }).click();
    await page.getByRole("button", { name: "2 Lieder laden" }).click();
    await expect(page.getByText("2 geladen · 0 übersprungen · 1 ohne .sng · 0 fehlgeschlagen")).toBeVisible();

    await page.getByRole("tab", { name: "Mit ProPresenter abgleichen" }).click();
    await page.getByRole("button", { name: "2 fehlende Lieder schreiben" }).click();
    await expect(page.getByText(/2 Lieder nach .* geschrieben/)).toBeVisible();
    await expect(page.getByText("Alles abgeglichen.")).toBeVisible();

    expect(readdirSync(library).map((f) => f.normalize("NFC")).sort()).toEqual(["Abend.pro", "Grüße am Morgen.pro"]);
    const file = readdirSync(library).find((f) => f.startsWith("Gr"))!;
    expect(py(READ_PRO, join(library, file))).toEqual({
      groups: {
        Blank: [], Title: ["Grüße am Morgen", "Erika Beispiel"],
        "Verse 1": ["Früh am Morgen geht die Tür,", "Licht fällt auf den Straßenstein."],
        Chorus: ["Komm, wir gehen los,", "der Weg ist groß."], "Verse 2": ["Mittags steht die Sonne still."],
      },
      arrangement: ["Blank", "Title", "Verse 1", "Chorus", "Verse 2", "Chorus"],
    });
    // SongBridge liest ChurchTools nur: außer der Anmeldung darf nichts geschrieben werden
    expect(ct.requests.filter((r) => !r.startsWith("GET ") && r !== "POST /api/login")).toEqual([]);
  } finally {
    await ct.close();
  }
});

test("Duplikate finden und löschen, Namensvetter bleiben", async ({ sb }) => {
  const { page, library, dir } = sb;
  const rot = ["rot ist der Morgen", "blau ist das Meer", "grün ist das Feld"];
  py(WRITE_PRO, library, JSON.stringify([
    ["Farben", "Farben", rot], ["Der Morgen", "Der Morgen", rot],
    ["Halleluja", "Halleluja", ["Stein auf Stein", "Haus an Haus", "Tür an Tür"]],
    ["Halleluja (2)", "Halleluja", ["ganz anderer Text", "völlig verschieden", "ein eigenes Lied"]],
  ]));
  copyFileSync(join(library, "Farben.pro"), join(library, "Farben (2).pro"));
  await setLibrary(sb);
  await nav(page, "sync");
  await page.getByRole("tab", { name: "Duplikate" }).click();

  const dupes = page.getByRole("region", { name: "Duplikate" });
  const sameName = page.getByRole("region", { name: "Gleicher Name, anderer Text" });
  await expect(dupes.locator(".dupe-file")).toHaveCount(3);
  await expect(sameName.locator(".dupe-file")).toHaveCount(2);

  // „Alle Kopien wählen“ nimmt nur echte Duplikate, nie das andere Halleluja
  await page.getByRole("button", { name: "Alle Kopien wählen" }).click();
  await expect(dupes.locator("input:checked")).toHaveCount(2);
  await expect(sameName.locator("input:checked")).toHaveCount(0);

  await page.getByRole("button", { name: "2 Dateien löschen" }).click();
  expect(readdirSync(library)).toHaveLength(5); // erst der zweite Klick löscht
  await page.getByRole("button", { name: "2 Dateien wirklich löschen" }).click();
  await expect(page.getByText(/2 Dateien nach .* verschoben/)).toBeVisible();
  const left = readdirSync(library);
  expect(left).toHaveLength(3);
  expect(left).toEqual(expect.arrayContaining(["Halleluja.pro", "Halleluja (2).pro"]));
  const backup = readdirSync(join(dir, "daten", "backup", "geloescht"), { recursive: true }).filter((f) => String(f).endsWith(".pro"));
  expect(backup).toHaveLength(2);

  // Einzeln angehakt warnt SongBridge, dass ein ganzes Lied verschwindet
  await sameName.locator(".ui-check").first().click();
  await page.getByRole("button", { name: "1 Datei löschen" }).click();
  await expect(page.getByRole("button", { name: "Achtung: 1 Lied wäre danach ganz weg" })).toBeVisible();
});

test("PowerPoint für ProPresenter vorbereiten", async ({ sb }) => {
  const { page, dir, downloads } = sb;
  const deck = join(dir, "Stolpersteine.pptx");
  py(`
import subprocess
subprocess.run([sys.executable, sys.argv[1], sys.argv[2]], check=True, stdout=subprocess.DEVNULL)
print("null")`, join(repo, "tests", "make_stolpersteine.py"), deck);
  await nav(page, "tools");
  await page.locator('input[type="file"][accept=".pptx"]').setInputFiles(deck);
  await expect(page.locator("pre.report")).toContainText("Bitte prüfen", { timeout: 60_000 });
  const out = join(downloads, "Stolpersteine_propresenter.pptx");
  await expect.poll(() => existsSync(out)).toBe(true);
  await expect.poll(() => py<string[]>(`
from check_pptx import check_package
print(json.dumps(check_package(Path(sys.argv[1]))))`, out)).toEqual([]);

  // Vergleich mit dem Original (Bilder nur, wenn PowerPoint oder LibreOffice da ist)
  await page.getByRole("button", { name: "Abweichungen anzeigen" }).click();
  await expect(page.getByRole("region", { name: "Abweichungen zum Original" })).toBeVisible({ timeout: 90_000 });

  // Kaputte Datei: verständliche Meldung statt Absturz
  await page.locator('input[type="file"][accept=".pptx"]').setInputFiles({ name: "kaputt.pptx", mimeType: "application/octet-stream", buffer: Buffer.from("x") });
  await expect(page.locator(".ui-notice.is-error")).toBeVisible();
});
