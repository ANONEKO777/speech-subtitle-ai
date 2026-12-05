# Plan: Chinese videos as a source, translated into English or Japanese

Status: wave Z1 (the backend) is built, see the last section. The plan was written 2026-11-26 from a read-only exploration of `main` (every claim below about the code was read from it; claims about model behavior are marked as unmeasured).

## Goal

A person picks a video with Mandarin speech, and the app produces well-timed subtitles in the original Chinese plus a translation into English or into Japanese, with the same summary, editor, exports and burn-in it has for English and Japanese videos. Chinese is not a target here: a Chinese source translated to Traditional or Simplified Chinese is script conversion, not translation, and is excluded.

The audience (the operator, 2026-11-26) is mainly foreigners who watch Chinese videos and need them translated into their own language. The Chinese line is shown in Traditional characters by default, with no change of wording: the app cannot know whether a video was made in Taiwan or in mainland China, so it converts the characters only and never rewrites terms into Taiwan usage.

Today Chinese is not an accepted source. Language detection counts only Japanese and English, so Chinese speech returns "no guess".

## What the exploration found

The design already has the seam. A source language is one row in `backend/core/source_langs.py`, with per-target routes in `backend/core/ja_routes.py` and `target_routes.py`, and Japanese to English already ships that way. A `zh` row with an `en` route and a `ja` route expresses both pairs. Two corrections to earlier assumptions: pure Japanese uses whisper `large-v3-turbo` with `-l ja` (Qwen3-ASR is pinned only for the mixed Japanese and English source), and nothing tied to the Traditional Chinese target (`zh_tw.py`, Taiwan wording) is touched by a Chinese source.

The three real coupling points are these.

1. **Checks that assume a spaced or kana source.** The "must contain a translated script" check counts source words, so Chinese never requires one. The Japanese-output check accepts any ideograph and only demands kana when the English text has more than 5 words, so a reply that copies the Chinese into the Japanese line would pass. Length limits are measured in source characters and nobody has measured English or Japanese per Chinese character. The route object already has the fields to fix this (`needs_script`, `problem`, `density`). The Simplified-versus-Japanese test must use JIS membership, not the Simplified-only set, because characters such as 国, 学 and 会 are valid in both.
2. **ASR language and script are unmeasured, and unspaced handling turns on only through the row.** An unknown language code counts as spaced, so whisper's Chinese tokens would merge into one word (the bug P22 found for Japanese). The repository says nothing about whether whisper or Qwen3 writes Simplified or Traditional Chinese, nothing about whether CrispASR accepts `-l zh`, and nothing about which languages the forced aligner covers.
3. **Closed sets and the default target.** The frontend `SourceLang` type is closed and turns an unknown code into `en`. `zh-TW` is the default target in five places (`Settings`, `Request`, `JobBody`, `JobOptions`, the CLI), so a Chinese job without a target gets a 422. Cue breaking in `unspaced.py` is shaped by Japanese particles and endings, so every cut between two Chinese characters costs the same and a cue can split inside a word.

## Decisions (my recommendation; say so if you want another)

1. **Engine: start with whisper `large-v3-turbo` and `-l zh`.** It adds no model, registry row, licence or download, works on every profile including CPU and Mac, and is how Japanese works. Qwen3-ASR stays a measured alternative: it would make Chinese 24 GB-only with no CPU path. The choice is made by experiment E1 below, as P22 chose for Japanese, not by assumption.
2. **A default target per source.** Replace the `zh-TW` constant in five places with one function, `default_target(source)`: `zh-TW` for English and Japanese sources (unchanged), `en` for a Chinese source. The target picker lists only the targets a source allows. This is the domain model change that makes the rest simple.
3. **A `zh` source row** with `targets = {en, ja}`, `CueRules(unspaced=True)` with values from experiment E3 (starting guess: the Japanese values), its own source prompt (Chinese fillers such as 嗯, 呃, 那个, 就是, 然后, dropped subjects, names), routes to English and to Japanese in a new `zh_routes.py` modeled on `ja_routes.py`, with route-level `needs_script`, `problem` and `density`. Failure fallback for Chinese to Japanese: leave the line empty or pivot through the Chinese-to-English route, decided in Z1 by measurement. A Chinese summary prompt per target (`summarize_map_zh_to.md`), because today's summary prompts are English-only or hard-code Japanese.
4. **Chinese cue breaking.** Add function-word and conjunction hints (的, 了, 但是, 因为, 所以 and the Traditional forms) as a hook in `unspaced._boundary` that does nothing for Japanese, so Japanese output stays byte-identical, proven by the existing test and a before and after run.
5. **Source script (decided by the operator).** The Chinese line is Traditional by default, characters only. After recognition and before cue building and translation, text the engine wrote in Simplified characters is converted to Traditional with a character-level converter, and text already in Traditional passes through unchanged. No Taiwan wording is applied (`zh_tw.py` term tables stay out of this path). A switch keeps the text as recognized for a person who wants it. The converter I propose is OpenCC with the plain `s2t` configuration, which maps characters (with phrase lists only to choose between several Traditional forms of one Simplified character) and does not change vocabulary, unlike its regional `s2tw` and `s2twp` configurations. That description is from my own knowledge and must be checked in E2, together with the licence (OpenCC is Apache-2.0 as far as I know, also unverified) and a pure Python port so there is no native build on Windows or Mac. One-to-many characters (for example 发, 后, 干, 里) are the known error source, so E2 measures the converter's mistakes on real text.
6. **Detection is a convenience, not a gate.** A Chinese project works with the language picked by hand. Recognising Chinese is a later wave (Z3): `LANGUAGES` grows beyond the mixed source's two members, `Sample.clear` and `decide` change, the frontend `Detection` type generalizes, and Chinese versus Japanese confusion on short pieces is measured first.
7. **Out of scope:** Cantonese and other dialects, Chinese and English code-switching talks (the mixed path rejects Simplified characters today), Chinese as a target, speaker labels.

## Waves (each a PR with an independent verifier; Z0 changes no product code)

- **Z0, experiments (needs your OK to download test audio).** On a GPU, one model at a time. E1: Mandarin CER, real-time factor and VRAM for whisper turbo (`-l zh`) and Qwen3-ASR with and without the forced aligner, whether CrispASR accepts `-l zh`, and the script and punctuation each writes. E2: what script whisper (and Qwen3-ASR) writes for Taiwanese and for mainland Mandarin, whether an initial prompt moves whisper to Traditional characters, and the error rate of the Simplified to Traditional conversion on real text (converter chosen and licence checked first). E3: Mandarin speech rate in characters per second, cue-size values, and English and Japanese output length per Chinese character, from real translations. E4: whisper's language id on 5 second pieces for Chinese versus Japanese versus Korean. Output is a decision document with numbers, like `docs/P22-japanese-asr-decision.md`.
- **Z1, backend.** `default_target(source)`, the Traditional-characters conversion of the Chinese line (a switch, default on), the `zh` row, `zh_routes.py`, prompts, checks, cue break hook, summary prompts, CLI (`--source-lang zh --lang en`), tests and mutants, a structure check that every source row has a route per allowed target.
- **Z2, frontend.** `SourceLang` gains `zh`, label, tag and note ("Chinese: subtitles in English or Japanese"), the target picker filtered by source, the export names (`<video>.zh.srt`), library tag. Do this after i18n wave W2 so the strings go straight into the catalog instead of the old table.
- **Z3, detection (optional).** As in decision 6.
- **Z4, quality pass.** End to end on real clips in the real window, you read the Chinese to English and Chinese to Japanese output, fix recurring mistakes through a term table as P25 and P30 did, check the Chinese source line in the burned-in subtitle (the font must be a Chinese font on Windows and on macOS), update README, SPEC and the feature docs ("Only English and Japanese are recognized" stops being true).

## Test audio and quality

The repository has no Chinese audio (only an English test clip and the demo video). For measurement I propose public read-speech sets with open licences, to be checked before use and downloaded only with your OK: Mozilla Common Voice (zh-TW, CC0), FLEURS (Mandarin, CC BY 4.0) and AISHELL-1 (Apache-2.0). These licence names come from my own knowledge and are not verified here. For long-form behavior (cues, summary, translation) I need one or two Chinese talks, ideally yours, because anything I pick must be legal to keep next to the repository and a private clip need not be. Quality has no ground truth beyond CER for Chinese ASR, so translation quality is judged by structural checks (the P25 harness pattern) plus you reading samples.

## Risks

- Whisper may write Simplified characters for a Taiwanese speaker, and may drop punctuation (unmeasured).
- Qwen3-8B may turn product names into Chinese transliterations that the English and Japanese output should write in Latin letters or katakana. The glossary and the term table are the existing levers.
- Chinese to Japanese passes through a model pair never evaluated for it. The length and script checks are the safety net, and the fallback is a decision, not a guess.
- The i18n program also edits `app/src/api/sourceLang.ts`. Z2 waits for it to avoid a conflict. The i18n plan's statement that the app takes "Japanese or English in" must be updated when Chinese ships.

## Answered by the operator (2026-11-26)

1. **Audience.** Foreigners who watch Chinese videos and need translation into their own language. Chinese subtitles default to Traditional characters, with no wording change. The first targets stay English and Japanese. Because the audience is foreign, the app's own interface language matters too: the i18n default flips from `zh-TW` to `auto` in W5, as the i18n plan says.
2. **Downloading test audio.** Approved. Licences are checked first (see above).
3. **Long sample.** The operator will provide a Taiwanese Chinese talk.

## What is still open

The operator's talk file, and which further target languages (beyond English and Japanese) foreign viewers need later. The route table is per target, so a new target is one more route, not a redesign. Z0 can start now with the public sets, and the operator's talk joins it when it arrives.

## Wave Z1 as built (2026-12-05)

The backend takes Chinese as a source. The window offers no Chinese choice yet: `GET /api/languages` now lists `zh` with its `default_target` and targets, and the window keeps its own closed list of sources (checked in the real window).

- `default_target(source)` replaces the `zh-TW` constants: `en` for `zh`, `zh-TW` for the others.
- Simplified writing in the recognised text is rewritten in Traditional characters (`opencc-purepy`, `s2tw`, keeping 台) before it is cut into cues. A character is rewritten only where the writing around it is Simplified, so speech the recogniser already wrote in Traditional characters passes unchanged. `segments.json` keeps the recogniser's own characters. `--keep-script` (`keep_script` in a job) switches the rewrite off. A project does not remember it, so every job has to say it.
- With no engine named, `zh` runs on Qwen3-ASR on the 24 GB profile when its files are installed, and on whisper.cpp large-v3-turbo elsewhere. The Mac 32 GB profile does not prefer Qwen3, because nobody has measured it.
- English and Japanese jobs, mixed ones included, keep their request bytes and output files: compared between `main` and the branch over all 27 language pairs with a scripted model server (81 runs, 3556 requests, 982 files, no difference).
- A Chinese talk caps a translation reply at 2048 tokens and sends a rejected reply back to the model only up to 1500 characters.
- A cancelled job asks the model nothing more. The request already in flight still finishes.
- When no reply for the notes of a part passes the language check, a Chinese talk keeps the last reply if its notes are mostly in the target language, and marks the summary as degraded. Notes written in Chinese are refused as before.
- A queue row of an English or Japanese job can be read by the release before this one.

### Real runs (one Windows machine, 24 GB card, Idle priority, Qwen3-8B q4_k_m)

Public clip: 15 FLEURS Mandarin test sentences (`google/fleurs`, CC BY 4.0) joined with short silences, 180 s.

| engine | character error rate | cues | cues with no English | cues with no Japanese | time to English |
|---|---|---|---|---|---|
| Qwen3-ASR | 16.3% raw, 7.2% without the bracketed Latin names the readers do not say | 29 | 0 | 0 | 172 s |
| whisper large-v3-turbo (`--engine whispercpp`) | 15.8% raw | 26 | 0 | not run | 100 s |

Most of what is left of the 7.2% is a number written in Chinese numerals where the reference has digits. No cue was over 14 characters a second, under 1 s or over 7 s.

A six minute stretch of a Taiwanese talk (private, not in the repository, no reference text): 80 cues on Qwen3-ASR, none over 14 characters a second, under 1 s or over 7 s. Recognition took 22 s, English 71 s, Japanese 86 s. One cue of 80 has no English: the model leaves a Chinese word in it on every attempt. All 80 have Japanese.

The first run showed three faults that are fixed. Japanese hesitation sounds in cues that say more went from 8 to 1 of 80 (the last count applies the final clean-up to the replies of the final prompt). One spoken English clause that stayed untranslated in Japanese is now translated. Two English cues no longer have a space before the full stop.

### After the independent check

The check found that Japanese from a 361 s public recording (Wikimedia Commons, CC BY-SA 3.0) ended as a failed job: at the translate step on one recognition, at the summary step on the other. Both steps were replayed on the saved recognitions with the fixes. The translate step finishes with 4 of 67 cues left without Japanese. The summary is written and marked as degraded. The public FLEURS clip into Japanese on Qwen3-ASR ran end to end in 53 s: 29 cues, none without Japanese, with one English word left inside a Japanese cue.

### Defects that remain

- Recognition garbles English product and company names spoken inside Chinese, and both translations carry the garble.
- A translation sometimes repeats or moves words between two neighbouring cues.
- The English sometimes keeps a stammer. A dimension with fractions in the public clip came out wrong in both targets.
- Japanese has ungrammatical and Chinese-sounding sentences often enough that it stays marked experimental.
- Line breaks rest on a short list of words. In the public clip one word was split over two lines (Qwen3) and one over two cues (whisper).
- The two-language subtitle file of a Chinese talk in Japanese is named `bilingual.en-ja.ass`: the name follows the target alone, as it does today for a Japanese talk in Korean.
- An English recording sent as `zh` is not refused by Qwen3. It comes back in English.
- Text with no character that only Simplified writing uses is left as it is, so a very short Simplified talk can stay Simplified. A surname is protected from the rewrite only for 范 and 余 before a title.
- A queue row of a Chinese job with the switch on cannot be read by the release before this one.

### For wave Z2

- The window must learn the source `zh` before anything can put a Chinese project in its folder. Today, importing the video of such a project with English selected recognises it again as English and replaces `segments.json` and `subs.en.json`, which holds the English translation of the Chinese. Adding a language to such a project in the player does the same and removes both files before the new run writes them, and cancelling does not bring them back.
- Take the default target from `default_target` in `GET /api/languages`.
- Send `keep_script` with every job when the switch is on.

### Not measured

The CPU and 16 GB or smaller profiles, a Mac, a whole talk of normal length, and the packaged sidecar's conversion.
