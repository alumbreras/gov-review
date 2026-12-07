# gov-review · web app (v0.2)

Reads official gazettes (Spain's BOE, Catalonia's DOGC and Catalan local regulations) and, only when you press
**▶ Analyze** on an act, calls a language model to extract facts with verbatim citations, run a class analysis
in three layers and audit it for bias with a second model.
Single-user tool: locally it listens on 127.0.0.1 only; deployed, it sits behind Google sign-in (IAP). Nothing is published. The UI is available in English and
Spanish (it follows the browser language; switch it in the header).

## Run
```bash
python3 -m venv web/.venv && web/.venv/bin/pip install -r web/requirements.txt
web/.venv/bin/uvicorn app:app --app-dir web --host 127.0.0.1 --port 8800
```
Open http://127.0.0.1:8800. Without a key it runs in **mock mode**: the gazettes are real, the analyses are fake.

## Database
By default the app stores everything in SQLite (`web/data/gov.db`). To use PostgreSQL, as in deployment:
```bash
docker run -d --name gov-review-pg -p 127.0.0.1:5438:5432 -e POSTGRES_USER=gov -e POSTGRES_PASSWORD=gov-local \
  -e POSTGRES_DB=gov -v gov-review-pg-data:/var/lib/postgresql/data postgres:16
echo 'DATABASE_URL=postgresql://gov:gov-local@127.0.0.1:5438/gov' >> web/.env
web/.venv/bin/python web/migrate_sqlite.py    # optional: bring over an existing SQLite store
```

## Use a real model
1. Copy `web/.env.example` to `web/.env`.
2. Set your key (`OPENAI_API_KEY`, `DEEPSEEK_API_KEY` or `OPENROUTER_API_KEY`), `MODEL`, the provider's prices
   per million tokens and `MONTHLY_LIMIT_USD`. With a limit and prices, the app will not start anything that
   would exceed it.
3. The audit should use a different model (`PROVIDER_AUDIT`, `MODEL_AUDIT`).
4. An open model served locally (Ollama, vLLM, llama.cpp) works with `PROVIDER=local` and `LOCAL_BASE_URL`.
5. `OUTPUT_LANG` sets the language of the generated analyses as a code (`es`, `en`, `fr`, `ca`; default `en`), the
   same for every act whatever its country; quotes stay in the original language. Each run of an analysis is
   stored as a new version of that act in that language. The older `OUTPUT_LANGUAGE` (a name) still works.
6. The press step (method step 3) is **off by default** (`PRESS_ENABLED=1` turns it on). It searches each outlet
   enabled in `web/media.yaml` with OpenAI's web search, one call per outlet, only on the outlet's main site and
   only for high-priority acts. It needs `PROVIDER=openai` and `PRICE_WEB_SEARCH_USD_KCALL`; other providers
   skip it. Off because, in a trial on 2026-12-06, OpenAI's index found one side of the reference pair only
   through a regional edition, so the synthesis would compare unequal evidence. Only a synthesis that names no
   outlet or party reaches the analysis step. `web/media.yaml` is public and open to corrections.
7. **Explore** (`#/explore`): every act on a map by topic, and search by topic. One embedding per act: its title
   without legal boilerplate («Real Decreto N/2026, de…», «Aprovació inicial de l'expedient…»; rules per language,
   source or act type in `web/formulas.yaml`) plus the official subject terms where the source gives them (OpenAI `EMBED_MODEL`, 512 dimensions,
   `PRICE_EMBED_USD_MTOK`; vectors are stored per model, so models can be compared on the same acts), laid out in
   2D with t-SNE. «Add new acts to the map» embeds what is missing and redraws the map; its cost counts in the
   monthly spend. A search embeds the query (rate-limited per instance, also counted in the spend) and lists the
   closest acts; the query's place on the map is an approximation (next to its closest act).
8. **Decree-laws** (Spain): a *Real Decreto-ley* is in force from publication, but the Congress must validate or
   repeal it within 30 days (Constitution, art. 86). The BOE resolutions that publish each decision are linked to
   their decree-law (`decree_laws.py`, by number and year, no LLM): the list and the act page show «validated»,
   «repealed» or «no Congress vote found yet», and the resolutions themselves are hidden from the feed.

## Deploy (Google Cloud Run)
`scripts/deploy_cloud.sh` deploys the app as a container (`web/Dockerfile`) on Cloud Run, with its own Cloud SQL
PostgreSQL instance and Identity-Aware Proxy in front, so only the accounts you list can open it. It is a **dry
run by default**: it prints every command and runs none. Settings go in `scripts/deploy.local.env` (copy
`scripts/deploy.env.example`); the LLM keys are copied from `web/.env` to Secret Manager without being shown.
```bash
scripts/deploy_cloud.sh infra sql migrate secrets build service iap verify   # read the plan
scripts/deploy_cloud.sh --apply infra                                         # then step by step
scripts/deploy_cloud.sh --apply deploy                                        # later updates
```
- One instance at most (`--max-instances=1`): sync status and the monthly spending check live in memory.
- CPU stays allocated after each response (`--no-cpu-throttling`), because analyses run in the background.
- For a project without a Google Cloud organization, IAP needs a one-time setup in the console: an OAuth
  consent screen (External, with the allowed users as test users) and a custom OAuth client for IAP.
- Cost: about 10 EUR/month for the `db-f1-micro` database, plus Cloud Run only while it is used, plus the LLM.

## Sources (configurable)
Sources live in `sources.yaml`: URLs, field mapping and priority rules. Each one uses an adapter from
`sources/` with two methods, `list_acts(since, until)` and `text(act)`, returning acts with a common schema
(prefixed id, source, jurisdiction, level, issuer, act_type, stage, lang, ELI…).

| Source | Adapter | Covers | Text |
|---|---|---|---|
| BOE | `boe` | Spain, national level (section I) | BOE XML |
| DOGC | `socrata` (generic, works for other Socrata portals) | Generalitat de Catalunya | Akoma Ntoso, Spanish version |
| CIDO | `cido` | Regulation notices from the 947 municipalities of Catalonia, with their stage | BOPB PDF; other gazettes, HTML |

To add another region, country or city: one entry in `sources.yaml` and, if the format is new, an adapter.
Standard identifiers and formats are used where they exist (ELI, Akoma Ntoso, ISO territory codes) so that
equivalent acts can be linked across countries later.

Known limits: local decisions that never go through a gazette (council resolutions, motions) and decisions *not*
to do something do not appear in any feed. Initial approvals are often just a notice without the text.
For local acts the model sees the council's name, which may reveal who governs.

## Pieces
- `sources/`: one adapter per gazette. Cache in `data/cache/`.
- `pipeline.py`: steps 2 (facts with verbatim citations), 5 (class analysis in three layers), 6 (audit with
  another model) and 7 (code verification: every quoted fragment is searched verbatim in the official text).
- `prompts/`: instructions for each step, derived from `laws/RUBRIC.md`. Editable.
- `static/index.html`: the whole UI. All user-facing strings are in the `I18N` object; add a language there.
- `llm.py`: single interface for any OpenAI-compatible API; records tokens and cost per step.
- `db.py`: storage (acts, steps, reviews). PostgreSQL when `DATABASE_URL` is set; otherwise SQLite in
  `data/gov.db`, so a fresh clone runs with no database server. `migrate_sqlite.py` copies an existing SQLite
  store into PostgreSQL (idempotent).
- `decree_laws.py` + `static/decree.js`: parliamentary status of decree-laws (item 8 above).
- `/viewer/`: the pilot's hand-written briefs, only if `laws/viewer/` exists locally (not in the public repo).

## Limits of this version
- Press (step 3) is off by default and there is no external evidence yet (step 4): analysis confidence is
  forced to «low».
- Very long texts (omnibus decrees) are cut at 150,000 characters; the page says so.
- Priority comes from simple rules in `sources.yaml` (act type, stage, title); no semantic filter yet.

## License
AGPL-3.0-or-later. See [`../LICENSE`](../LICENSE) and the root [`README.md`](../README.md) for the content license.
