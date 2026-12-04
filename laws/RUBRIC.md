# Rubric (the same for every legal act, whoever proposes it)

## Rules
- Same criteria for every party and term of office. The rubric is applied unchanged.
- Every claim carries one of three tags: **[FACT]** (with source and link), **[INFERENCE]** (explicit deduction
  from facts) or **[JUDGMENT]** (a value judgement, marked as such).
- «Indications» and «likely effects», never certainties. If evidence is missing: «unknown».
- Do not reproduce press articles: link, outlet, leaning and a one- or two-sentence summary in your own words.
- Do not name private individuals. Public officials only by their office and their public acts.
- If you cannot verify something in a source, say so. Never invent figures, votes or quotes.

## Brief: schema
One brief per act, in Markdown with YAML front matter. (The pilot briefs predate the English schema and use
Spanish keys; the web app already stores its analyses with the English keys below.)

```yaml
id: es-lo-1-2026
title: ...
scope: national | regional | municipal
type: organic law | law | royal decree-law | by-law | other
status: proposed | in progress | passed | published | repealed
date: YYYY-MM-DD
official_source: URL (BOE, Congress, provincial gazette, council minutes)
class_relevance: high | medium | low
working_class_effect: -2 | -1 | 0 | 1 | 2 | uncertain
confidence: low | medium | high
human_verified: false
```

### A. Facts
What the act says (key points of the text, not of the press), who sponsors it, status and timeline, vote by
parliamentary group (if on record). Only [FACT] with a link.

### B. Arguments
Table with columns: position (for / against) · argument · source · outlet · **outlet's leaning** · type (data /
opinion / institutional). Minimum: 2 outlets of different leaning on each side and 1 technical or institutional
source (AIReF, Banco de España, INE, CGPJ, universities, etc.). Leaning follows the curated media list; if the
outlet is not there, add it with a short justification.

### C. Class analysis (describe the measure WITHOUT naming the party that proposes it)
1. Who bears the cost (direct and indirect)?
2. Who benefits?
3. Effect on: wage earners · precarious workers and the unemployed · self-employed and small owners ·
   large property and capital · public administration.
4. Effect on the distribution of income, wealth and bargaining power.
5. Short versus long term, with the **best version of the liberal/opposing argument** (steelman) and «what
   evidence would refute it».
6. Effect on rights or freedoms, and on who suffers it in practice.
If the act has little class relevance, say so (`class_relevance: low`) and do not force the analysis.
Close with: the `working_class_effect` score (-2..+2 or «uncertain»), confidence, and the 2-3 things that would
change the conclusion.

### C2. Expected effect: horizons, schools of thought and range (pilot format)
The score in C is not a point: it is a **range** that captures the real disagreement about the future.
1. **Rows by horizon** (immediate 0-12 months · medium 1-5 years · long, more than 5 years) and, in each one,
   the prediction of **each relevant school** (the one that expects a favorable effect for the working class
   and the one that expects the opposite, with their real mechanisms, not caricatures). Per row: mechanism,
   evidence for, evidence against, **which future data point would confirm it** and **which would refute it**.
2. **Range** `effect_range: [min, max]` on the -2..+2 scale, plus `effect_central`. If the evidence does not
   allow an estimate: «not estimable». The width of the range expresses uncertainty; it is not narrowed to look
   precise.
3. **Stored prediction**: a specific indicator, expected value or direction, and review date (12 and 24 months),
   to compare later against the data and measure whether the method gets it right.
Immediate and long-term effects are never merged into a single figure.

### C3. Three layers: design, applicability and real effect (pilot format, 2026-12-02)
A single score mixes three different questions. They are kept apart and shown together, never added up.

| Layer | Question | When it can be assessed | What feeds it |
|---|---|---|---|
| **1. Design** | If applied exactly as written, what is its effect on the working class? | On adoption | The text (A), comparative evidence (B) and C/C2. This is what `effect_range` measures today |
| **2. Applicability** | Can it actually be applied and achieve its purpose? | On adoption; updated over time | Dependencies, foreseeable loopholes and resistance (below) |
| **3. Real effect** | What has happened, and where? | At 12 and 24 months | Data by territory: where it applies versus where it does not |

**Layer 2: what is recorded.**
1. **Dependencies.** Which parts depend on another administration (region, municipality), a regulation,
   funding or an index that does not exist yet. Deadlines, and whether there are consequences for not acting.
2. **Foreseeable loopholes.** Which behaviour lets people avoid the purpose of the act (for example, moving from
   regular rentals to seasonal rentals). A loophole is a **design flaw** if it was warned about during the
   legislative process (amendments, reports by the Consejo de Estado, CGPJ, CNMC, AIReF, hearings) or in the
   published evidence from other places, and the act did not close it.
3. **Resistance.** Who has the incentives and the capacity not to apply it or to block it: administrations,
   appeals to the Constitutional Court, market reaction.
4. **Application map.** By territory: applies / does not apply / partially, since when, who governs there, with
   the official source for each statement.

Layer 2 scale (no number): **high** (applies by itself or its implementing rules already exist, no known
loopholes) · **medium** · **low** (depends on third parties with opposite incentives, or leaves loopholes that
were warned about).

**Attribution: a flaw in the act is not the same as a blockade by others.**
- That an administration does not apply the act is a [FACT] with a citation. Why it does not is an [INFERENCE] or
  a [JUDGMENT] and is marked as such. Its stated reasons are recorded, with a source.
- A design flaw (a loophole warned about and not closed) lowers layer 1. A blockade by others does not lower
  layer 1, but it does lower layer 2, and the brief explains who blocks it.
- **Inversion test applied to layer 2:** «the law was good but they sabotaged it» is a convenient excuse for any
  side. Mandatory question: if the act came from the opposite side and the blockade from your own, would you
  describe it the same way?

**Layer 3: the blockade as a natural experiment.** When some territories apply the act and others do not, their
evolution is compared (before and after). The method is recorded (descriptive, difference-in-differences,
synthetic control) together with its limits: the territories differ in other ways, and the decision to apply the
act is not random.

**Brief headline.** On adoption, layers 1 and 2 are shown. When data exist, layer 3 is added next to them. No
average of the three is ever computed.

Additional front matter:
```yaml
design_layer: {range: [min, max], central: x, confidence: low|medium|high}
applicability_layer: high | medium | low
real_effect_layer: not assessed | {range: [min, max], central: x, confidence: ..., date: YYYY-MM-DD}
```

### D. Bias audit
- **Inversion test:** if the opposite side proposed the same measure, would you write the same in C?
- What a right-leaning reader and a left-leaning reader would say about this brief, and which of their
  criticisms is fair.
- Which data you looked for and did not find.
- Which part of C depends on your framework (class) and not on the facts.

### E. What should be checked
Open questions or data to request. This feeds a human reviewer or an access-to-information request.
