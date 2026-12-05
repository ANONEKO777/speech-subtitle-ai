import { describe, expect, it } from "vitest";
import { CATALOGS } from "./catalog";

/**
 * Words of one Chinese or Japanese reader's usage that must not reach another's window. A key listed in an
 * allowance holds such a word on purpose (a language's own name, a quoted sample).
 */

/**
 * The characters of one block of a legacy national encoding, read from the decoder. Simplified Chinese writes the
 * Han characters of GB 2312 and everyday Japanese those of JIS X 0208 level 1, so a character outside the block of
 * its window is another script's form or an old one. No list of pairs has to be kept up to date.
 */
function charactersOf(encoding: string, first: number, last: number, trail: (byte: number) => boolean): ReadonlySet<string> {
  const decoder = new TextDecoder(encoding, { fatal: true });
  const found = new Set<string>();
  for (let code = first; code <= last; code++) {
    if (!trail(code & 0xff)) continue;
    try {
      found.add(decoder.decode(new Uint8Array([code >> 8, code & 0xff])));
    } catch {
      continue;
    }
  }
  return found;
}

/** The two Han levels of GB 2312, read as its superset GBK. */
const GB2312 = charactersOf("gbk", 0xb0a1, 0xf7fe, (byte) => byte >= 0xa1 && byte <= 0xfe);
/** Level 1 in Shift_JIS. Level 2 holds the older forms (會, 體, 國) that a Traditional Chinese text would carry over. */
const JIS_LEVEL_1 = charactersOf("shift_jis", 0x889f, 0x9872, (byte) => byte >= 0x40 && byte !== 0x7f && byte <= 0xfc);

/**
 * Ordinary characters the two blocks leave out. Each is the form its own readers write, so allowing it lets no
 * wrong form through. Mainland, newer than GB 2312: 啰 and 镕 (simplified forms), the name characters 喆 玥 珺,
 * and 焗 啫 of food and cosmetics. Japanese, added to the Jōyō list in 2010 from JIS level 2: 語彙, 付箋, 危惧,
 * 毀損, 緻密, 籠.
 */
const MAINLAND_OUTSIDE_GB2312 = "啰镕喆玥珺焗啫";
const JOYO_OUTSIDE_JIS_LEVEL_1 = "彙箋惧毀緻籠";

/** Traditional forms GB 2312 also holds. */
const TRADITIONAL_IN_GB2312 = "後";
/** Simplified forms JIS level 1 also holds, as other Japanese words that no text of this app needs. */
const SIMPLIFIED_IN_JIS_LEVEL_1 = "机后";

const HAN = /\p{Script=Han}/u;
const foreign = (text: string, own: ReadonlySet<string>, borrowed: string) => [...text].filter((c) => HAN.test(c) && (!own.has(c) || borrowed.includes(c)));

const SIMPLIFIED: ReadonlySet<string> = new Set([...GB2312, ...MAINLAND_OUTSIDE_GB2312]);
const JAPANESE: ReadonlySet<string> = new Set([...JIS_LEVEL_1, ...JOYO_OUTSIDE_JIS_LEVEL_1]);

const notSimplified = (text: string) => foreign(text, SIMPLIFIED, TRADITIONAL_IN_GB2312);
const notJapanese = (text: string) => foreign(text, JAPANESE, SIMPLIFIED_IN_JIS_LEVEL_1);

/** Terms of Taiwan that mainland usage words differently, written in simplified characters (glossary: Taiwan wording). */
const TAIWAN_ONLY = ["软体", "硬体", "档案", "资料夹", "记忆体", "显示卡", "滑鼠", "视窗", "储存", "预设", "设定", "使用者", "资讯", "连线", "影片", "程式", "介面", "伺服器"];

const ZH_CN_ALLOWANCE: Readonly<Record<string, string>> = {};
const JA_ALLOWANCE: Readonly<Record<string, string>> = {};

const entries = (locale: "zh-CN" | "ja", allowance: Readonly<Record<string, string>>) =>
  Object.entries(CATALOGS[locale] as Readonly<Record<string, string>>).filter(([key]) => !(key in allowance));

describe("the zh-CN catalog uses mainland wording", () => {
  it("holds no character Simplified Chinese does not write", () => {
    expect(entries("zh-CN", ZH_CN_ALLOWANCE).flatMap(([key, text]) => notSimplified(text).map((c) => `${key}: ${c}`))).toEqual([]);
  });

  it("holds no term only Taiwan uses", () => {
    expect(entries("zh-CN", ZH_CN_ALLOWANCE).filter(([, text]) => TAIWAN_ONLY.some((term) => text.includes(term))).map(([key]) => key)).toEqual([]);
  });
});

describe("the ja catalog uses Japanese wording", () => {
  it("holds no character Japanese does not write", () => {
    expect(entries("ja", JA_ALLOWANCE).flatMap(([key, text]) => notJapanese(text).map((c) => `${key}: ${c}`))).toEqual([]);
  });
});

describe("the check itself", () => {
  it("reads whole character sets from the two decoders", () => {
    expect(GB2312.size).toBeGreaterThan(6700);
    expect(JIS_LEVEL_1.size).toBe(2965);
  });

  it("tells each script's own characters from another's", () => {
    expect(notSimplified("设置视频会议之后")).toEqual([]);
    expect(notSimplified("設會後関")).toEqual(["設", "會", "後", "関"]);
    expect(notJapanese("動画の設定と会議、国と学")).toEqual([]);
    expect(notJapanese("设视频个机")).toEqual(["设", "视", "频", "个", "机"]);
    expect(notJapanese("會議の國と學、体と體")).toEqual(["會", "國", "學", "體"]);
  });

  it("passes ordinary characters newer than the two blocks, and still catches the other script's forms of them", () => {
    expect(notSimplified("啰嗦、镕铸、王喆、玥、珺、焗饭、啫喱")).toEqual([]);
    expect(notSimplified("囉鎔語")).toEqual(["囉", "鎔", "語"]);
    expect(notJapanese("語彙、付箋、危惧、毀損、緻密、籠")).toEqual([]);
    expect(notJapanese("啰毁笼")).toEqual(["啰", "毁", "笼"]);
  });

  it("tells a Taiwan term from the mainland word", () => {
    for (const taiwan of ["请先储存", "软体", "打开设定"]) expect(TAIWAN_ONLY.some((term) => taiwan.includes(term)), taiwan).toBe(true);
    for (const mainland of ["请先保存", "软件", "打开设置"]) expect(TAIWAN_ONLY.some((term) => mainland.includes(term)), mainland).toBe(false);
  });
});
