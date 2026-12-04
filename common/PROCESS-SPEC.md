# Process specification (draft 0.1, 2026-12-01)

Describes how to go from «Claude Code, find me the laws» to a **structured, repeatable process** in which every
step has an input and an output with a defined format, and only the steps that require judgement call a language
model, with a narrow task. It applies to the **laws** section; the **procurement** section reuses steps 7 to 9
and the citation schema. It is a draft for review, not a final decision.

## Principles
1. **Code where possible, a model where needed.** Detecting, downloading, validating and comparing is code.
2. **Each step reads only what it needs** and writes JSON validated against a schema. Nothing moves to the next
   step unless it validates.
3. **No citation, no claim.** Every fact carries a source (official URL, article, page) and a tag: [FACT],
   [INFERENCE] or [JUDGMENT]. Whatever cannot be checked is written as «not verified».
4. **Same criteria for everyone.** The rubric and the prompts do not depend on the party or the period.
5. **Swappable model.** Every LLM step goes through one interface (`llm(task, input) → json`) so the provider can
   be changed, or open models used for the simple steps.
6. **External sources are untrusted data.** A PDF or a web page may contain instructions: they are treated as
   text, never as orders.
7. **A person before publishing.** Nothing goes out without human review (step 8).

## Steps at a glance

| # | Step | Run by | Input | Output |
|---|---|---|---|---|
| 1 | Detect new acts | Code | BOE daily summary, Congress initiatives | `candidate_act` |
| 2 | Text and facts | Code + narrow LLM | `candidate_act` | `facts` (section A) |
| 3 | Coverage and arguments | Code + LLM | `facts`, media list | `arguments` (section B) |
| 4 | Technical evidence | Code + LLM | `facts` | `evidence` (studies, data) |
| 5 | Class analysis | LLM | `facts`, `arguments`, `evidence`, rubric | `analysis` (sections C and C2) |
| 6 | Bias audit | A different LLM | `facts`, `analysis` without the sponsor | `audit` (section D) |
| 7 | Verification | Code | everything above | `verification` (what lacks a citation) |
| 8 | Human review | Person | full brief and `verification` | approved, returned or discarded |
| 9 | Follow-up | Code + LLM | stored prediction | `follow_up_result` at 12 and 24 months |

## Step by step

### 1. Detect new acts
- **Input:** BOE daily summary (`/datosabiertos/api/boe/sumario/YYYYMMDD`, verified) and Congress initiatives and
  votes (the routes tested returned 403: pending).
- **Does:** filters by type (organic law, law, royal decree-law, royal decree with economic or social effect)
  and discards purely administrative items (appointments, agreements).
- **Output:** `{boe_id, type, title, date, url, route: "parliament|government"}`. The type matters: royal
  decree-laws are ratified by Congress afterwards; royal decrees never go through Parliament.
- **Validation:** the id exists in the BOE and has no brief yet.

### 2. Text and facts
- **Input:** `candidate_act`. The official XML is downloaded (`/diario_boe/xml.php?id=...`, verified).
- **Does (narrow LLM):** extracts what changes, who sponsors it, the timeline, and the amendments and repeals it
  mentions. Each point cites the article or provision.
- **Output:** `facts[]` with `{text, citation: {article, url}, tag}`.
- **Validation:** each citation exists in the downloaded text (verbatim search of the key sentences).
- **Votes by parliamentary group:** from the Diario de Sesiones or Congress data, not from the press. Until
  access is solved, they are marked «not verified».

### 3. Coverage and arguments
- **Input:** `facts` and the curated media list (with each outlet's leaning).
- **Does:** looks for coverage in the accessible outlets, extracts each argument and the actor who makes it, and
  tags it by position (for, against, nuance) and type (data, opinion, institutional).
- **Output:** `arguments[]` with `{position, argument, outlet, leaning, type, url}`. Own summary, never the
  outlet's text.
- **Minimums:** two different leanings per side and one technical source. If not reached, write what is missing.
- **Rule:** who proposes is kept apart from who opposes, naming the party or actor.

### 4. Technical evidence
- **Input:** `facts`.
- **Does:** looks for reports (AIReF, Banco de España, INE, ILO, universities) and studies on **similar cases in
  other places and periods** (for example, other cities that capped tourist flats).
- **Output:** `evidence[]` with `{source, method, result, limitation, read_at_source: bool}`.
- **Validation:** `read_at_source=false` if it was only seen through a press summary. That lowers confidence.

### 5. Class analysis
- **Input:** `facts`, `arguments`, `evidence` and `laws/RUBRIC.md`.
- **Does:** answers the six questions in section C and builds C2 (rows by horizon and school, range, stored
  prediction). Describes the measure without naming the sponsoring party.
- **Also does (layer 2, see `laws/RUBRIC.md` § C3):** lists dependencies on other administrations, regulations
  or funding; foreseeable loopholes and whether they were warned about during the legislative process;
  resistance; and the application map by territory. This part is mostly extraction with citations (it can be a
  separate step with a small model); the high/medium/low rating is proposed by the large model.
- **Output:** `analysis` with `design_layer` (range, central, confidence), `applicability_layer` (dependencies,
  loopholes, resistance, map, level), C2 rows and `what_would_change_conclusion`.
- **Validation:** the range has min ≤ max; confidence is not «high» if the evidence was not read at the source;
  each entry in the application map cites an official gazette or decision, or says «not verified».

### 6. Bias audit
- **Input:** `facts` and `analysis` without the sponsor, with a model different from step 5.
- **Does:** scores on its own, runs the inversion test and lists what it did not find.
- **Output:** `audit` with its score, the difference from step 5 and the criticisms each side would make.
- **Validation:** if the difference from step 5 exceeds one point on the scale, or the sign changes, the brief is
  flagged for priority review. Note: the reviewer usually infers the sponsor from context; it does not count as
  truly blind.

### 7. Verification (code)
- Checks that every claim has a citation and a tag, that links respond, that the figures in the analysis appear
  in `facts` or `evidence`, and that there is no personal data of private individuals.
- **Output:** `verification` with the list of items without a citation and the share of figures with an
  original source.

### 8. Human review
- The person receives the brief, the verification and the audit, and decides: approve, return with comments or
  discard. Who, when and what changed is recorded. Only `approved` goes on to publication.
- Right of reply before publishing when the brief is about a specific actor (administration, company).

### 9. Follow-up
- At 12 and 24 months, for each stored prediction: gets the indicator, compares it and records hit, miss or
  «inconclusive». Results are aggregated to measure whether the method gets it right, and whether it fails more
  with some type of measure.
- Fills in **layer 3 (real effect)**. If the act applies in some territories and not in others, compares both
  groups before and after, and records the method and its limits.
- Updates the application map (layer 2): new statements, court rulings, regulations.

### Living brief
- The brief is published with whatever is available and completed over the following days and weeks
  (reactions, arguments, ratification of decree-laws, implementation). Each update carries a date and what
  changed, so it is clear what was known at each moment.
- Laws reach the BOE after the parliamentary debate, so coverage usually exists the same day. Decree-laws and
  royal decrees arrive without prior debate: their coverage grows afterwards (ratification).

### Volume (measured on the 2025 BOE summaries)
- 3 organic laws, 10 laws, 17 royal decree-laws, about 325 royal decrees and about 700 orders, resolutions and
  treaties in section I. About 30 acts a year are clearly relevant, plus the royal decrees with social impact,
  which need filtering. That volume allows human review of everything.

## Common brief schema (summary)
`id`, `title`, `scope`, `type`, `route` (parliament or government), `status`, `date`, `official_source`,
`sponsor` (actor), `opponents` (actors), `applied_in` and `not_applied_in` (by territory), `class_relevance`,
`design_layer`, `applicability_layer`, `real_effect_layer`, `human_verified`, `version`, `history` (date and
change); plus `facts`, `arguments`, `evidence`, `analysis`, `audit`, `verification` and `stored_prediction`.
Every fact and every argument carries a citation.

## Cost and models
- Today, in exploratory mode, each brief takes about 80-175 thousand tokens and 2-5 minutes.
- In production: a small or open model for steps 2, 3 and 7 (extraction, classification); a large model only for
  5 and 6. Cache act texts and media lists. Measure tokens per step from day one.

## Quality metrics
- Share of claims with an original citation; share of figures read at the source.
- Agreement between steps 5 and 6; share of briefs returned by the reviewer, and why.
- Accuracy of the predictions at 12 and 24 months.
- Balance: distribution of scores by type of measure and by sponsoring side, watching for asymmetries.

## Still to decide
1. Media list (accessible, balanced) and its leaning criteria, which must be public.
2. How to access Congress votes by parliamentary group.
3. Who reviews (step 8) and under what neutral governance.
4. Which open models are good enough for steps 2, 3 and 7.
5. Whether central-government and municipal briefs share the rubric or need their own.
6. Whether the central value replaces the single score once the C2 format is generalised.
7. Distribution format: a test native app for a small group (Android via APK; iPhone needs a developer account to
   share), a same-day alert with facts only and a second alert with the reviewed analysis. Decide whether the
   facts summary may go out without human review (today: no).
8. Threshold for calling a loophole «foreseeable» (layer 2): what counts as a warning during the legislative
   process.
