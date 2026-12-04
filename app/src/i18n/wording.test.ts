import { describe, expect, it } from "vitest";
import { CATALOGS } from "./catalog";

/**
 * Words of one Chinese or Japanese reader's usage that must not reach another's window. A key listed in an
 * allowance holds such a word on purpose (a language's own name, a quoted sample).
 */

/**
 * Every Han character a legacy national encoding holds, read from the decoder. Simplified Chinese writes the
 * characters of GB 2312 and Japanese those of Shift_JIS (CP932), so a character outside the set of its window
 * is another script's form. No list of pairs has to be kept up to date.
 */
function charactersOf(encoding: string, leads: ReadonlyArray<readonly [number, number]>, trail: (byte: number) => boolean): ReadonlySet<string> {
  const decoder = new TextDecoder(encoding, { fatal: true });
  const found = new Set<string>();
  for (const [first, last] of leads) {
    for (let lead = first; lead <= last; lead++) {
      for (let byte = 0x40; byte <= 0xfe; byte++) {
        if (!trail(byte)) continue;
        try {
          found.add(decoder.decode(new Uint8Array([lead, byte])));
        } catch {
          continue;
        }
      }
    }
  }
  return found;
}

/** The two Han levels of GB 2312, read as its superset GBK. */
const GB2312 = charactersOf("gbk", [[0xb0, 0xf7]], (byte) => byte >= 0xa1);
const SHIFT_JIS = charactersOf("shift_jis", [[0x81, 0x9f], [0xe0, 0xfc]], (byte) => byte !== 0x7f && byte <= 0xfc);

/** Traditional forms GB 2312 also holds. */
const TRADITIONAL_IN_GB2312 = "後";
/** Simplified forms Shift_JIS also holds, as rare or older characters that no text of this app needs. */
const SIMPLIFIED_IN_SHIFT_JIS = "个从无网机后档";

const HAN = /\p{Script=Han}/u;
const foreign = (text: string, own: ReadonlySet<string>, borrowed: string) => [...text].filter((c) => HAN.test(c) && (!own.has(c) || borrowed.includes(c)));

const notSimplified = (text: string) => foreign(text, GB2312, TRADITIONAL_IN_GB2312);
const notJapanese = (text: string) => foreign(text, SHIFT_JIS, SIMPLIFIED_IN_SHIFT_JIS);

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
    expect(SHIFT_JIS.size).toBeGreaterThan(6300);
  });

  it("tells each script's own characters from another's", () => {
    expect(notSimplified("设置视频会议之后")).toEqual([]);
    expect(notSimplified("設會後関")).toEqual(["設", "會", "後", "関"]);
    expect(notJapanese("動画の設定と会議、国と学")).toEqual([]);
    expect(notJapanese("设视频个机")).toEqual(["设", "视", "频", "个", "机"]);
  });

  it("tells a Taiwan term from the mainland word", () => {
    for (const taiwan of ["请先储存", "软体", "打开设定"]) expect(TAIWAN_ONLY.some((term) => taiwan.includes(term)), taiwan).toBe(true);
    for (const mainland of ["请先保存", "软件", "打开设置"]) expect(TAIWAN_ONLY.some((term) => mainland.includes(term)), mainland).toBe(false);
  });
});
