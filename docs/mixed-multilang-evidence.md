# Evidence for translating a Japanese and English talk into more languages

Status: the decision rule only. It is committed before any translation of the sample was run, so
the commit time is the time the rule was fixed. The results are added in a later commit.

## Decision rule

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
