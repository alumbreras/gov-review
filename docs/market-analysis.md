# Market analysis: similar initiatives worldwide (2026-12-05)

A first scan of projects that do part of what gov-review does. It is based on web searches run on 2026-12-05;
most sources are the projects' own pages, so their impact claims are self-reported. Items marked **not verified**
could not be confirmed in this round.

## Summary

No project was found that combines all of the following:

1. analysis of **every new act as it is published**, with an explicit and public framework for **who gains and
   who pays**;
2. **verified verbatim citations** and a **bias audit by a second model**;
3. **effect ranges with stored, falsifiable predictions** checked at 12 and 24 months;
4. **local public procurement monitoring** with the same method.

Each piece exists somewhere. The combination, and especially the falsifiable predictions, is what sets gov-review
apart. Summarising laws with AI is already common; the difference has to come from the method, not the technology.

## 1. AI summaries of legislation (closest to the web app)

| Project | Where | What it does | What it does not do |
|---|---|---|---|
| [CalMatters Digital Democracy](https://calmatters.digitaldemocracy.org/) | California; Hawaii since 2025 | Newsroom + university (Cal Poly) + AI. Cross-references votes, committee testimony, donations and bills; an AI tool suggests story ideas to reporters | Tracks legislators, not the effect of laws |
| [Legi-Assist](https://ai.maryland.gov/ai-maryland/ai-case-studies/legi-assist) | Maryland state government | **Open-source** plain-language bill summaries; **each agency supplies its own LLM API key** | Effect analysis |
| [BillTrack50](https://www.billtrack50.com/info/blog/artificial-intelligence-summaries) | US states | Free AI summaries on every bill page and in the API, with a button to **report an inaccurate summary** | Who gains or loses |
| [Plural](https://pluralpolicy.com/blog/summarizing-bills-with-generative-ai/) | US | Paid AI summaries, including changes between bill versions | Who gains or loses |

Notes:
- Digital Democracy's best-known finding: many popular bills die because legislators **do not vote**, rather
  than vote against ([CBS](https://www.cbsnews.com/losangeles/news/california-lawmakers-kill-popular-bills-not-voting/)).
  It was funded by foundations (Knight, Arnold Ventures, Lodestar)
  ([about](https://calmatters.digitaldemocracy.org/about-digital-democracy)) and expanded to Hawaii with Honolulu
  Civil Beat ([CalMatters](https://calmatters.org/inside-the-newsroom/2025/10/digital-democracy-hawaii/)).
- Legi-Assist is the precedent for the bring-your-own-key model decided in #15.

## 2. Quantitative distributional analysis (layer 1 done with numbers)

- [PolicyEngine](https://github.com/PolicyEngine): US and UK nonprofit, **open source**.
  - **What it does:** tax-benefit microsimulation. Users design a reform and see winners and losers, poverty and
    inequality, both for the population and for single households.
  - **Official use:** HM Treasury is [exploring its use](https://www.gov.uk/algorithmic-transparency-records/hmt-modelling-policy-engine)
    (an exploration, not an adoption).
  - **Relevance to gov-review:** it is the rigorous complement, using survey-based microsimulation instead of an LLM.
    It only covers tax and benefit measures, and has no model for Spain. For measures of that kind, the method
    should cite estimates of this type rather than let the model guess.
- Spain: AIReF, Fedea and EsadeEcPol publish policy evaluations. **Not verified** in this round. The searches found
  no Spanish initiative doing distributional analysis of every act.

## 3. Parliamentary monitoring

**Europe:**

| Project | Country | Notes |
|---|---|---|
| TheyWorkForYou (mySociety) | UK | Votes, speeches and questions of each MP; mySociety also supports monitoring organisations abroad |
| [abgeordnetenwatch](https://www.abgeordnetenwatch.de/node/17) | Germany | 32 permanent staff and over 12,500 recurring donors (Dec 2025) |
| NosDéputés.fr (Regards Citoyens) | France | Volunteer association. Current status **not verified** |
| openpolis | Italy | **Not verified** in this round |
| La Fabrique de la Loi | France | **Not verified** in this round |

**Latin America:**

| Project | Country | Notes |
|---|---|---|
| [Directorio Legislativo](https://directoriolegislativo.org/en/who-we-are/) | Argentina | Includes *Civic Space Guardian*, which tracks regulations affecting civic space |
| [Transparentes.cl](https://www.elmostrador.cl/noticias/pais/2025/05/13/transparentes-nueva-plataforma-digital-permite-monitorear-proyectos-de-ley-en-el-congreso/) | Chile | By Ciudadanía Inteligente and Chile Transparente, EU-funded |
| [Monitor de Actividad del Congreso](https://www.uba.ar/index.php/ubanoticias/noticias/1417) | Argentina | University of Buenos Aires; its own figures are labelled preliminary |

These projects follow **people** (votes, speeches), not the **effect of acts**.

Sector context:
- A 2026 Bertelsmann Stiftung and Sitra study says the conditions for meaningful citizen participation in Europe are
  [deteriorating](https://www.bertelsmann-stiftung.de/fileadmin/files/BSt/Publikationen/GrauePublikationen/European_Civic_Technology_and_Citizen_Participation_Study.pdf).
- NDI reports that these organisations face
  [growing funding shortfalls](https://ndi.org/publications/tech-facilitated-parliamentary-monitoring-8-use-cases).
- Sustainability is the sector's main problem.

## 4. Public procurement (the `procurement/` section)

| Project | Where | What it does |
|---|---|---|
| [DOZORRO](https://ti-ukraine.org/en/project/analytics-for-procurement/) | Ukraine (Transparency International Ukraine) | Network of NGOs watching ProZorro tenders; 40 risk indicators and machine learning; citizens can report from each tender's page |
| [Red Flags](https://antifraud-knowledge-centre.ec.europa.eu/library-good-practices-and-case-studies/good-practices/early-warning-red-flags_en) | Hungary (K-Monitor, TI Hungary) | Checks the tenders published in TED (the EU's public procurement journal) daily with algorithms; listed by the European Commission as a good practice |
| [Hlídač státu](https://www.hlidacstatu.cz/impact-report) | Czech Republic | Small NGO cross-referencing contracts, tenders, subsidies, salaries and party donors; journalists who use it report more exclusives ([Lupa.cz](https://www.lupa.cz/clanky/michal-blaha-hlidacstatu-cz-novinari-kteri-pouzivaji-hlidace-maji-nejvic-exkluzivnich-zprav/)) |
| [Opentender.eu](https://www.hertie-school.org/en/news/detail/content/hertie-school-researchers-launch-digital-platform-to-boost-transparency-of-public-tenders) | Europe (DIGIWHIST, Hertie School) | Millions of public contracts from about 35 European jurisdictions, Spain included |
| [Civio](https://civio.es/en/action/) | Spain | Reference in Spain: investigations into contracts and pardons; won the BOSCO source-code case at the Supreme Court ([Legal Today](https://www.legaltoday.com/revista-aja/1024/articulos/4/index.html)) |

- **Red Flags** stresses the same principle as our rules: **a red flag is not proof**, it is an indication that calls
  for investigation.
- **Civio** has a section titled «Our Daily Official Gazette», probably its «El BOE nuestro de cada día» project
  (**not verified**). It is the natural ally or reference for gov-review.

## 5. Falsifiable predictions (layer 3)

No platform was found that stores predictions about the effect of each act and scores them later. The closest work is
academic:

- A method to [score forecasts on policy questions](https://faculty.wharton.upenn.edu/wp-content/uploads/2022/03/SSRN-id3954498.pdf)
  (Wharton), tested on 13 US COVID-19 policies.
- A Metaculus tournament with the Czech think tank Czech Priorities to
  [support policymaking](https://www.lesswrong.com/users/janklenha).
- A 2026 paper warns that grading predictions after the fact suffers from
  [hindsight bias](https://arxiv.org/html/2601.22444) unless **what was known at prediction time** is recorded. The
  «living brief», with a dated history of every change (`common/PROCESS-SPEC.md`), already addresses this and must
  keep doing so.

## What gov-review should take from this

1. **An «this analysis is inaccurate» button** (BillTrack50). It also feeds the human review.
2. **Study how Legi-Assist handles bring-your-own-key** before phase 2 of #15.
3. **Talk to Civio** once there is something to show: they already cover contracts and the BOE in Spain.
4. **Sustainability from the start:** many small donors (abgeordnetenwatch) or foundations (CalMatters). Decide
   before growing.
5. **Compete on method, not technology:** falsifiable predictions, verified citations, a second-model audit and the
   same criteria for every party.

## Pending checks

- Current status of openpolis, La Fabrique de la Loi, Regards Citoyens and Civio's BOE project.
- Spanish initiatives that analyse acts (AIReF, Fedea, EsadeEcPol, newsrooms) and whether any does distributional
  analysis per act.
- How Legi-Assist stores and uses each agency's API key.
