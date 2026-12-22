# Plan: Chinese videos as a source, translated into English or Japanese

Status as of 2026-12-22: waves Z0, Z1, Z2 and Z3 are built and merged, and shipped in 0.2.0. There is no record of Z4 (the quality pass). Z0: merged 2026-11-26 (`docs/ZH-ASR-DECISION.md`). Z1: merged 2026-12-06. Z3: merged 2026-12-06 (the backend part of detection). Z2: merged 2026-12-08, and with it the window sends `offer_chinese: true` (`app/src/api/detect.ts`). `git tag --contains` lists `v0.2.0` for the Z1, Z2 and Z3 merges. I searched `docs/` and `git log --grep Z4` for a Z4 record, such as you reading Chinese to English and Chinese to Japanese output on real clips or a check of the burned-in Chinese font on Windows and macOS, and found none. The Z4 item "update README, SPEC and the feature docs" is partly visible: the README and `docs/SPEC.md` now list Chinese as a video language. The plan was written 2026-11-26 from a read-only exploration of `main` (every claim below about the code was read from it; claims about model behavior are marked as unmeasured).

Update 2026-12-10: Chinese videos as a source are in version 0.2.0 (the first public version, published 2026-12-10): the backend, the window choice, automatic detection, and translation into English and into Japanese (experimental). The plan below is kept as it was written. Sentences such as "Today Chinese is not an accepted source" describe 2026-11-26, not now.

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
- Text with no character that only Simplified writing uses is left as it is, so a very short Simplified talk can stay Simplified. A surname is protected from the rewrite only for 范, 余, 涂, 于, 游, 朴 and 郁, after 姓 (but not in a noun that ends in 姓, such as 百姓 or 大姓) or before a title (先生, 小姐, 老師 and the like). Other surnames may still be changed.
- A queue row of a Chinese job with the switch on cannot be read by the release before this one.

### For wave Z2

- The window must learn the source `zh` before anything can put a Chinese project in its folder. Today, importing the video of such a project with English selected recognises it again as English and replaces `segments.json` and `subs.en.json`, which holds the English translation of the Chinese. Adding a language to such a project in the player does the same and removes both files before the new run writes them, and cancelling does not bring them back.
- Take the default target from `default_target` in `GET /api/languages`.
- Send `keep_script` with every job when the switch is on.

### Not measured

The CPU and 16 GB or smaller profiles, a Mac, a whole talk of normal length, and the packaged sidecar's conversion.

## Wave Z3 as built, backend part (2026-12-05)

Automatic detection can now answer `zh`, only to a caller that asks for it. `POST /api/languages/detect` takes `offer_chinese` (default false). Without it `detected`, `suggested`, `confidence`, `sure`, `shares` and `clear` are what they were, so today's window, which never sends it and would show an unknown code as English, behaves as before. The raw tag of each piece in `samples` was already `zh` where Whisper named it.

### The rule

The 24 pieces of 5 s and the two filters (probability 0.5, speech 0.5 s) are the ones Japanese and English use. With `offer_chinese` the pieces clear in Chinese, Japanese or English are counted (`with_chinese` in `backend/core/language_detect.py`):

| Chinese share of those pieces | answer |
|---|---|
| fewer than 3 pieces, or under 0.15 | the Japanese and English answer, unchanged |
| 0.15 to 0.5 | the same language, but `confidence` is its share of all three, so it is not sure. A `ja+en` answer stays as it was |
| over 0.5 | `zh`, sure from 0.9 |

0.15 and 0.9 are the lines the detector already uses for a second language and for a sure answer. Chinese must be more than half because no source language holds Chinese and another one.

### Measured

RTX 4090, Idle priority, whisper large-v3-turbo b5454, 88 files, each with the 24 pieces the detector takes. Public recordings from Wikimedia Commons (CC0, CC BY, CC BY-SA, GFDL or public domain), the FLEURS test split (CC BY 4.0), talks spliced from FLEURS utterances in blocks of about 30 s, Windows speech voices reading invented sentences, and ffmpeg noise. No recording is in the repository; the 35 from Wikimedia Commons are listed with licence and hash in `docs/zh-detect-sources.tsv`. "Before" is the Z1 branch.

| material | files | Chinese share of the clear pieces | before | with Chinese offered |
|---|---|---|---|---|
| Mandarin recordings (spoken articles, a poem, two conference talks of 28 and 90 minutes, speakers with Yunnan and Henan accents) | 11 | 0.92 to 1.00 | no guess | `zh`, sure |
| Mandarin from FLEURS and two Taiwan Mandarin voices, one reading sentences with English terms | 3 | 1.00 | no guess | `zh`, sure |
| Mandarin under orchestral music, under noise, or three minutes followed by music | 3 | 0.93 to 1.00 | no guess | `zh`, sure |
| A Wikimania talk from Taiwan, mostly Chinese with English parts | 1 | 0.79 | `en`, sure, from 5 pieces | `zh` 0.79, not sure |
| English (spoken articles, an interview, FLEURS, two voices, two Wikimania talks given in English about languages of Taiwan) | 9 | 0.00 | `en`, sure | unchanged |
| Japanese (spoken articles, FLEURS) | 4 | 0.00 | `ja`, sure | unchanged |
| Japanese and English spliced, with 0, 10 or 20% Chinese | 6 | 0.00 to 0.33 | `ja+en` or `ja` | unchanged |
| Chinese spliced into English or Japanese, 5 and 10% | 4 | 0.04 to 0.08 | `en` or `ja`, sure | unchanged |
| the same, 20 to 50% | 8 | 0.22 to 0.48 | `en` or `ja`, sure | same language, 0.52 to 0.78, not sure |
| the same, 60 to 80% | 6 | 0.62 to 0.73 | `en` or `ja` (0.83 to 1.00) | `zh`, 0.62 to 0.73, not sure |
| the same, 90 and 95%, and Chinese with 10% Korean | 5 | 0.91 to 1.00 | no guess | `zh`, sure |
| Cantonese (10 minutes of FLEURS, two spoken articles, one speaker of Siyi Yue) | 4 | 0.95 to 1.00 | no guess | `zh`, sure |
| Cantonese spliced with Mandarin | 3 | 1.00 | no guess | `zh`, sure |
| 80% Cantonese, 20% English | 1 | 0.67 | `en`, sure | `zh` 0.67, not sure |
| Dongping and Laiwu dialects, two Min Dong readings, one Hakka speaker | 5 | 0.92 to 1.00 | no guess | `zh`, sure |
| Penang Hokkien | 1 | 0.17 | `en`, sure, from 5 pieces | `en` 0.83, not sure |
| Medan Hokkien; Hakka as spoken in Pontianak | 2 | 0.33; 0.00 | no guess | unchanged |
| A Mandarin pop song in concert | 1 | 1.00 | no guess | `zh`, sure |
| An old Shanghainese song | 1 | 0.00 | `en`, sure, from 3 pieces | unchanged |
| Korean (FLEURS) | 1 | 0.00 | no guess | unchanged |
| Orchestral music, pink and white noise, a chord, silence | 5 | no clear piece | no guess | unchanged |
| The first 12, 15 and 45 s of the Mandarin splice; 5 s of speech and then silence | 4 | 1.00 | no guess | no guess at 12 s and for 5 s of speech, else `zh`, sure |

- Stability: 24 pieces drawn 2000 times from up to 96 pieces of a file. Every English, Japanese and Korean recording with more than 40 pieces gave the same answer in every draw. Every Mandarin recording with more than 40 pieces was `zh` in every draw. It was sure in every draw except the Taiwan conference talk with English terms (COSCUP, 71% of draws) and the 90 minute talk (95%).
- Threshold: one-language English, Japanese and Korean files hold no Chinese piece, and Mandarin recordings hold 0.92 or more, so the value of the share only decides mixed talks. Over the 24-piece measurements, 0.5 and 0.6 call the same files Chinese, 0.4 adds the two half-and-half splices, and 0.7 loses five splices that are 60 to 80% Chinese or Cantonese.
- Unchanged answers: `decide` gave the same fields as the Z1 branch on all 88 files and on 300,000 random sets of pieces, and `with_chinese` returned its input on all 202,260 of those sets with a Chinese share under 0.15.
- The rule runs after the pieces are named, so it adds no model run and no time.
- A real backend asked about 21 of the files without the field gave replies byte-identical to the Z1 branch. With the field, 19 stayed byte-identical (English, Japanese, `ja+en`, Korean, silence) and the two mostly Chinese talks changed.
- The built window, driven over CDP with five of the videos, sends no `offer_chinese` and showed what it showed before. With the request rewritten to ask for Chinese, the same window showed "detected: English (95%)" for a Mandarin talk, which is why the field has to be asked for.

### What it cannot do

- **Cantonese is answered as Chinese.** Whisper large-v3 turbo named `zh` for 91 of 92 pieces of read Cantonese and `yue` for none. Its transcripts of 20 pieces of the same set, with `-l zh` and with `-l yue`, held none of the characters typical of written Cantonese that were looked for (嘅, 咗, 哋, 喺, 唔 and ten more), so the text gives no second signal either. Most other Chinese speech measured here is also named `zh`. How well the Mandarin recognition and translation handle any of it is not measured.
- A mostly Chinese talk with a lot of English is `zh` but not sure, so the window will ask the person to check it.
- A window that does not offer Chinese still says English for the Wikimania talk that is 79% Chinese, as it did before.

### For the window (after Z2)

Send `offer_chinese: true` from `detectLanguage` in `app/src/api/detect.ts`, and read `zh` there as an offered source. A window that sends the field to a backend without it is refused with 422, so the two ship together.

### Not measured

A real interpreted talk in Chinese and another language, Taiwanese Hokkien speech (the Hokkien conference talk found was given in English), real Taiwanese talks beyond the two above, a CPU profile (it is not asked), and a Mac.

## Wave Z2 as built (2026-12-06)

Chinese is the last choice of the video language picker. Its subtitle languages are English, preselected, and Japanese, marked experimental.

### A translated project keeps its speech

The source subtitles and the translations share their file names (`subs.en.json` is the English translation of a Chinese talk and the source of an English one). A job in another video language, or with the other character setting, is therefore refused for a project that has a finished translation. `source_refusal` in `backend/core/pipeline.py` owns the rule. A translation counts when its step is done, or when its `.ass` export is on disk, which covers a later run of the same language that stopped halfway.

| where | what happens |
|---|---|
| `pipeline.run`, so every client | fails before anything is written, with `job.sourceLocked` or `job.scriptLocked` |
| `POST /api/projects/{id}/jobs` | 409 with the notice |
| the batch | the video is skipped with the notice; one translated while it waited fails with it |
| the command line | exit 1, folder unchanged |

Speech with no finished translation can still be taken again in another language, which is how a wrong pick is corrected. This applies to English and Japanese projects too: a video translated from one language can no longer be redone as another, where such a run used to write over it.

`project.json` gains `keep_script`, written only when true, and every project reply carries it.

### The window

- It keeps a project's video language as the backend wrote it, including one it does not offer, and sends it back with every job on that project.
- A switch under the toolbar and in the add dialog keeps the characters as speech recognition wrote them. It starts off and is not remembered.
- The default subtitle language of a video language comes from `default_target`.
- Detection sends `offer_chinese: true`.
- Converted Chinese lines are marked `zh-Hant`, kept ones `zh`.
- Exports of the original are named `<video>.zh.srt`.
- The note on failed cues names Chinese.

### Left

- With the switch set the other way from a translated project's, importing it plays it as it is and says nothing about the switch.
- A Chinese project made before this wave with `--keep-script` does not record it, so a later run with the flag is refused.
