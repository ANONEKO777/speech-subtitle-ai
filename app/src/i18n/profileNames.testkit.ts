import { CATALOGS } from "./catalog";

const IDS = /(?<=^Profile: +|^設定檔：|too old for the |不能使用 )(gpu-24gb|gpu-8gb|cpu|metal-32gb-parallel|metal-32gb|metal-16gb|apple-cpu)(?![\w-])/gm;

/** A "why this profile" line as a window shows it: PL4 puts the profile's name where its id stood. */
export const named = (text: string, locale: "zh-TW" | "en"): string => text.replace(IDS, (id) => (CATALOGS[locale] as Record<string, string>)[`profile.name.${id}`]!);
