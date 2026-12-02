# Complaint dataset (SYNTHETIC SAMPLE)

**File:** `complaints_dataset.csv` · **Rows:** 1,656 · **Distinct issues:** 115 · **Generator:** `build_dataset.py` (seed 42, fully reproducible)

> ⚠️ **This is not real institutional data.** Every row was written for this project by combining
> hand-written complaint phrasings with context modifiers. It exists to bootstrap the models before a
> college has its own complaints. Do not report its metrics as performance on real complaints.

## Columns

| Column | Description |
|---|---|
| `id` | Row number |
| `text` | Complaint text as a student might write it (some rows contain deliberate typos) |
| `category` | One of 11 labels: Infrastructure, Electrical, Water Supply, Computer Laboratory, Classroom, Canteen, Sanitation, Library, Internet / Network, Transportation, Other |
| `priority` | HIGH, MEDIUM or LOW (see rubric) |
| `issue_id` | Identifier of the underlying problem (e.g. `ele01` = sparks/live wires). Used for the grouped train/test split |
| `source` | Always `synthetic` |

## How rows are built

1. **Issues.** 10–12 distinct problems per category, each with a *base severity* (1 minor, 2 moderate, 3 serious), a *safety flag* and 2–3 phrasings.
2. **Context.** Each phrasing is combined (6 variants) with a location and randomly chosen modifiers:
   * scope: "only my seat" (−1) … "the entire hostel block is affected" (+2)
   * academic impact: "minor inconvenience" (−1) … "our semester exams start tomorrow" (+2)
   * duration: "started today" (0), "going on for two weeks" (+1)
   * politeness openers/closers, safety remarks for safety issues; 8 % of rows get a typo.
3. **Priority rubric.**

   ```
   score = 2 × base_severity + scope + impact + duration
   safety issue → HIGH
   score ≥ 6    → HIGH
   3 ≤ score ≤ 5 → MEDIUM
   score ≤ 2    → LOW
   ```
   So priority reflects safety, severity, number of people affected, academic impact and urgency, which are the
   factors the project brief asks for, rather than a single keyword.

## Distribution

| Category | Rows | | Priority | Rows |
|---|---|---|---|---|
| Infrastructure | 198 | | HIGH | 597 |
| Electrical | 174 | | MEDIUM | 785 |
| Computer Laboratory | 156 | | LOW | 274 |
| Water Supply | 150 | | | |
| Other | 150 | | | |
| Internet / Network, Sanitation, Transportation | 144 each | | | |
| Canteen, Classroom, Library | 132 each | | | |

## Known limitations

* Vocabulary is narrower than real student writing (no Hindi/Marathi mixed text, slang or very long stories).
* Labels follow a rubric, not the judgement of real HODs.
* Within an issue, rows are near-paraphrases. That is why evaluation uses a **grouped split by `issue_id`**,
  never a random row split, which would leak templates and inflate scores.

## Replacing it with real data

Export reviewed complaints (title + description, final category, final priority) and append them; the
application already does this automatically: every complaint an Admin/HOD confirms or corrects is added as
training data the next time the models are retrained (Super Admin → AI model → Retrain, or every deploy).

## Licence

Created for the *AI Smart Complaint Analyzer & Priority System* diploma project. Released under
**Creative Commons Attribution 4.0 (CC BY 4.0)**: you may reuse and adapt it with attribution.
