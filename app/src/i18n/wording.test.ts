import { describe, expect, it } from "vitest";
import { CATALOGS } from "./catalog";

/**
 * Words of one Chinese or Japanese reader's usage that must not reach another's window. A key listed in an
 * allowance holds such a word on purpose (a language's own name, a quoted sample).
 */

/** Simplified form and Traditional form of characters that differ and that Japanese does not write either way. */
const PAIRS: ReadonlyArray<readonly [simplified: string, traditional: string]> = [
  ["视", "視"], ["频", "頻"], ["软", "軟"], ["显", "顯"], ["标", "標"], ["设", "設"], ["个", "個"],
  ["们", "們"], ["这", "這"], ["为", "為"], ["说", "說"], ["时", "時"], ["间", "間"], ["对", "對"], ["开", "開"],
  ["关", "關"], ["见", "見"], ["现", "現"], ["动", "動"], ["发", "發"], ["还", "還"], ["从", "從"], ["无", "無"],
  ["进", "進"], ["应", "應"], ["过", "過"], ["实", "實"], ["后", "後"], ["种", "種"], ["机", "機"], ["边", "邊"],
  ["页", "頁"], ["项", "項"], ["错", "錯"], ["试", "試"], ["检", "檢"], ["验", "驗"], ["语", "語"], ["网", "網"],
  ["络", "絡"], ["务", "務"], ["质", "質"], ["户", "戶"], ["义", "義"], ["转", "轉"], ["换", "換"], ["译", "譯"],
  ["载", "載"], ["图", "圖"], ["储", "儲"], ["预", "預"], ["资", "資"], ["讯", "訊"], ["档", "檔"], ["夹", "夾"],
  ["连", "連"], ["线", "線"],
];

const SIMPLIFIED = new RegExp(`[${PAIRS.map(([s]) => s).join("")}]`, "u");
const TRADITIONAL = new RegExp(`[${PAIRS.map(([, t]) => t).join("")}]`, "u");

/** Terms of Taiwan that mainland usage words differently, written in simplified characters (glossary: Taiwan wording). */
const TAIWAN_ONLY = ["软体", "硬体", "档案", "资料夹", "记忆体", "显示卡", "滑鼠", "视窗", "储存", "预设", "使用者", "资讯", "连线", "影片", "程式", "介面", "伺服器"];

const ZH_CN_ALLOWANCE: Readonly<Record<string, string>> = {};
const JA_ALLOWANCE: Readonly<Record<string, string>> = {};

const entries = (locale: "zh-CN" | "ja", allowance: Readonly<Record<string, string>>) =>
  Object.entries(CATALOGS[locale] as Readonly<Record<string, string>>).filter(([key]) => !(key in allowance));

describe("the zh-CN catalog uses mainland wording", () => {
  it("holds no Traditional-only character", () => {
    expect(entries("zh-CN", ZH_CN_ALLOWANCE).filter(([, text]) => TRADITIONAL.test(text)).map(([key]) => key)).toEqual([]);
  });

  it("holds no term only Taiwan uses", () => {
    expect(entries("zh-CN", ZH_CN_ALLOWANCE).filter(([, text]) => TAIWAN_ONLY.some((term) => text.includes(term))).map(([key]) => key)).toEqual([]);
  });
});

describe("the ja catalog uses Japanese wording", () => {
  it("holds no Simplified-only character", () => {
    expect(entries("ja", JA_ALLOWANCE).filter(([, text]) => SIMPLIFIED.test(text)).map(([key]) => key)).toEqual([]);
  });
});

describe("the check itself", () => {
  it("tells a Taiwan term and a Simplified word apart from the right wording", () => {
    expect(TAIWAN_ONLY.some((term) => "请先储存软体".includes(term))).toBe(true);
    expect(TAIWAN_ONLY.some((term) => "请先保存软件".includes(term))).toBe(false);
    expect(TRADITIONAL.test("設定")).toBe(true);
    expect(TRADITIONAL.test("设置")).toBe(false);
    expect(SIMPLIFIED.test("视频")).toBe(true);
    expect(SIMPLIFIED.test("動画")).toBe(false);
  });
});
