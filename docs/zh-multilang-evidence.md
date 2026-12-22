# Evidence for translating a Mandarin talk into ten more languages

Status: automatic checks only. No human, and no native reader of any of the ten languages, has
judged any output. No model graded the output either (the author, a language model, only skimmed 3 lines per language, see Limits), so there is no quality score here: every
number below counts what the app's own checks refused or what the route wrote, not whether a
translation is good. Each number is labelled **measured** (counted from the run files),
**inferred** (computed from measured numbers by a rule stated here) or **guess**.

The evidence files live outside the repository, in
`C:\Users\<user>\.claude\orchestrate\video-subtitle-translator\swarm\ZH\multilang\` (written
`swarm\ZH\multilang\` below). They hold text from real talks, so they are not committed. The script
that made them is `scripts/zh_multilang.py`.

## What was run

- **Chinese text.** Real speech, recognised by Qwen3-ASR 1.7B in the Z0 runs
  (`docs/ZH-ASR-DECISION.md`): the 55 minute game-art talk of run e6 (one Taiwanese speaker,
  15,193 words) and the 10 minute anime explainer of run e5 (2,654 words). The words are the
  recogniser's own. The script converts them to Traditional characters with the app's
  `zh_script.traditional` and cuts them into cues with the app's `segmenter.to_cues` and the
  Chinese source's `CueRules`, as the pipeline's segment step does. No sentence was written by hand.
- **Sample.** One sentence unit (`translate.sentence_units`) at random from each of 70 equal slices
  of the talk and 20 of the explainer, seed 2512, units under 8 characters left out: 90 units, 185
  cues (153 and 32). The ids are in `swarm\ZH\multilang\units.json`.
- **Route.** `translate.run` with `CHINESE_SOURCE` and the target language, the route of this
  branch unchanged: its prompt, the default glossary, the term table, the checks, the length limit
  and `leave_empty` for a cue that fails every attempt. The cues around the sample keep their text
  as context and are not asked for, so the model sees each unit with the speech before and after
  it, as in a full run. It is the app's path, not a bypass: nothing is loosened.
- **Model.** Qwen3-8B Q4_K_M on the app's llama-server build (b12068, CUDA), the pipeline's seed,
  no thinking, 8192 context, one server at Idle priority.
- **Counted.** For each target: the cues that failed every attempt and were left empty, every
  rejected attempt with its reason (from the log of `ask`), the ratio of output characters to
  Chinese characters of each cue, and the cues the route shows as more than one screen.

## Decision rule

The author says it wrote this after the Korean result came in and before the nine others did. The run log cannot confirm the order, because Korean to Italian ran back to back in one process (found by the verifier). The worst failure rate is 3.2 percent, so the rule held nothing back (measured). A language ships as
experimental when its failed cues are at most 8 percent of the sample. 8 percent is twice the 4
percent of failed Korean cues that J9 accepted for a Japanese talk (`docs/p25/ja-multilang-evidence.md`,
finding 2). On 185 cues a true rate of 4 percent has a standard error of about 1.4 points, so a rate
over 8 percent is about three standard errors worse than J9's (inferred). A language over it is left
out of the app and named here.

The length limit of each route was first a guess: the J9 limit of the same language scaled by
1.76, the ratio of the Chinese-to-English limit (7.4) to the Japanese-to-English one (4.2). The
final limit follows the P25 rule, 1.5 times the measured 90th percentile, and a language is run
again with it unless the result is shown to be the same (see "Which run the numbers come from").

## Results

`swarm\ZH\multilang\summary.tsv`, written by `zh_multilang.py check`. 185 cues a language. "Failed"
is a cue that failed every attempt, then was left empty or, for Korean, shown in English. All
numbers in the table are measured.

| Target | Failed | Failed % | Shown in English | Left empty | Ratio p50 | Ratio p90 | Ratio p99 | Cues on more than one screen | Rejected attempts (by kind) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Korean | 6 | 3.2 | 5 | 1 | 1.33 | 1.82 | 2.13 | 22% | 82 (Chinese characters 82) |
| Spanish | 0 | 0.0 | | 0 | 2.88 | 3.94 | 4.57 | 35% | 19 (markers 9, punctuation only 5, length 4, entries 1) |
| French | 1 | 0.5 | | 1 | 3.00 | 4.15 | 4.91 | 37% | 13 (Chinese characters 5, markers 4, punctuation only 2, length 2) |
| German | 0 | 0.0 | | 0 | 2.89 | 4.22 | 4.91 | 38% | 4 (length 4) |
| Portuguese (Brazil) | 0 | 0.0 | | 0 | 2.72 | 3.74 | 4.73 | 34% | 17 (markers 10, punctuation only 4, length 2, entries 1) |
| Italian | 0 | 0.0 | | 0 | 2.95 | 4.00 | 4.64 | 36% | 13 (markers 9, length 3, punctuation only 1) |
| Russian | 2 | 1.1 | | 2 | 2.68 | 3.50 | 4.17 | 32% | 31 (Chinese characters 26, length 3, empty 1, markers 1) |
| Vietnamese | 2 | 1.1 | | 2 | 2.78 | 3.65 | 4.29 | 31% | 37 (Chinese characters 30, markers 3, punctuation only 2, length 2) |
| Thai | 0 | 0.0 | | 0 | 2.20 | 3.06 | 3.78 | 4% | 34 (length 9, Chinese characters 9, empty 8, markers 7, entries 1) |
| Indonesian | 1 | 0.5 | | 1 | 3.00 | 3.97 | 4.89 | 42% | 13 (Chinese characters 8, length 3, punctuation only 1, markers 1) |

The ratio is output characters per Chinese character (Traditional, punctuation and line breaks
counted), over the cues that have a translation in the language. "Length" rejections were replies
that put the words of the next cue into a short cue (cue 309 is the
usual one): the limit refused them and the retry or the split batch placed the words right.

- **Every language passes the decision rule** (measured): the worst is Korean at 3.2 percent,
  under J9's 4 percent for a Japanese talk. All ten ship as experimental. None is left out.
- **Korean fails the way it does for a Japanese talk** (measured): all 82 rejected attempts are
  Chinese characters written inside the Hangul. Run with `leave_empty` (the first pass, kept in
  `swarm\ZH\multilang\runs-ko-leave-empty\`) the same 6 cues were left empty (measured: the
  same cue ids). With the English
  fallback, 5 of them show the English of the Chinese-to-English route and 1 stays empty.
- **Russian and Vietnamese** keep writing Chinese characters more often than the Latin languages
  (26 and 30 rejected attempts, measured), and the retries recover all but 2 cues of each.
- **Screens** (measured): a third of the cues of the Latin and Cyrillic languages need more than
  one screen of two 42-column lines, about the 32 to 49 percent J9 measured for a Japanese talk.

### Which run the numbers come from

The table is the run of the shipped routes (`runs\`). The ten languages were first run with the
guessed limits (`runs-provisional\`). The final limits are 1.5 times each 90th percentile of that
first pass, rounded up to a tenth: Korean 2.8, Spanish 6.0, French 6.3, German 6.4, Portuguese
5.7, Italian 6.0, Russian 5.3, Vietnamese 5.5, Thai 4.6, Indonesian 6.0 (inferred, by the P25 rule).
Then all ten were run again with them.

- For Korean, Spanish, French, German, Portuguese, Vietnamese and Indonesian no accepted reply of
  the first pass was over the final limit, and the second run's cue files are byte-identical to the
  first (measured).
- For Italian, Russian and Thai the final limit was under 2, 1 and 1 accepted replies of the first
  pass. The second run asked those again: its cue files differ, the failed cues are the same (0, 2
  and 0), and the ratios in the table are the second run's (measured).
- The Korean row is the English fallback. Its first pass with `leave_empty` is in
  `runs-ko-leave-empty\`.

## One run of the whole pipeline

`python -m backend.cli --source-lang zh --lang <code>` on a 75 second cut of the game-art talk
(from 10:00), once each for Korean, Spanish, Russian, Thai and Vietnamese, in one project folder:
speech recognition and cutting once, then translation, export and summary per language (measured).
Each language got 17 cues with no empty one, its `.srt`, `.ass`, `.vtt` and summary in the language.
The exported Spanish and Russian subtitles hold 26 and 24 screens for the 17 cues, so long cues
were cut into screens. The `.ass` files name Leelawadee UI for Thai, Arial for Russian and
Microsoft JhengHei for Spanish, as for a Japanese talk. Nobody read these outputs either.

## What the automatic checks do not see

A spot check of the outputs found three things the checks pass. The two counts use a regular expression
written for this note, so they are approximate (measured, with a pattern that is a guess):

- **Hesitation sounds carried over.** The prompt says to leave out 嗯, 呃 and 啊, and 27 of the 185
  Chinese cues start with one. A translated cue starts with a hesitation sound of the target
  language (음, Euh, Äh, Эм, อืม and the like) in 2 (Spanish) to 12 (Korean) of 185 cues. English
  has a clean-up for its own fillers; these languages have none.
- **Thai polite particles.** The prompt says not to write ครับ or ค่ะ; 2 of 185 Thai cues have one by the author's pattern, 1 by the verifier's.
- **Korean speech level.** The prompt asks for the polite 합니다 style. In a verifier's real run of 5 Korean cues, several used the plain style (거야, 생겼지). This was not counted on the 185 cues, and a Japanese talk into Korean has the same two prompt lines (inferred from reading the code).

None of these is a reason to hold a language back on the rule above, and the app checks none of them.

This is what the runs of this note showed. A later clean-up takes most of these sounds out.
Why the particles stay, and a count of the Korean endings: `docs/wide-target-cleanup-evidence.md`.

## Limits

- No person read any output. The table counts refusals and lengths, not quality. A reply in the
  right script and language can still mistranslate: a spot read of three cues per language by the
  author of this note (a language model, so a weak signal) found one Korean cue whose meaning was
  turned around.
- Two videos with one speaker each: a Taiwanese speaker on game art, and an anime explainer whose
  speaker is not identified. Other topics, speakers and accents are untested.
- The text is recognised speech, so the source has the recogniser's mistakes. That is what the app
  translates, but it means a bad translation can be a bad transcript.
- The wrong-language check of the Latin languages (`latin_words.other_language`) caught about 53 to
  61 percent of wrong-language cues of 8 words or more in J9's test; shorter ones mostly pass.
