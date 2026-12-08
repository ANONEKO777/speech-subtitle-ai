import { createContext } from "react";

/** The `lang` attribute of text in a speaker's own words (`sourceHtmlLang`). The player of a project provides it. */
export const SpokenLang = createContext<(lang: string) => string>((lang) => lang);
