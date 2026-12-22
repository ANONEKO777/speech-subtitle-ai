"""The rows of the table that says how a Japanese talk is translated into each target language.

The Japanese source's own fields describe the Traditional Chinese (Taiwan) translation, the first
target, and `HOME_RULES` is its rules text. Each row here is another target: the worked example, the
rules about the target language, how long a translation may be, what it must not contain, the terms
of Perforce and the software the talks are about, the notes prompt of the summary, whether the
target is experimental and what happens to a cue that failed every attempt. The length limits come
from the P25 measurements (`ratio_p90` in `checks/summary.tsv` of the evidence folder, and the
`direct` cue files of its `runs/full`): the limit is 1.5 times the 90th percentile of the ratio of
output characters to Japanese characters.

The rules text is the home text with the lines that are about Taiwan Chinese replaced. The lines
about the speech itself (fillers, the dropped subject, numbers, names in Latin letters) are shared.

The nine languages after Korean are one row each of `_WIDE`, built on the row of the language in
`wide_targets`. A translation of Japanese in a script written in words is about twice as wide as
its cue was cut for, so their subtitles are cut into screens of two lines (`Screen`). Their length
limits are the P25 proposal in `docs/p25/ja-multilang-evidence.md`, and all nine are experimental:
no reader of any has judged them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType

from backend.core.ja_terms import JA_TERMS, JaTerm
from backend.core.languages import Density
from backend.core.target_routes import OnFailure, Screen, SummaryNotes, TargetRoute
from backend.core.wide_targets import LINE_COLUMNS, WIDE_TARGETS, Problem, english_tail
from backend.core.zh_tw import japanese_only_chars

HOME_RULES = """\
- Keep the speaker's spoken tone. Be natural and accurate. Do not add or remove information. Leave out spoken Japanese filler and padding such as "ええと", "えー", "あのー", "まあ", "ですね", "ということで" and "させていただきます" when <<NAME>> does not need them<<FILLER_NOT>>. Leave fillers out only from the cue they are in, and never move words between cues. A cue that holds only a filler gets <<FILLER_CUE>>. Keep a clearly respectful or humble tone natural, and never translate the お and ご honorific prefixes word for word.
- Japanese often leaves the subject out. Read the context to find who or what each sentence is about, and write that subject only when <<NAME>> needs it. Never invent a subject, a person or a number that the sentence and its context do not give.
- Write every Japanese kanji in its Traditional form as used in Taiwan (気 becomes 氣, 会 becomes 會, 点 becomes 點, 売 becomes 賣, 続 becomes 續). Never leave a kana or a kanji that only Japanese uses in the translation.
- A katakana word is usually a loanword or a name. Translate a loanword by meaning when Taiwan has a common word for it. A product, company or person name stays in Latin letters when it has one (パフォース, パーフォース, パフォッシャ, パフォーシャ, パワーフォース, パワフォース, パワーホース and ビフォ are the product Perforce, ビジュアルスタジオコード is Visual Studio Code, クロードコード is Claude Code, 東陽テクニカ is Toyo Corporation, チャットGPT is ChatGPT, クロード is Claude, コパイロット is Copilot), and is spelled in Chinese characters when it has no Latin spelling. The speech recognition garbles names, so take the name the context gives, not a literal copy of the garbled sound. Never leave a name in kana.
- A Latin word the speaker says inside a Japanese sentence (Perforce, P4, MCP, AI, PR) stays in Latin letters, and "P four" means P4.
- Use the same translation for a name or term everywhere.
- Translate only what the Japanese says. Never add a reason, a link such as 為了解決這個問題 or 因此, a clause or a name that the sentence does not have, and never turn a plain statement into an explanation.
- Keep every number exactly as spoken: the same digits, the decimal point and the percent sign (51.9% stays 51.9%), and never drop one. A number written in Arabic digits stays in Arabic digits.
- Use Taiwan wording. Finishing a game is 通關 (クリア後 is 通關後, and 清關 is customs clearance). A code repository is 儲存倉 (not 倉庫 or 儲存庫), a pipeline is 管線 (not 流水線), operations is 營運 (not 運營), metadata is 中繼資料 (not 元數據), source code is 原始碼 (not 源碼), a plug-in is 外掛 (not 插件, and not 外掛程式), storage is 儲存 (not 存儲), an interface is 介面 (not 接口), searching is 搜尋 (not 搜索), visualizing is 視覺化 (not 可視化), feedback is 回饋 (not 反饋), calling a function or tool is 呼叫 (not 調用), creating something in software is 建立 (not 創建), and accessing a resource such as a database, a file or an API is 存取 (not 訪問; 訪問 stays for a visit or an interview). 整備 is a Japanese word: say 整理 or 準備 as the sense needs.
- The Japanese comes from speech recognition and may contain mishearings. Use the context to pick the most likely meaning."""

_LINES = HOME_RULES.split("\n")
assert len(_LINES) == 10, "the home rules changed shape; recheck which lines are about Taiwan"
(
    _TONE,
    _SUBJECT,
    _HOME_SCRIPT,
    _HOME_NAMES,
    _LATIN_WORD,
    _SAME_TERM,
    _HOME_ONLY_WHAT_SAID,
    _NUMBERS,
    _HOME_WORDING,
    _MISHEARD,
) = _LINES


def _swap(line: str, old: str, new: str) -> str:
    if old not in line:
        raise ValueError(f"the home rule no longer holds {old!r}")
    return line.replace(old, new)


def _names(who: str, spelled: str) -> str:
    """The rule about katakana words. `who` is the language that has the common word for a
    loanword, `spelled` what a name with no Latin spelling becomes."""
    line = _swap(_HOME_NAMES, "when Taiwan has", f"when {who} has")
    return _swap(line, "is spelled in Chinese characters when it has no Latin spelling", spelled)


def _only_what_said(link: str) -> str:
    return _swap(_HOME_ONLY_WHAT_SAID, "為了解決這個問題 or 因此", link)


def _rules(script: str, names: str, link: str, wording: str) -> str:
    return "\n".join(
        (
            _TONE,
            _SUBJECT,
            script,
            names,
            _LATIN_WORD,
            _SAME_TERM,
            _only_what_said(link),
            _NUMBERS,
            wording,
            _MISHEARD,
        )
    )


_KANA = re.compile("[぀-ヿㇰ-ㇿｦ-ﾟ]")
_KATAKANA_MIDDLE_DOT = "・"
_CJK = re.compile("[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]")
_MIN_CJK_TO_REQUIRE = 5

_TAIWAN_FORMS_IN_SIMPLIFIED = (
    "支援",
    "影像",
    "软体",
    "资讯",
    "程式",
    "伺服器",
    "网路",
    "档案",
    "使用者",
    "滑鼠",
    "记忆体",
    "预设",
    "最佳化",
    "资料库",
    "部落格",
)
"""Words the Taiwan Chinese output of the model writes in characters that Simplified Chinese also
has, so the character check does not see them. Each one has its own word in Mainland China
(支持, 视频, 软件, 信息, 程序, 服务器, 网络, 文件, 用户, 鼠标, 内存, 默认, 优化, 数据库, 博客), the
words the `zh-CN` prompt already names."""


def _needs_script(source: str) -> bool:
    """A cue with this many kana and kanji has words to translate. A cue of "はい" may come back as
    a single mark."""
    return len(_CJK.findall(source)) >= _MIN_CJK_TO_REQUIRE


def _no_kana(text: str) -> str | None:
    if kana := sorted(set(_KANA.findall(text)) - {_KATAKANA_MIDDLE_DOT}):
        return f"still holds Japanese kana {''.join(kana)}; translate it, or use Latin letters for a name"
    return None


def _english_problem(text: str) -> str | None:
    return _no_kana(text)


def _simplified_problem(text: str) -> str | None:
    if problem := _no_kana(text):
        return problem
    if kanji := japanese_only_chars(text):
        return f"uses Japanese kanji forms {''.join(kanji)}; write Simplified Chinese characters"
    if found := [word for word in _TAIWAN_FORMS_IN_SIMPLIFIED if word in text]:
        return f"uses Taiwan wording {', '.join(found)}; write the Mainland China words"
    return english_tail(text)


def _without_kana(problem: Problem) -> Problem:
    """The check of a target language with the kana check of a Japanese source before it."""

    def check(text: str) -> str | None:
        return _no_kana(text) or problem(text)

    return check


def _middle_dot(text: str) -> str:
    return text.replace(_KATAKANA_MIDDLE_DOT, "·")


_HESITATES = re.compile(r"\W*(?:え[えー]*っ?と(?!て)|えー|うーん|んー|あのー|あの[、…])")
"""A Japanese cue that starts with a hesitation sound. ええ is yes, and あの with no mark after it is
"that", so neither counts, and ええとても is "yes, very"."""


def _unchanged(text: str) -> str:
    return text


_NAME_SAID = frozenset(
    {
        "チャットGPT",
        "クロードコード",
        "クロード",
        "ビジュアルスタジオコード / Visual Studioコード",
        "VSコード",
        "GitHubコパイロット",
        "コパイロット",
    }
)
NAME_TERMS: tuple[JaTerm, ...] = tuple(term for term in JA_TERMS if term.said in _NAME_SAID)
"""The products the speech recognition garbles. Their forms are in Latin letters, so they hold for
every target."""

_SYNC = r"(?<![ァ-ヺーｦ-ﾟ])シンク(?!ロ)"
"""シンク is sync. シンクロ (synchro) and a longer katakana word are not."""
_PERFORCE = (
    JaTerm("シェルブ", "shelve", ("(?i:shell)", "(?i:shelb)"), ("shelves", "shelving", "shelved")),
    JaTerm("スパースストリーム", "sparse stream"),
    JaTerm("ストリーム", "stream", ("(?i:\\bflow\\b)",), ("streams",)),
    JaTerm("ブランチ", "branch", ("(?i:industr)",), ("branches",)),
    JaTerm("ワークスペース", "workspace"),
    JaTerm("チェンジリスト", "changelist", ("(?i:change list)",), ("changelists",)),
    JaTerm("サブミット", "submit", (), ("submitting", "submitted")),
    JaTerm(
        _SYNC,
        "sync",
        ("(?i:\\bsink\\b)",),
        ("syncing", "synced"),
        literal=False,
        hint="シンク (sync)",
    ),
)
"""Perforce words the model mistranslated in P25: シェルブ as shell, ストリーム as an ordinary flow,
ブランチ as an industry. They keep the English word of the product."""
EN_TERMS: tuple[JaTerm, ...] = (*NAME_TERMS, *_PERFORCE)
ZH_CN_TERMS: tuple[JaTerm, ...] = (
    *NAME_TERMS,
    JaTerm("シェルブ", "搁置", ("外壳", "(?i:shell)"), ("shelve",)),
    JaTerm("スパースストリーム", "Sparse Stream"),
    JaTerm("ストリーム", "Stream", (), ("流",)),
    JaTerm("ブランチ", "分支", ("行业",), ("branch",)),
    JaTerm("ワークスペース", "工作区", (), ("workspace",)),
    JaTerm("チェンジリスト", "变更列表", ("更改列表",), ("changelist", "变更清单")),
    JaTerm("サブミット", "提交", ("送出",), ("submit",)),
    JaTerm(_SYNC, "同步", ("水槽",), ("sync",), literal=False, hint="シンク (sync)"),
)
KO_TERMS: tuple[JaTerm, ...] = NAME_TERMS
"""Korean keeps the product names and nothing else: no Korean reader has checked the transliteration
of the Perforce words, and a wrong fixed form is worse than the model's own."""

_NAMES_LATIN = (
    "is written in Latin letters, as its Hepburn romanisation, when it has no other Latin spelling"
)

_EN_WORDING = (
    "- Write plain spoken English, with contractions where a speaker would use them. Use the "
    "software terms English-speaking engineers use (commit, branch, repository, pipeline, "
    "workspace) and the term table below when it names one."
)
_ZH_CN_WORDING = (
    "- Use Mainland China wording, not Taiwan wording: 软件 (not 软体), 视频 (not 影片), 支持 "
    "(not 支援), 源代码 (not 原始码), 服务器 (not 伺服器), 数据 (not 资料), 文件 (not 档案), 用户 "
    "(not 使用者), 界面 (not 介面), 网络 (not 网路), 程序 (not 程式), 默认 (not 预设), 优化 "
    "(not 最佳化), 项目 (not 专案), 设置 (not 设定), 仓库 (not 儲存倉) for a code repository, "
    "调用 (not 呼叫) a function or tool. Use full-width Chinese punctuation."
)
_KO_WORDING = (
    "- Write natural spoken Korean in Hangul with the polite 합니다 endings only, never the 해요 "
    "endings, and keep that style in every cue. Write only Hangul, Latin letters, digits and "
    "punctuation: never kana and never Chinese characters. A product, company or person name is "
    "written in Latin letters."
)

_ENGLISH_NOTES = SummaryNotes(
    "summarize_map_ja_to.md",
    "- Write every field in English, never in Japanese. Never leave kana in a note.\n"
    "- A product, company or tool name stays in Latin letters (パフォース, パーフォース, パフォッシャ and "
    "ビフォ are the product Perforce, P4 is P4, MCP is MCP). A name that has no Latin spelling is "
    "written in Latin letters. Take the name the context gives, not a literal copy of a garbled "
    "sound.",
    "35 words",
    "12 words",
)
_ZH_CN_NOTES = SummaryNotes(
    "summarize_map_ja_to.md",
    "- Write every field in Simplified Chinese as used in Mainland China (简体中文), never in "
    "Japanese and never in Traditional characters. Write each Japanese kanji in its Simplified "
    "form (気 becomes 气, 売 becomes 卖). Never leave kana in a note. Use Mainland wording: 软件, "
    "视频, 支持, 源代码, 服务器, 文件, 用户.\n"
    "- A product, company or tool name stays in Latin letters (パフォース, パーフォース, パフォッシャ and "
    "ビフォ are the product Perforce, P4 is P4, MCP is MCP). A name that has no Latin spelling is "
    "written in Chinese characters. Take the name the context gives, not a literal copy of a "
    "garbled sound.",
    "60 Chinese characters",
    "20 Chinese characters",
)
_KO_NOTES = SummaryNotes(
    "summarize_map_ja_to.md",
    "- Write every field in Korean (한국어) in Hangul, never in Japanese and never with Chinese "
    "characters. Never leave kana in a note.\n"
    "- A product, company or tool name stays in Latin letters (パフォース, パーフォース, パフォッシャ and "
    "ビフォ are the product Perforce, P4 is P4, MCP is MCP). A name that has no Latin spelling is "
    "written in Latin letters. Take the name the context gives, not a literal copy of a garbled "
    "sound.",
    "60 Korean characters",
    "20 Korean characters",
)

_EN_EXAMPLE = (
    '{"translations": [{"id": 7, "text": "[[7]]Last month, I did something a bit [[8]]outrageous."}, '
    '{"id": 9, "text": "I shipped 2,000 PRs."}]}'
)
_ZH_CN_EXAMPLE = (
    '{"translations": [{"id": 7, "zh": "[[7]]上个月，我做了一件有点[[8]]离谱的事。"}, '
    '{"id": 9, "zh": "我提交了 2,000 个 PR。"}]}'
)
_KO = WIDE_TARGETS["ko"]

_COMPANY = (JaTerm("東洋テクニカ", "Toyo Corporation"),)
"""A spelling of the company's name that the speech recognition writes and the default glossary
does not list."""


def _product_terms(branch: JaTerm, workflow: str) -> tuple[JaTerm, ...]:
    """The product names, the Perforce words that keep their English, and the fixed word of the
    language for a branch and a workflow."""
    shelve, sparse, stream, _, _, changelist, _, _ = _PERFORCE
    return (
        *NAME_TERMS,
        *_COMPANY,
        shelve,
        sparse,
        stream,
        changelist,
        branch,
        JaTerm("ワークフロー", workflow),
    )


def _branch(word: str, *avoid: str) -> JaTerm:
    return JaTerm("ブランチ", word, ("(?i:industr)", *avoid))


@dataclass(frozen=True, slots=True)
class _Wide:
    """What a Japanese talk adds to the row of a target written in words: the software terms its
    engineers use, the most characters of translation per Japanese character, the fixed word for a
    branch and a workflow, and `also`, the rules a Japanese talk needs beyond the language's own."""

    code: str
    terms: str
    most_per_ja_char: float
    branch: JaTerm
    workflow: str
    also: str = ""


def _latin_script(name: str) -> str:
    return (
        f"- Write {name} only. Never leave a kana or a kanji in the translation: a name that has "
        f"no usual {name} spelling is written in Latin letters."
    )


def _own_script(name: str, script: str) -> str:
    return (
        f"- Write {name} in {script}. Never leave a kana or a kanji in the translation. Product, "
        "company and person names stay in Latin letters."
    )


_KEEPS_NAMES = (
    "- Translate every Japanese word except names, product names and technical terms that are "
    "normally written in Latin letters. Do not leave Japanese words or kana in the <<NAME>>."
)


def _wide_route(row: _Wide) -> TargetRoute:
    target = WIDE_TARGETS[row.code]
    name = target.name
    style = " ".join(part for part in (target.style_for("Japanese"), row.also) if part)
    return TargetRoute(
        rules=_rules(
            _own_script(name, target.script) if target.script else _latin_script(name),
            _names(name, _NAMES_LATIN),
            target.link,
            _spoken(target.spoken_name, style, row.terms),
        ),
        leftover=_KEEPS_NAMES,
        example=target.example,
        density=Density(row.most_per_ja_char, 8, 0.3),
        problem=_without_kana(target.problem),
        needs_script=_needs_script,
        clean=_middle_dot,
        clean_from_source=target.clean_from_source(_HESITATES),
        terms=_product_terms(row.branch, row.workflow),
        notes=SummaryNotes(
            _ENGLISH_NOTES.file,
            _swap(_ENGLISH_NOTES.rule, "field in English", f"field in {name}"),
            target.point_limit,
            target.topic_limit,
        ),
        on_failure=OnFailure.LEAVE_EMPTY,
        experimental=True,
        screen=Screen(LINE_COLUMNS, target.fonts),
    )


def _spoken(name: str, address: str, terms: str) -> str:
    return (
        f"- Write natural spoken {name}. {address} Use the software terms {terms} and the term "
        "table below when it names one."
    )


_WIDE = (
    _Wide(
        "es",
        "Spanish-speaking engineers use (commit, pipeline, repositorio)",
        5.0,
        _branch("rama"),
        "flujo de trabajo",
    ),
    _Wide(
        "fr",
        "French engineers use (commit, pipeline, dépôt)",
        5.8,
        _branch("branche"),
        "workflow",
    ),
    _Wide(
        "de",
        "German engineers use (Commit, Pipeline, Repository)",
        5.1,
        _branch("Branch", "Branche"),
        "Workflow",
        also="A branch of Perforce or Git is a Branch, never a Branche, which is an industry.",
    ),
    _Wide(
        "pt",
        "Brazilian engineers use (commit, pipeline, repositório)",
        5.0,
        _branch("branch"),
        "fluxo de trabalho",
    ),
    _Wide(
        "it",
        "Italian engineers use (commit, pipeline, repository)",
        4.9,
        _branch("branch"),
        "flusso di lavoro",
    ),
    _Wide(
        "ru",
        "Russian engineers use (коммит, пайплайн, репозиторий)",
        4.7,
        _branch("ветка"),
        "рабочий процесс",
        also="Put the subject of a sentence in the nominative: a Japanese topic marked with は is "
        "usually that subject, not a genitive. Decline a term of the table as the sentence needs.",
    ),
    _Wide(
        "vi",
        "Vietnamese engineers use (commit, pipeline, kho mã nguồn)",
        4.5,
        _branch("nhánh"),
        "quy trình làm việc",
    ),
    _Wide(
        "th",
        "Thai engineers use (commit, pipeline, repository)",
        4.2,
        _branch("branch"),
        "เวิร์กโฟลว์",
    ),
    _Wide(
        "id",
        "Indonesian engineers use (commit, pipeline, repositori)",
        5.3,
        _branch("branch"),
        "alur kerja",
    ),
)

ROUTES = MappingProxyType(
    {
        "en": TargetRoute(
            rules=_rules(
                "- Write English only. Never leave a kana or a kanji in the translation: a name "
                "that has no usual English spelling is written in Latin letters.",
                _names("English", _NAMES_LATIN),
                '"in order to solve this problem" or "therefore"',
                _EN_WORDING,
            ),
            leftover=(
                "- Translate every Japanese word except names, product names and technical terms "
                "that are normally written in Latin letters. Do not leave Japanese words or kana "
                "in the <<NAME>>."
            ),
            example=_EN_EXAMPLE,
            density=Density(4.2, 8, 0.3),
            problem=_english_problem,
            needs_script=_needs_script,
            clean=_unchanged,
            terms=EN_TERMS,
            notes=_ENGLISH_NOTES,
            on_failure=OnFailure.LEAVE_EMPTY,
        ),
        "zh-CN": TargetRoute(
            rules=_rules(
                "- Write every Japanese kanji in its Simplified form as used in Mainland China "
                "(気 becomes 气, 売 becomes 卖, 続 becomes 续, 圧 becomes 压). Never "
                "use Traditional characters, and never leave a kana or a kanji that only Japanese "
                "uses in the translation.",
                _names(
                    "Mainland China",
                    "is spelled in Simplified Chinese characters when it has no Latin spelling",
                ),
                "为了解决这个问题 or 因此",
                _ZH_CN_WORDING,
            ),
            leftover=(
                "- Translate every Japanese word except names, product names and technical terms "
                "that are normally written in Latin letters. Do not leave Japanese words or kana "
                "in the <<NAME>>."
            ),
            example=_ZH_CN_EXAMPLE,
            density=Density(1.4, 8, 0.15),
            problem=_simplified_problem,
            needs_script=_needs_script,
            clean=_middle_dot,
            terms=ZH_CN_TERMS,
            notes=_ZH_CN_NOTES,
            on_failure=OnFailure.LEAVE_EMPTY,
        ),
        "ko": TargetRoute(
            rules=_rules(
                "- Write Korean in Hangul only. Never leave a kana or a kanji in the translation, "
                "and never write a Chinese character.",
                _names("Korean", _NAMES_LATIN),
                _KO.link,
                _KO_WORDING,
            ),
            leftover=(
                "- Translate every Japanese word except names, product names and technical terms "
                "that are normally written in Latin letters. Do not leave Japanese words or kana "
                "in the <<NAME>>."
            ),
            example=_KO.example,
            density=Density(1.9, 8, 0.3),
            problem=_without_kana(_KO.problem),
            needs_script=_needs_script,
            clean=_middle_dot,
            clean_from_source=_KO.clean_from_source(_HESITATES),
            terms=KO_TERMS,
            notes=_KO_NOTES,
            on_failure=OnFailure.ENGLISH_PIVOT,
            experimental=True,
        ),
        **{row.code: _wide_route(row) for row in _WIDE},
    }
)
