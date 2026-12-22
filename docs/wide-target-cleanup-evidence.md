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
  after a sound it took from the start of the cue. (The particles are no longer touched, see "Thai
  polite particles".)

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

## Hesitation sounds

Each row of `WIDE_TARGETS` lists the sounds of its language (`hesitations`), and the Japanese,
Mandarin and mixed routes share the row. A sound is taken out only when all of these hold:

- The cue of the talk itself starts with a hesitation (呃, 嗯 or 那呃 in Chinese; えーと, えー, うーん,
  んー, あのー or あの、 in Japanese). A translation that starts with a real word that looks like a
  sound is then safe, because the speaker did not hesitate there.
- The translation starts with the sound as a whole word, before a mark, because each may also be a
  word or the start of a name (Korean 음, "note"; French "eh bien"; Vietnamese "à ra vậy"; Эм Джей,
  the name MJ). Thai writes a space where the others write a comma, so there a space is enough.
- The sound is not in capitals, which are a short form: ЭМ (electromagnetic), EH Bildu (a party).
  Until an independent check found it, a space was enough for some sounds in any letter case, and
  "ЭМ поле" (the electromagnetic field) became "Поле". No saved cue has such a start.
- No `?`, `!`, `:` or `;` follows the sound. "Euh ?" asks "what?", and without the sound the mark
  would open the cue. ๆ, which repeats the Thai word before it, keeps the sound too. A dash with
  spaces around it goes with the sound.
- Something is left. A cue that is only a sound keeps it.

The next word takes the capital, unless it has its own (iPhone). The clean-up changes no prompt,
so a finished project is not translated again.

| Language | Sounds taken out | Cues that start with a sound | Cleaned | Left |
| --- | --- | --- | --- | --- |
| Korean | 음, 아 | 12 | 11 | 1 |
| Spanish | eh | 4 | 3 | 1 |
| French | euh, heu, eh | 11 | 10 | 1 |
| German | äh, ähm | 8 | 7 | 1 |
| Portuguese (Brazil) | hum, eh | 1 | 1 | 0 |
| Italian | ehm, eh | 9 | 8 | 1 |
| Russian | эм, эмм | 5 | 5 | 0 |
| Vietnamese | ừm, à | 10 | 8 | 2 |
| Thai | เอ่อ, อืม, อ๋อ | 8 | 8 | 0 |
| Indonesian | eh | 6 | 5 | 1 |

Measured with `scripts/wide_cleanup.py saved`, on the saved outputs of the three features: 185
Mandarin, 83 Japanese cues of the mixed talk and 139 Japanese cues a language, less the cues with no
translation. "Starts with a sound" uses a pattern in the script that is wider than the lists. All
74 are in the Mandarin samples: the two Japanese talks have none, so on real speech the Japanese
rule is untested (its tests use invented sentences).

What is left is left on purpose:

- One cue in Korean, Spanish, French, German, Italian and Indonesian has the sound with no mark
  after it, where it cannot be told from a word or a phrase.
- Two Vietnamese cues start with "Ừ,", which is also "yes".
- Words a speaker opens with (Bueno, Pues, Nun, Ну, Beh, Nah) are words and stay.
- A sound in the middle or at the end of a cue stays. This clean-up is about the start of a cue.
- A word can still be lost when the speaker hesitates and the translation starts with a word that is
  spelled like a sound and has a mark after it, also when the sound itself stands before it. A
  Korean list that starts "음, 양" (yin, yang) and the Russian letter name in "Эм, эм — это буква"
  are examples. No saved cue has one.
- The summary is not cleaned, because its lines have no source text to check against.

**Real run.** The 153 cues of the Mandarin talk were translated into French again with the changed
route and the real model. 10 cues differ from the output saved before the change, and each differs
only by the sound at its start (measured). The other 143 are identical.

**Nothing else changed.** A dump of every route on `main` and on this branch (prompt, limits, terms,
checks, notes, and the clean-up of 24 texts against each source sentence) is identical for all 21
pairs that are not a Japanese, Mandarin or mixed talk into one of the ten languages (measured).

## Thai polite particles

The app does not take them out. The prompt already forbids them, and 8 of the 406 saved cues hold
one (measured). 6 of the 8 are from the J9 runs, made before the prompt said so.

Two rules were written and dropped. Both took a particle off the end of a cue, with exceptions for
นะ and ว่า. Each time an independent check found, with an invented sentence, a word that ends in the
same letters and was cut:

| Rule | Cut |
| --- | --- |
| ครับ, ค่ะ and คะ go | โยคะ (yoga) became โย, and the name ฮารุคะ (Haruka) became ฮารุ |
| ครับ and ค่ะ go | ภาครับ (the receiving stage of a circuit) became ภา |

That these are words is the knowledge of a language model, not of a native reader. No saved cue has
such a word, so G4 passed both times: it counts what the samples hold and not what a talk can say.
Without a dictionary of Thai, no list of exceptions is known to be complete. The best rule took a
particle out of 3 of the 406 cues. A particle that stays is only more polite than asked for, and a
cut word is a wrong subtitle with nothing to mark it.

The mixed note counts 4 of 204 Thai cues with a particle. Reading them, 1 holds one (in the middle
of the cue) and the other 3 hold คะแนน (score), which starts with the same letters.

## Korean speech level

The Korean prompt had two instructions. The language table, which an English talk uses too, says
"Use the polite 합니다/해요 style and keep one style throughout". The Japanese and Mandarin routes say
"Use the polite 합니다 endings only, never the 해요 endings".

**First variant.** The route drops the sentence of the language table and also names the plain style
as forbidden ("never the 해요 endings or the plain 한다 and 해 endings"). After three of the four
samples 25 of 260 cues have a plain ending, against 19 of 258 before (9.6 percent against 7.4,
measured). The `ja` sample had none before, so it cannot bring the rate back down: this variant
fails G3 and is not used.

**Second and last variant, fixed here before its run.** The first variant changed two things. Naming
한다 and 해 may put them in the model's mind (a guess). The second variant changes one: the route
drops the sentence of the language table and keeps its own instruction as it was. The same gates
G1 to G3 decide on all four samples together. If it fails, the Korean prompt stays as it is on
`main`. No third wording is tried on these samples, because picking the best of many wordings on 388
cues would pick noise.

**Result: the prompt is not changed.** The first variant failed G3. The second has not been measured.
It was started three times, and each time the run was stopped in its first sample because free memory
fell under 8 GB, the limit for these runs. It neither passed nor failed, and an unmeasured prompt is
not used. The Korean prompt is the one on `main`, with both instructions, and the plain endings stay
as counted above. The `ja` sample of the first variant was stopped three times for the same reason.

| Sample | Failed before | First variant | Rejected attempts before | First variant | Plain endings before | First variant |
| --- | --- | --- | --- | --- | --- | --- |
| zh-talk | 4 | 3 | 56 | 44 | 11 of 149 | 13 of 150 |
| zh-anime | 2 | 2 | 26 | 25 | 6 of 30 | 9 of 30 |
| mixed | 4 | 3 | 28 | 25 | 2 of 79 | 3 of 80 |
| ja | 9 | not run | 144 | not run | 0 of 130 | not run |

All numbers are measured. One of the 13 in `zh-talk` is a hesitation sound (음) at the end of a cue
that the pattern takes for an ending, and without it the rate is still higher than before. The rise
is 2.3 points, inside two standard errors (4.9 points), so the runs do not show that the first
variant makes things worse. They show that it does not make them better. 16 of the 19 cues that were
plain before kept a plain ending.

A rewrite of the endings after the translation is not an option: it changes what a sentence says
(있어 may be "there is" or "since there is").

The second variant is kept as a patch beside the evidence (`swarm\WIDE\ko-variant-2.patch`), with the
runner (`wide_run.py`). To decide on it, apply the patch, run the four samples into a folder and
compare them with `python scripts/wide_cleanup.py endings swarm\WIDE\ko-before <folder>`.

The English cues of a mixed talk go by the route of an English talk, which asks for "합니다/해요". A
Korean translation of a mixed talk can hold both styles whatever is decided for the Japanese cues.

## The gates

| Gate | Result |
| --- | --- |
| G1, failed cues | Passed before the change (at most 6.5%) and by the first variant on the three samples it ran (at most 6.3%). `ja` was not run after the change. |
| G2, retries | Passed by the first variant on three samples (0.79 to 0.96 times the number before). `ja` was not run. |
| G3, plain endings | Failed by the first variant. The second has no result. The prompt is unchanged. |
| G4, the clean-up | Passed: over the 4,052 saved cues, none is emptied and none changes beyond what the gate allows. |
