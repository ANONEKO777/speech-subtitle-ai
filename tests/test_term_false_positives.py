"""Correcting with term lists leaves ordinary text alone.

The texts are the verifier's corpus of ordinary lines about game making and anime
(`fixtures/term_fp`) and the app's own READMEs, guides and interface strings, each checked with a
realistic list of about twenty terms for its language. None of them is a wrong rendering of a
listed term, so no line may change. A miss with weak evidence may still be offered as a
suggestion, and the count of those is printed by `python tests/test_term_false_positives.py`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from backend.core import term_fix
from backend.core.languages import get
from backend.core.model import Cue
from backend.core.source_langs import get_source
from backend.core.translate import GlossaryEntry
from backend.llm.client import Message

ROOT = Path(__file__).resolve().parent.parent
CORPUS = Path(__file__).resolve().parent / "fixtures" / "term_fp"


def _entries(pairs: Sequence[tuple[str, str]]) -> tuple[GlossaryEntry, ...]:
    return tuple(GlossaryEntry(term, zh, listed=True) for term, zh in pairs)


GAME_AND_ANIME_ZH = _entries(
    [
        ("King Dedede", "帝帝帝大王"),
        ("Waddle Dee", "瓦豆魯迪"),
        ("Meta Knight", "魅塔騎士"),
        ("Kirby", "卡比"),
        ("Unity", "Unity"),
        ("Unreal Engine", "Unreal Engine"),
        ("Blueprint", "藍圖"),
        ("Shader", "著色器"),
        ("Prefab", "預製物件"),
        ("Rigidbody", "剛體"),
        ("Collider", "碰撞體"),
        ("Material", "材質球"),
        ("Particle System", "粒子系統"),
        ("Level Design", "關卡設計"),
        ("Render Pipeline", "渲染管線"),
        ("Game Engine", "遊戲引擎"),
        ("Animator", "動畫控制器"),
        ("Demon Slayer", "鬼滅之刃"),
        ("Attack on Titan", "進擊的巨人"),
        ("Fullmetal Alchemist", "鋼之鍊金術師"),
        ("One Piece", "航海王"),
        ("Spirited Away", "神隱少女"),
        ("Your Name", "你的名字"),
    ]
)
GAME_AND_ANIME_JA = _entries(
    [
        ("King Dedede", "デデデ大王"),
        ("Waddle Dee", "ワドルディ"),
        ("Meta Knight", "メタナイト"),
        ("Kirby", "カービィ"),
        ("Unity", "Unity"),
        ("Unreal Engine", "アンリアルエンジン"),
        ("Blueprint", "ブループリント"),
        ("Shader", "シェーダー"),
        ("Prefab", "プレハブ"),
        ("Rigidbody", "リジッドボディ"),
        ("Collider", "コライダー"),
        ("Material", "マテリアル"),
        ("Particle System", "パーティクルシステム"),
        ("Level Design", "レベルデザイン"),
        ("Game Engine", "ゲームエンジン"),
        ("Physics Engine", "物理エンジン"),
        ("Demon Slayer", "鬼滅の刃"),
        ("Attack on Titan", "進撃の巨人"),
        ("Fullmetal Alchemist", "鋼の錬金術師"),
        ("Spirited Away", "千と千尋の神隠し"),
    ]
)
GAME_AND_ANIME_EN = _entries(
    [
        ("デデデ大王", "King Dedede"),
        ("ワドルディ", "Waddle Dee"),
        ("メタナイト", "Meta Knight"),
        ("カービィ", "Kirby"),
        ("Unity", "Unity"),
        ("アンリアルエンジン", "Unreal Engine"),
        ("ブループリント", "Blueprint"),
        ("シェーダー", "Shader"),
        ("プレハブ", "Prefab"),
        ("リジッドボディ", "Rigidbody"),
        ("コライダー", "Collider"),
        ("マテリアル", "Material"),
        ("パーティクルシステム", "Particle System"),
        ("レベルデザイン", "Level Design"),
        ("ゲームエンジン", "Game Engine"),
        ("物理エンジン", "Physics Engine"),
        ("鬼滅の刃", "Demon Slayer"),
        ("進撃の巨人", "Attack on Titan"),
        ("鋼の錬金術師", "Fullmetal Alchemist"),
        ("千と千尋の神隠し", "Spirited Away"),
        ("ワンピース", "One Piece"),
        ("君の名は。", "Your Name"),
    ]
)

_STRING = re.compile(r'^\s*"[\w.-]+":\s*"(.+)",?\s*$')


def _catalog(code: str) -> list[str]:
    folder = ROOT / "app" / "src" / "i18n" / "catalog" / code
    found = (
        " ".join(m.group(1).replace("\\n", " ").split())
        for path in sorted(folder.glob("*.ts"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if (m := _STRING.match(line))
    )
    return [text for text in found if text]


def _lines(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


TEXTS: dict[str, tuple[str, str, tuple[GlossaryEntry, ...], Callable[[], list[str]]]] = {
    "zh": (
        "zh-TW",
        "en",
        GAME_AND_ANIME_ZH,
        lambda: [
            *_lines(CORPUS / "corpus_zh.txt"),
            *_lines(ROOT / "README.zh-TW.md"),
            *_lines(ROOT / "README.zh-CN.md"),
            *_lines(ROOT / "docs/GUIDE.zh-TW.md"),
            *_lines(ROOT / "docs/GUIDE.zh-CN.md"),
            *_catalog("zh-TW"),
            *_catalog("zh-CN"),
        ],
    ),
    "ja": (
        "ja",
        "en",
        GAME_AND_ANIME_JA,
        lambda: [
            *_lines(CORPUS / "corpus_ja.txt"),
            *_lines(ROOT / "README.ja.md"),
            *_lines(ROOT / "docs/GUIDE.ja.md"),
            *_catalog("ja"),
        ],
    ),
    "en": (
        "en",
        "ja",
        GAME_AND_ANIME_EN,
        lambda: [
            *_lines(CORPUS / "corpus_en.txt"),
            *_lines(ROOT / "README.md"),
            *_lines(ROOT / "docs/GUIDE.md"),
            *_catalog("en"),
        ],
    ),
}


def _model(answer: str) -> Callable[[Sequence[Message], float], str]:
    """A model that answers every question with `answer` and returns every line it is shown as
    it was, the worst a model can do for one answer."""

    def chat(messages: Sequence[Message], temperature: float) -> str:
        body = json.loads(messages[1]["content"])
        if "questions" in body:
            answers = [{"id": q["id"], "answer": answer} for q in body["questions"]]
            return json.dumps({"answers": answers}, ensure_ascii=False)
        lines = [{"id": ln["id"], "text": ln["translation"]} for ln in body["lines"]]
        return json.dumps({"lines": lines}, ensure_ascii=False)

    return chat


def _naming(entries: Sequence[GlossaryEntry]) -> str:
    """A line of talk that says every listed term."""
    return " ".join(e.term for e in entries)


def _run(key: str, talk: str, answer: str) -> tuple[term_fix.FixReport, list[Cue]]:
    target, source, entries, texts = TEXTS[key]
    lang = get(target)
    cues = [Cue(i, i * 1000, i * 1000 + 900, talk, text, source) for i, text in enumerate(texts())]
    report = term_fix.correct(
        cues,
        entries,
        _model(answer),
        lang,
        get_source(source).toward(lang),
        auto=True,
        sleep=lambda s: None,
    )
    return report, cues


def _changed(report: term_fix.FixReport, cues: Sequence[Cue]) -> list[tuple[str, str]]:
    after = term_fix.apply(cues, report)
    return [(c.zh, a.zh) for c, a in zip(cues, after, strict=True) if c.zh != a.zh]


@pytest.mark.parametrize("key", list(TEXTS))
def test_ordinary_text_whose_talk_names_no_term_never_changes(key: str) -> None:
    report, cues = _run(key, "", "yes")

    assert _changed(report, cues) == []
    assert report.looked == 0


@pytest.mark.parametrize("key", list(TEXTS))
def test_a_model_that_says_no_stops_every_change_even_when_the_talk_names_every_term(
    key: str,
) -> None:
    _, _, entries, _ = TEXTS[key]
    report, cues = _run(key, _naming(entries), "no")

    assert _changed(report, cues) == []


if __name__ == "__main__":
    print("texts  lines  quiet:changed  quiet:offered  named+no:changed  named+no:offered")
    for key in TEXTS:
        quiet, cues = _run(key, "", "yes")
        named, _ = _run(key, _naming(TEXTS[key][2]), "no")
        print(
            f"{key:5}  {len(cues):5}  {len(_changed(quiet, cues)):13}"
            f"  {sum(f.suggested for f in quiet.fixes):13}"
            f"  {len(_changed(named, cues)):16}  {sum(f.suggested for f in named.fixes):16}"
        )
        for fix in quiet.fixes:
            print(f"    offered: {fix.before}  ->  {fix.after}")
