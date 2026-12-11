https://github.com/user-attachments/assets/70790921-ce95-45e4-a833-73ceb1c17aea
# RAKSHAK – DPR appraisal assistant (NHAI Hackathon 8.0)

**RAKSHAK checks a highway DPR against itself.** It reads Schedule B, the DPR reports, the plan & profile drawings, the general arrangement drawings (GADs), the TCS schedule and the cost estimate. Then it:

* matches every bridge, underpass and culvert across all of them;
* checks geometry and clearances against the project's own Schedule B or the cited IRC clause;
* writes the **observation sheet**. Each observation lists the document, page or sheet row, the value read, the requirement and clause relied on, a severity (Critical / Major / Minor / Advisory) and a suggested compliance action.

It assists the reviewing officer and does not replace them. Every observation is marked *machine-generated – for review by the NHAI officer*.

> Sample packs are **synthetic** and labelled as such on every page. Rule values marked **VERIFY** in `backend/app/engine/data/geometric_rules.json` must be confirmed against the current edition of the cited code. Where Schedule B states a requirement, RAKSHAK uses and cites the Schedule B value instead.

## How it maps to the problem statement

| Brief (Hackathon 8.0) | What RAKSHAK does | Where |
|---|---|---|
| i. Automated information extraction | Classifies each document by role, rebuilds table rows from word positions, reads drawing labels and GAD title blocks, reads workbook rows | `engine/extract/technical.py`, `engine/ingest/pack.py` |
| ii. Technical validation | Curve radius against R = V²/127(e+f), design speed against the project design speed, superelevation, ruling/limiting gradient, vertical clearance against Schedule B (else IRC:SP:84) | `engine/checks/technical.py` · `GeometryCheck`, `TS-CLEARANCE-MIN` |
| iii. Technical schedule validation | **Structure register**: every structure × every document (Schedule B, DPR, plan & profile, GAD, estimate). Flags chainage, span, clearance and type differences, omissions and superseded estimate sheets. Also checks restricted-speed stretches (Schedule B against Schedule D) and curve design speeds against them | `StructureRegisterCheck`, `GeometryCheck`, UI tab *Structure register* |
| iv. Completeness & consistency | Structures missing from a document, summary counts that disagree with the lists, TCS gaps/overlaps, required DPR chapters, report-vs-estimate contradictions, BOQ arithmetic | `TS-STRUCT-*`, `TS-TCS-COVERAGE`, core checks |
| v. Automated observations | Excel observation sheet (severity, evidence, value, requirement, clause, action, reviewer decision, consultant reply, compliance status), plus PDF/JSON/CSV | `engine/reports/observation_sheet.py` |
| Evidence for every observation | The quoted row or label, with the cited row outlined on the rendered source page | `/api/engine/runs/{id}/source` |
| No unsupported assertions | Every value comes from a quoted row; LLM extraction (optional, off by default) is accepted only if its quote is on the cited page; project data is never sent to an external service | `engine/extract/grounding.py` |
| Assist, not replace | Accept / Not accept / Refer to domain expert, each with a mandatory reason, recorded in every export | Observations tab |
| Which document is wrong? | Truth discovery (Dawid–Skene EM): each document's reliability is learnt from every structure, and every disputed value gets a posterior and the document most likely in error | `engine/inference/truth.py` |
| One cause, one observation | Sequence alignment (Needleman–Wunsch) of every document to Schedule B along the road, plus change-point segmentation. A stretch drawn on another chainage system becomes one TS-CHAINAGE-SHIFT observation instead of dozens | `engine/inference/align.py` |
| What might the review have missed? | Capture–recapture bound on unread structures; Wald SPRT spot-check of the structures marked consistent; Clopper–Pearson precision bound for each rule | `engine/inference/risk.py`, Assurance tab |
| Geometry from first principles | Transition length, required superelevation (IRC:SP:84 caps), vertical-curve K against the sight distance claimed, L = K·A, minimum length, and the project's K table against IRC:SP:23 | `engine/checks/geometry_math.py` |

## 60-second quickstart

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
python tasks.py setup                              # Python deps, frontend build, DB migration
python tasks.py demo                               # http://127.0.0.1:8000 → "Load sample DPR"
```

Requires Python 3.12+ and Node 22+. `docker compose up --build` is provided as well. No API key and no internet are needed, and a sample review takes about 0.3 s.

| Command | What it does |
|---|---|
| `python tasks.py test` | 120 unit, property, golden, API, robustness, technical-schedule and AI-assist tests |
| `python tasks.py eval` | Benchmark on held-out synthetic packs → `evaluation/RESULTS.md` |
| `python tasks.py samples` | Regenerate `samples/clean|moderate|heavy` (byte-identical for a seed) |
| `python tasks.py e2e` | Browser test: load sample → open observation → decide → tamper test → export |

## What a reviewer sees

1. **Overview**: observations by severity and how many structures agree across all documents.
2. **Structure register**: one row per structure, one column per document. Green means the document agrees, orange means it differs, red means the structure is not found there. Click a cell to see the source page with the row outlined.
3. **Geometry & TCS**: curves (report radius against drawing radius against the minimum for the design speed), gradients and TCS coverage.
4. **Assurance**: estimated unread structures, a sequential spot-check panel and a precision bound for each rule.
5. **Observations**: each one with the formula and real numbers, value found, requirement, clause relied on, suggested action and the evidence pages. The officer accepts, rejects or refers it, with a reason.
   Chainage, span and clearance observations also show which document is most likely wrong, with the posterior probability of each value.
6. **Observation sheet (Excel)**: ready to send to the DPR consultant, with *Consultant reply* and *Compliance status* columns.

![Structure register](documentation/screenshots/register.png)
![Observation with evidence](documentation/screenshots/observation.png)
![Which document is wrong](documentation/screenshots/truth.png)
![Assurance](documentation/screenshots/assurance.png)

## Architecture

```
PDF / XLSX / CSV / PPTX
   │  ingest: page text + visual rows (words grouped by baseline, cells by gap) + text blocks (drawing labels)
   ▼
role classifier ─ Schedule B · DPR report · plan & profile · GAD · estimate · TCS schedule · other
   │
   ├─ technical extractor ─► StructureRecord (type, chainage, span, clearance, length)
   │                         CurveRecord · GradientRecord · TcsSegment      (each with document/page/row + quote)
   ├─ fact extractor + grounding gate (optional LLM; quote must be on the cited page)
   ▼
structure register (type + chainage ±60 m; Schedule B rows are anchors)
   ▼
checks: technical (register, geometry, TCS) · core (arithmetic, contradictions, duplicates, completeness, standards)
        · optional post-sanction financial screening (off by default)
   ▼
observations (Critical / Major / Minor / Advisory) ─► FastAPI ─► React UI · Excel observation sheet · PDF · JSON · CSV
```

## Accuracy

* **Supplied (real) pack.** RAKSHAK produced 47 observations, and all 47 were confirmed by hand against the cited page or row. Structures read from the Schedule B lists equal Schedule B's own summary table for every type. Full method and aggregate results are in [evaluation/REAL_DATA.md](evaluation/REAL_DATA.md). The observation-level log is restricted and not in this repository.
* **Mathematical layer on the real pack.** Geometry was recomputed for 100 horizontal and 130 vertical curves; all are compliant, with 0 false alarms. No chainage shift was found. The bound on unread structures is ≤ 0.11 (95 %). Truth discovery resolves 15 observations, including a 1-to-1 tie and 2 where Schedule B itself is the odd one out. The 47 of 47 confirmed observations give a precision bound of ≥ 0.938 (95 %).
* **Synthetic held-out packs** (seeds 101–110, 30 packs): every injected technical discrepancy was found (509 of 509; recall and precision ≥ 0.994 at 95 %), with 0 false alarms on clean packs. Ablation: with sequence alignment switched off, the same packs give 383 false and 21 missed technical observations. Truth discovery named the wrong document in 100 of 100 cases; "Schedule B is always right" managed 70. In a simulation with unreliable documents it breaks 1-to-1 ties correctly 70–80 % of the time, against 48–51 % for majority vote, and is calibrated to within 0.01. The generator and the checks were written by the same team, so this is a consistency check, not field accuracy. See [evaluation/RESULTS.md](evaluation/RESULTS.md).
* **Layout stress test:** 6 of 8 layouts the generator never produces are read fully and 2 partly. Regression tests for every layout seen in the real pack use invented values.

## Supplied (restricted) data

The sample DPR material supplied for Hackathon 8.0 is restricted to the hackathon. It is **never committed** to this repository and never sent to an external service. To review it locally, set `RAKSHAK_REAL_PACK_DIR` to the folder before `python tasks.py demo` and use the "Supplied DPR pack (restricted)" button. The adapter reads every PDF (schedules, plan & profile, GADs, reports) and workbook in place. The first read takes about a minute for a full drawing volume; the parsed pack is then cached in `var/` (git-ignored), so each later review takes about 4 s. Verification notes and screenshots go to `submissions/restricted/`, which is git-ignored.

## Documents

[METHODS.md](METHODS.md) · [LIMITATIONS.md](LIMITATIONS.md) · [ASSUMPTIONS.md](ASSUMPTIONS.md) · [DEMO_SCRIPT.md](DEMO_SCRIPT.md) · [PITCH.md](PITCH.md) · [DATA_INVENTORY.md](DATA_INVENTORY.md) · [evaluation/RESULTS.md](evaluation/RESULTS.md)

## Also included

* **Review workspace** (`#/workspace`): a project-based workspace with persistent documents, OCR, claims and the Schedule B compliance checks used during the first build.
* **Optional post-sanction financial screening** (tick the box on the landing page, or pass `modules: ["technical","core","financial"]`): rate benchmarking, change-order integrity, escalation, Benford screening and tender checks. Most of these need records that do not exist at DPR stage, so they are off by default.
* **AI assist** (tick the box on the landing page). It reads table rows the rules cannot, accepting a value only if it is printed in that row, and it drafts the covering memo, which is validated against the observations.
  * Local model, the only option for restricted data: install [Ollama](https://ollama.com), run `ollama pull qwen2.5:7b-instruct`, then set `RAKSHAK_LLM_PROVIDER=ollama`. Nothing leaves the machine.
  * Synthetic data only: `pip install -r backend/requirements-llm.txt`, then set `RAKSHAK_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`.
  * Without a provider, the deterministic reader and a template memo are used.
