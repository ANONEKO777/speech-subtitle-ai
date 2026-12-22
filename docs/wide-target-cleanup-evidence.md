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
