// Übersetzungen der Oberfläche (i18next). Alle Texte stehen in de.json und en.json, nach Ansicht gruppiert.
import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import de from "./de.json";
import en from "./en.json";

export type Language = "de" | "en";
export const LANGUAGES: Language[] = ["de", "en"];

void i18n.use(initReactI18next).init({
  resources: { de: { translation: de }, en: { translation: en } },
  lng: "de",
  fallbackLng: "de",
  interpolation: { escapeValue: false },
  returnNull: false,
});

/** Systemsprache -> SongBridge-Sprache: Deutsch für de*, sonst Englisch. */
export const languageFromLocale = (locale: string): Language => (locale.toLowerCase().startsWith("de") ? "de" : "en");

/** Gebietsschema für Datum, Uhrzeit und Sortierung. */
export const locale = () => (i18n.language === "en" ? "en-GB" : "de-DE");

export const fmtDateTime = (iso: string | number | Date, opts: Intl.DateTimeFormatOptions = { dateStyle: "short", timeStyle: "short" }) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso ?? "") : d.toLocaleString(locale(), opts);
};

export const collator = () => new Intl.Collator(locale());

export default i18n;
