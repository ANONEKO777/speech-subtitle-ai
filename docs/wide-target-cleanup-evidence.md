# Evidence for the clean-up of the experimental wide targets

Status: automatic checks only. No human, and no native reader of any of the ten languages, has
judged any output. Each number is labelled **measured** (counted from run files), **inferred**
(computed from measured numbers by a rule stated here) or **guess**.

Three features translate a Japanese talk (J9), a Mandarin talk (`docs/zh-multilang-evidence.md`)
and a Japanese and English talk (`docs/mixed-multilang-evidence.md`) into Korean, Spanish, French,
German, Portuguese, Italian, Russian, Vietnamese, Thai and Indonesian. Their evidence names three
things the checks do not see: a hesitation sound of the target at the start of a cue, Thai polite
particles, and Korean cues in the plain speech level. This note is about those three.

The evidence files live outside the repository, in
`C:\Users\<user>\.claude\orchestrate\video-subtitle-translator\swarm\` (written `swarm\` below).
They hold text from real talks, so they are not committed, and no sentence of them is quoted here.

## Gates

Written before the Korean runs.

- **G1, failed cues.** Each Korean sample has at most 8 percent failed cues, before and after the
  prompt change. 8 percent is the ship rule of the Mandarin and the mixed features (their evidence
  notes, "Decision rule" and "Ship rule").
- **G2, retries.** After the change, the rejected attempts of each sample are at most 1.5 times the
  number before it. The factor is a guess: the earlier features set no limit on retries.
- **G3, plain endings.** The prompt change is kept only if the rate of plain endings after it is
  not higher than before it, over all samples together. It is said to move the rate only if the
  drop is more than two standard errors of the difference (inferred).
- **G4, the clean-up of hesitation sounds and Thai particles.** On the saved outputs of the three
  features, the clean-up empties no cue, and it changes no cue beyond a hesitation sound or
  particle at the start or end, the marks and spaces next to it, and the case of the first letter
  after a sound it took from the start of the cue.

## How the Korean endings are counted

Written after the runs before the change and before any run after it.

- **Samples.** The Japanese and Chinese cues the three features were measured on, translated again
  with the code of `main` at `f2d3a6b5`: `zh-talk` (153 cues) and `zh-anime` (32) of the Mandarin
  feature, `ja` (139) of J9, and `mixed` (83, the Japanese cues only). The runner calls
  `translate.run` with the app's route, model, seed and settings, one server at Idle priority.
- **Failed** in G1 is a cue that is empty or shows its English fallback, as the earlier notes count
  it. **Rejected attempts** in G2 come from the log of `ask`.
- **Endings.** `scripts/wide_cleanup.py endings` cuts each cue into sentences at `.`, `?`, `!` and
  `…` and reads the last word of each: *formal* (합니다), *polite* (해요), *plain* (한다, 해, 거야),
  *open* (the cue ends inside a sentence) or *other* (not Hangul). The rate in G3 is the cues with
  at least one plain ending over the cues that have the model's own Korean. It is a pattern on the
  last letters, so it is approximate. The author, a language model, read the plain cues it found.
- **Repeat runs.** The Mandarin and mixed outputs of the runs before the change are identical, cue
  for cue, to the outputs saved by the features (153, 32 and 83 of the same cues, measured). At a
  fixed seed the run-to-run spread is zero, so what is left to rule out is the change of any prompt
  text shuffling the replies. That is what the two standard errors in G3 stand for.

Before the change (measured):

| Sample | Cues | Failed | Rejected attempts | Cues with a plain ending |
| --- | --- | --- | --- | --- |
| zh-talk | 153 | 4 (2.6%) | 56 | 11 of 149 |
| zh-anime | 32 | 2 (6.3%) | 26 | 6 of 30 |
| ja | 139 | 9 (6.5%) | 144 | 0 of 130 |
| mixed | 83 | 4 (4.8%) | 28 | 2 of 79 |
| all | 407 | 19 (4.7%) | 254 | 19 of 388 (4.9%) |

Of the 208 sentences that end in these cues, 155 are formal, 34 polite and 19 plain.
