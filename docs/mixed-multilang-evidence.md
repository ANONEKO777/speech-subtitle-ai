# Evidence for translating a Japanese and English talk into more languages

Status: automatic checks only. No human, and no native reader of any of the twelve languages, has
judged any output. No model graded the output either, so there is no quality score here: every
number below counts what the app's own checks refused or what the route wrote, not whether a
translation is good. Each number is labelled **measured** (counted from the run files),
**inferred** (computed from measured numbers by a rule stated here) or **guess**.

The evidence files live outside the repository, in
`C:\Users\<user>\.claude\orchestrate\video-subtitle-translator\swarm\MIXED\multilang\` (written
`swarm\MIXED\multilang\` below). They hold text from a real talk, so they are not committed. The
script that made them is `scripts/mixed_multilang.py`.

## Decision rule

The rule was committed in `51e61c6` ("fix the rule a target must pass before any sample is
translated", 2026-12-22 20:41:24 +0800), before any cue of the sample was translated. The first
translation request of the runs is logged at 20:42:21 (`swarm\MIXED\multilang\run2.out`), so the
logs show the rule first (measured). A commit time can be set by hand, so this is a record, not a
proof. The sample was picked at 20:41:03, before the commit; picking chooses cue ids and translates
nothing.

A talk in Japanese and English (`ja+en`) is cut into cues that each hold one language. The
sample has Japanese cues and English cues, and the two halves are counted apart, because the two
halves go through different routes and a total can hide a half that fails.

- **Ship rule.** A target ships as experimental when its failed cues are at most 8 percent of the
  Japanese cues of the sample and at most 8 percent of the English cues. 8 percent is the rule of
  the Chinese-source work (`docs/zh-multilang-evidence.md`), twice the 4 percent of failed Korean
  cues that J9 accepted for a Japanese talk (`docs/p25/ja-multilang-evidence.md`, finding 2). A
  target over it in either half is left out of the app and named here.
- **English as a target.** The English cues are not translated: they are the translation. The
  rule then applies to the Japanese half, and every English cue must come back exactly as spoken.
- **Japanese as a target** is not offered, so it is not run. The Japanese half would be the
  recogniser's own text with no clean-up (fillers, names in garbled katakana that every route
  corrects), and the translated half would mostly be the interpreter saying again what the
  Japanese cue before it said.
- **Length limits** are not measured again. A Japanese cue keeps the limit of the J9 route of the
  target, and an English cue the limit of the target for an English talk. A reply over a limit is
  refused and asked again, so a limit that is too tight shows as failed cues, which the ship rule
  counts. When 1.5 times a half's measured 90th percentile is over its limit (the P25 rule), the
  results say so.
- Every target that passes ships as experimental. No target is marked supported, because no
  person reads the output.

## What was run

- **Text.** Real speech: the words Qwen3-ASR 1.7B recognised in the P23b run of the 54 minute Kirby
  talk (a Japanese speaker and a consecutive English interpreter), each with the language the
  recogniser's tagging gave it (`swarm\P23b\kirby.vst\segments.json`). The script cuts them into
  cues with the app's `segmenter.to_mixed_cues` and the cue rules of each member, as the segment
  step does: 893 cues, 473 Japanese and 420 English, the same cues as the P23b project's own
  `subs.src.json` (measured). No sentence was written by hand. A cue's language is the
  recogniser's tag, which P23b scored against 120 labelled pieces; a wrong tag sends a cue through
  the other language's route.
- **Sample.** One sentence unit (`translate.sentence_units`, which never mixes languages) at random
  from each of 80 equal slices of the Japanese units and of the English units, seed 2612, units
  under 8 characters (Japanese) or 16 characters (English) left out: 160 units, 204 cues, 83
  Japanese and 121 English (measured). The ids are in `swarm\MIXED\multilang\units.json`.
- **Route.** `translate.run` with `MIXED_SOURCE` and the target language, the route of this branch
  unchanged: each Japanese cue with the J9 route of the target, each English cue as an English
  talk, the default glossary, the checks, the length limits and the failure policy. The cues around
  the sample keep their text as context and are not asked for. It is the app's path, not a bypass:
  nothing is loosened.
- **Model.** Qwen3-8B Q4_K_M on the app's llama-server build (b12068, CUDA), the pipeline's seed,
  no thinking, 8192 context, the app's prompt cache size. One server for each target, at Idle
  priority with 2 CPU threads, reading the model file instead of mapping it (which keeps about
  4 GB of RAM free, measured), and stopped after the target.
- **Counted.** For each target and each half: the cues that failed every attempt, every rejected
  attempt with its reason (from the log of `ask`, by the first cue of its batch), the ratio of
  output characters to source characters of each cue, and the cues the route shows as more than
  one screen.

## Results

`swarm\MIXED\multilang\summary.tsv`, written by `mixed_multilang.py check`. "Failed" is a cue that
failed every attempt: left empty for a Japanese cue, shown in English for a Japanese cue into
Korean, and kept in the speaker's English for an English cue (what an English talk does). All
numbers in the table are measured.

| Target | Japanese failed (of 83) | English failed (of 121) | Japanese ratio p90 | Japanese limit | English ratio p90 | English limit | Cues on more than one screen | Rejected attempts, Japanese / English |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Simplified Chinese | 0 | 0 | 1.00 | 1.4 | 0.49 | 1.2 | 0% | 0 / 13 |
| English | 0 | 0 (all 121 kept as said) | 3.16 | 4.2 | | | 0% | 3 / 0 |
| Korean | 4 (4.8%), shown in English | 0 | 1.33 | 1.9 | 0.75 | 1.4 | 0% | 28 / 12 |
| Spanish | 0 | 1 (0.8%) | 3.48 | 5.0 | 1.32 | 2.2 | 16% / 11% | 0 / 16 |
| French | 0 | 1 (0.8%) | 3.76 | 5.8 | 1.50 | 2.2 | 17% / 20% | 0 / 16 |
| German | 1 (1.2%) | 1 (0.8%) | 3.75 | 5.1 | 1.41 | 2.2 | 18% / 17% | 5 / 8 |
| Portuguese (Brazil) | 0 | 1 (0.8%) | 3.25 | 5.0 | 1.29 | 2.2 | 12% / 11% | 0 / 10 |
| Italian | 0 | 1 (0.8%) | 3.41 | 4.9 | 1.36 | 2.2 | 15% / 17% | 0 / 16 |
| Russian | 1 (1.2%) | 0 | 3.27 | 4.7 | 1.27 | 2.2 | 10% / 9% | 5 / 8 |
| Vietnamese | 1 (1.2%) | 1 (0.8%) | 3.46 | 4.5 | 1.36 | 2.2 | 13% / 10% | 5 / 16 |
| Thai | 1 (1.2%) | 0 | 2.89 | 4.2 | 1.08 | 2.2 | 0% | 10 / 13 |
| Indonesian | 0 | 1 (0.8%) | 3.61 | 5.3 | 1.39 | 2.2 | 16% / 14% | 1 / 12 |

The ratio is output characters per source character (punctuation and line breaks counted), over
the cues that have a translation in the language. The screen column gives the Japanese half, then
the English half.

- **Every target passes the decision rule** (measured). The worst half is Korean's Japanese half at
  4.8 percent, 4 cues: in every reply the model kept writing kana (3 cues) or Chinese characters
  (1 cue) inside the Hangul (24 and 4 of its 28 rejected attempts). Korean falls back to the English of the Japanese-to-English route, as
  it does for a Japanese talk, so those 4 cues show English. All twelve ship as experimental. None
  is left out.
- **English keeps the interpreter's words** (measured): all 121 English cues came back exactly as
  recognised, and no request asked the model for one. Only the 83 Japanese cues were translated,
  with the Japanese-to-English route, and none failed.
- **The English cue that fails in the Latin languages** (measured) is one cue of a repeated sound
  word, not a sentence. The Latin check calls a copy of it "still English" and refuses it every
  time, so the cue keeps its English, as it would for an English talk. It is the one failed English
  cue of Spanish, French, German, Portuguese, Italian, Vietnamese and Indonesian, and most of their
  "still English" rejections.
- **The Japanese cues that fail** in German, Russian, Vietnamese and Thai (one each) kept Chinese
  characters in every reply, which the target's check refuses (measured).
- **Length limits** (inferred, by the P25 rule): 1.5 times the measured 90th percentile is over the
  J9 limit of the Japanese half for Simplified Chinese (1.50 against 1.4), English (4.74 against
  4.2), Korean (2.00 against 1.9), Spanish (5.22 against 5.0), German (5.62 against 5.1), Italian
  (5.12 against 4.9), Russian (4.91 against 4.7), Vietnamese (5.19 against 4.5), Thai (4.33
  against 4.2) and Indonesian (5.42 against 5.3), and over the English-talk limit of the English
  half for French (2.25 against 2.2). The limits were not changed: they refused few replies (1 for
  English, 2 for Korean's English half, 3 for French's English half, 3 for Thai's Japanese half, 2
  for Italian's English half, all measured), and no cue failed on its length. The Qwen3-ASR text of
  this talk is a little denser than the text J9 measured on (a guess at the cause).
- **Screens** (measured): 10 to 20 percent of the cues of the Latin and Cyrillic languages need
  more than one screen of two 42-column lines, fewer than the third that a Japanese or Chinese talk
  needs, because this talk's cues are short. The English cues go on the same screens.

### Runs that are not in the table

- A first pass of Korean and Thai, with a mapped model file and a server shared by several
  targets, is kept in `swarm\MIXED\multilang\runs-first-pass\`. It was stopped and run again
  because the shared server and the mapped model held too much RAM (see Limits). Its Korean
  failures are the same four cue ids, and its Thai failure is the same cue (measured).

## One run of the whole pipeline

`python -m backend.cli --source-lang ja+en --lang <code>` on a 76 second clip of 19 pieces of the
same talk, alternating Japanese and English, joined from the pieces a person labelled by ear in
P23b. One project folder: speech recognition (Qwen3-ASR) and cutting once, 24 cues (10 Japanese,
14 English), then translation, export and summary for Korean, English and Thai (measured).

- Korean and Thai: every cue has a translation in the target's script, none holds kana, no cue
  failed, and the summary is in the language with no kana.
- English: the 14 English cues are the recogniser's English unchanged, the 10 Japanese cues are
  translated, and the summary is in English.
- Each language got its `.srt`, `.ass`, `.vtt` and summary. The `.ass` file names Leelawadee UI
  for Thai, and Microsoft JhengHei for Korean and English, as it does for a Japanese talk on main
  (the exported `.ass` takes a route's own font only for the languages cut into screens).

Nobody read these outputs either.

## What the automatic checks do not see

The counts use regular expressions written for this note, so they are approximate (measured, with
a pattern that is a guess):

- **Hesitation sounds.** The Qwen3-ASR text of this talk has no "uh", "um" or Japanese filler at
  the start of a cue, so there was little to carry over: at most 3 of 204 cues of a language start
  with a hesitation sound of the target.
- **Thai polite particles.** The prompt says not to write ครับ or ค่ะ; 4 of 204 Thai cues have one.
- **Korean speech level.** The prompt asks for the polite 합니다 style. Of 204 Korean cues, 122 end
  in that style, 1 in the 해요 style and 7 in a plain ending; the rest end mid-sentence.
- **Later.** What was done about these three is in `docs/wide-target-cleanup-evidence.md`. Of the 4 Thai cues counted
  above only 1 holds a particle: the other 3 hold คะแนน (score), which the pattern also matched.
- **Names in Latin letters.** A product or person the recogniser wrote in katakana should come back
  in its Latin spelling. The checks refuse kana, so a name cannot stay in kana, but nothing checks
  that the Latin spelling is the right one.
- **The interpreter's English as a subtitle.** In English subtitles the English cues are the
  recogniser's text as it is: a misheard word stays misheard, and nothing is cleaned up.
- **The two halves say the same thing.** The interpreter repeats the speaker, so a viewer reads
  most points twice, once from each half. This is what was said, not a fault of the translation.

## Limits

- No person read any output. The table counts refusals and lengths, not quality.
- One talk with two voices: a Japanese game designer and an English interpreter. Talks where one
  speaker changes language inside a sentence are untested.
- The text is recognised speech with the recogniser's language tags. A cue tagged with the wrong
  language goes through the other route.
- RAM: the operator's rule is to keep 8 GB free. Each server was started only when 8 GB were free,
  but during three targets free RAM fell to 6.4 GB (French), 7.3 GB (German) and 7.8 GB (Korean)
  (measured), with the WSL virtual machine of another program holding about 11 GB. The first pass
  fell lower and was stopped by the script at 1.8 GB.
