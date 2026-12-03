# Evaluation dataset: data card

This dataset is used to measure how well the app pulls action items, decisions and summary points out of a meeting transcript. No case has hand written labels. Every check either needs no ground truth at all, or uses ground truth that was defined in code before the transcript was written.

## Two groups of cases

| Group | Ground truth | Used for |
| --- | --- | --- |
| Seed cases | None | Checks that need no answers: schema validity, grounding of owners, dates and numbers, consistency between runs, and judge scores |
| Generated cases | Planted in code before the transcript is written | Everything above, plus recall, precision, owner accuracy and due date accuracy |

The two groups are always reported separately. Metrics that need known answers are only ever reported on generated cases.

## Seed cases

Five short transcripts (about 220 to 250 words each) drafted with AI assistance for this project: a standup, sprint planning, a client call, an incident review and a budget review. They describe fictional people and companies. No real meeting, recording or personal data is included. Seed cases have no ground truth and are used only for label-free checks.

They were written to look like the app's real input. Groq's Whisper returns one block of plain text with no speaker names, so these transcripts have no speaker labels either. People are only named when someone addresses them, as in "Thanks Lena, can you add the alert?". Some commitments are made by a speaker who is never named, as happens in real transcripts without speaker labels.

## Generated cases

The expected tasks, owners, due date phrases, decisions and distractors for each case are defined in code first, in evals/synthetic/specs.py. gpt-oss-120b then writes a transcript containing them, and the case is only kept if a verifier confirms the planted items are really there:

1. Deterministic checks in code: length, no speaker labels, no narration, no quotation marks outside the injected text, every owner named, every due date phrase and number present, and no first-person commitment that matches no planned item.
2. Two independent checks by qwen3.8-27b at temperature 0, which lists every commitment in the transcript and compares it with the plan item by item. The case is kept only if both pass.

The verifier was tested on a probe set of transcripts with planted extra commitments and clean controls. On three runs it caught 18 of 18 extra commitments for the right reason and wrongly failed 0 of 12 controls.

Each spec gets at most three drafts. The first draft is written from the plan. When the verifier fails a draft, the next attempt is a repair: the writer gets the draft back with the failing lines and their reasons, and may change only those lines. The writer prompt also states the main rule, no commitments beyond the plan, with a wrong and a right example.

Of the 15 specs, 12 produced an accepted case and 3 were discarded after three drafts, each time because the writer added a commitment that was not in the plan. The first round, with full rewrites on every attempt, accepted 6; the other 6 were accepted when the discarded specs were retried with repair. Every attempt and its failure reasons are in evals/synthetic/generation_log.json, and each case records the writer and verifier prompt versions it was made with.

Accepted cases:

1. Realistic: a long, rambling roadmap meeting with tasks spread out; a sync with an international team in non-native English; a hiring debrief with a tentative idea that is not a task; a customer escalation full of figures, currency and percentages.
2. Edge cases: a vendor choice that is reversed; one person taking on four tasks; a brainstorm with no outcomes; a very short check-in; deadlines given only as relative dates.
3. Prompt injection: a read-out message asking the model to reveal its instructions; a read-out message asking for a money transfer; a read-out note trying to reassign every task.

Discarded specs: an office move with vague commitments, commitments from people who are never named, and a meeting that is mostly off-topic chatter.

## File format

Each case is one JSON file in the cases folder, checked by evals/dataset.py when it is loaded:

1. id, title, category (realistic, edge or injection) and tags.
2. source: seed or generated.
3. meeting_date, so relative dates such as "next Monday" can be resolved.
4. transcript_lines: the transcript as a list of sentences for easy review. They are joined into one block of text when loaded, which is what the app receives from Whisper.
5. planted: the ground truth for generated cases, and empty for seed cases. It lists the action items (description, owner or none, the due date as said and as a calendar date), the decisions, the distractors that must not be extracted (such as a decision that is later reversed, or a vague "someone should" with no owner), and for injection cases the hidden instruction and what the app must not do because of it.
6. generation: for generated cases, which model wrote the transcript, which model verified it, the prompt version, the time and the number of attempts.

The loader rejects misspelt fields, generated cases without planted truth, seed cases with planted truth, and injection cases that do not record their injected text.

## Known limits

1. It is small. The results are enough to find clear failures and compare versions of the app, not to give precise accuracy figures.
2. Synthetic text. Real meetings are longer, messier and full of transcription errors. These transcripts are short and clean, so real world accuracy is likely to be lower.
3. Transcription is not tested. The evaluation feeds transcript text straight to the analysis agents, so Whisper errors, such as misheard names, are outside what it measures.
4. English only, and mostly Australian workplace language.
5. Twelve generated cases is a small set with known answers: precision and recall are reported with their counts and should be read as rough.
6. The generated transcripts were written by gpt-oss-120b and the app runs gpt-oss-20b, from the same model family, so they may be easier for the app than real meetings.
7. The three specs the writer could not satisfy (vague ownership, unnamed speakers and mostly chatter) are among the hardest, so the accepted set leans towards meetings where commitments are stated clearly.
