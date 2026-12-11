# Methods

Every check is a pure function `Check.run(project) -> list[Finding]` in `backend/app/engine/checks/`. Thresholds live in `backend/app/engine/data/rules_config.json` and are configurable heuristics, tuned only on the train seed. Each formula below has hand-computed tests in `tests/engine/test_math.py` and, where stated, property tests in `tests/engine/test_properties.py`.

## Technical-schedule validation (the focus of the Hackathon 8.0 brief)

Code: `backend/app/engine/extract/technical.py` (extraction), `backend/app/engine/checks/technical.py` (checks), `backend/app/engine/data/geometric_rules.json` (rule pack). Tests: `tests/engine/test_technical.py`.

| Step | Method (as implemented) | Guard against false observations |
|---|---|---|
| Document role | File name, then first-page text: `schedule b` → schedule; other schedules (A, C, D) → other; `plan & profile`; `GAD` / `general arrangement`; `TCS schedule`; cost estimate / BOQ workbooks; DPR / main / design report | Schedules A/C/D (site, facilities, specifications) and "other" documents never enter the register |
| Table rows | Words grouped by baseline (\|Δy\| ≤ 2.5 pt) and split into cells at horizontal gaps > 14 pt; cells joined by " \| " | Header rows (cells with names, no values) set the column meaning: span, clearance, length, radius, design speed, superelevation, gradient |
| Structure rows | Type from a controlled vocabulary (LVUP / SVUP before VUP; ROB, flyover, major/minor bridge, box/pipe/slab culvert, PUP/CUP); chainage `km+mmm` (prefixes Km, Ch., Chainage); span `n × s [× h]` with chainage digits masked; clearance and length from their columns or labels | A table title sets the type for following rows; numbered headings reset it; tables titled *existing / inventory / condition survey* are skipped; rows with two chainages (stretches) are not structures |
| Drawings | Plan & profile: one record per text block holding a type and one chainage. GAD: one structure per sheet, from the title block ("… AT KM x+xxx") and notes (SPAN ARRANGEMENT, VERTICAL CLEARANCE, OVERALL LENGTH) | Blocks with several chainages are skipped rather than guessed |
| Register | Per type, Schedule B rows are anchors; each other mention joins the nearest same-type structure within ±60 m that has no mention from that document yet | A role is checked for omissions only if ≥ 3 structures were read from it |
| Omission | Structure present in ≥ 1 role, absent from another active role (GADs only for underpasses, bridges, ROB, flyover) | Critical when absent from Schedule B (contractual scope), Major otherwise |
| Chainage | `max |ch − ch_anchor|` > 5 m → Minor, > 20 m → Major | — |
| Span / clearance | More than one normalised span (`2x10`, `1x3x3`) → Major; clearance spread > 0.05 m → Major | Spans compared after normalisation (`2 x 10.0 m` = `2x10`) |
| Clearance requirement | `min(vc) < required`; required = Schedule B "minimum vertical clearance" table if stated, else `geometric_rules.json` (VUP 5.5, LVUP/SVUP 4.0, PUP 3.0; VERIFY) → Critical | The source of the requirement is cited in the observation |
| Summary counts | "Box Culverts = n Nos" in a report vs the number of listed structures of that type in Schedule B → Minor | — |
| Curve radius | `R_min = V²/(127(e+f))`, e = 0.07, f = 0.15, rounded up to 5 m (100 km/h → 360 m; 80 → 230); V = curve design speed, else the Schedule B design speed → Major | Formula and parameters shown in the observation; VERIFY |
| Curve speed / mismatch / superelevation | Curve V < project V → Major; radius differs report vs drawing > 1 m → Major; e > 7 % → Major | — |
| Gradient | \|g\| > 3.3 % (limiting) → Major; > 2.5 % (ruling) → Advisory | VERIFY |
| TCS coverage | Per document, sorted stretches: gap > 1 m, overlap > 1 m, or the last stretch ending > 5 m before the project end → Major | — |

| Type difference | A structure read from one document only, with a related type (e.g. box culvert vs canal syphon; VUP vs LVUP) at the same chainage elsewhere → Major | Related-type groups: culverts and syphons; underpasses; minor and major bridges |
| Superseded estimate sheet | A workbook sheet where ≥ 3 structures and ≥ 50 % of its structures match no other document → one Minor observation; the sheet is left out of the comparisons | A current sheet with a few differences is reported structure by structure |
| Single-document structure | Found in one document only → one observation (Minor if only in the estimate, Major otherwise) | Omissions are checked per (document, structure type), so a report that only gives counts is not penalised |
| Restricted-speed stretches | Stretches with a stated lower design speed; every one in Schedule B must lie inside Schedule D's list (the list Schedule B refers to) → Major | Schedule D is the authority when present |
| Curve design speed | Curve (alignment report) designed below the project speed outside the listed stretches → Major, or Advisory when the radius already meets the minimum for the project speed | — |
| Matching window | Culverts ±60 m; underpasses, FOB, minor bridges ±102 m; major bridges, flyovers, ROB ±150 m | — |
| Project extent | Records outside the TCS schedule extent (±1 km) are ignored, e.g. superseded sheets in another chainage system | — |

Severity follows the brief: **Critical** (affecting approval), **Major**, **Minor**, **Advisory**.

## Mathematical layer (beyond fixed rules)

Code: `backend/app/engine/inference/` (truth, alignment, risk) and `backend/app/engine/checks/geometry_math.py`. Tests: `tests/engine/test_inference.py`. Benchmarks: `evaluation/RESULTS.md` (ablation, attribution accuracy, bounds) and `evaluation/truth_sim.py` (simulation study).

| Question a reviewer asks | Method | Output |
|---|---|---|
| Which document is wrong? | **Truth discovery** (Dawid & Skene 1979, one-coin model). Each document, or workbook sheet, is a source with unknown reliability π_d ~ Beta(8, 2). EM: P(z_i = v) ∝ Π_d [π_d if x_di = v, else (1 − π_d)/(K_i − 1)]; π_d = (a − 1 + Σ_i P(z_i = x_di)) / (a + b − 2 + n_d). Items where all documents agree count too, so reliability is learnt from every structure. Chainage values are grouped at the 5 m tolerance; a partial span label supports the full arrangement it belongs to. | Posterior of each candidate value on every chainage, span or clearance observation. The document most likely in error, added to the suggested action. A reliability table with a 90 % credible interval for each document. Advisory only. |
| Is this one error or a whole stretch on another chainage system? | **Sequence alignment** (Needleman–Wunsch, order-preserving). Each document's structures are aligned to Schedule B along the road. Match score: s_type + log[p_same(Δ − o_j)/p_null], where p_same is a mixture of Laplace(0, 10 m) (weight 0.7) and uniform ±1 km. Gap −1. The local offset o_j is re-estimated as a running median over three passes. Matched offsets are segmented by **optimal partitioning**: capped-L1 cost (cap 30 m), penalty β = 40. A segment of ≥ 3 structures with \|median\| > 10 m and MAD ≤ 5 m is a shift. | One TS-CHAINAGE-SHIFT observation (Major) per shifted stretch. Its structures are compared at the corrected chainage, so the duplicate omissions disappear. An alignment strip for every document. |
| Could structures have been missed by the reader altogether? | **Capture–recapture.** Schedule B lists and plan & profile labels are two captures. The point estimate is Chapman's, per type: N̂ = (n_A+1)(n_B+1)/(m+1) − 1. The upper bound uses Clopper–Pearson lower bounds on each capture rate (97.5 % each), so the share missed by both is at most q = (1 − p_A)(1 − p_B). | Estimated structures in the project and a 95 % upper bound on unread structures. The independence assumption is stated. |
| How sure can we be about what the tool calls consistent, and about each rule? | **Wald SPRT**: H0 miss rate ≤ 2 %, H1 ≥ 10 %, α = β = 0.05. The officer checks a seeded random sample; the test stops at Λ ≤ ln(β/(1−α)) or Λ ≥ ln((1−β)/α). The fixed alternative is a hypergeometric zero-failure sample. Per-rule precision uses a Clopper–Pearson one-sided bound from the officer's decisions (n of n gives 0.05^(1/n)). | An interactive spot-check panel (Assurance tab) and a precision bound for each rule. |
| Do the curves meet the code, recomputed from first principles? | **Transition length** (TS-TRANSITION): Ls ≥ max(0.0215V³/(C·R), 2.7V²/R), with C = 80/(75+V) bounded to [0.5, 0.8]; a shortfall below 5 % is not reported. **Superelevation** (TS-SUPERELEV-REQ): e ≥ min(V²/(225R), cap), cap 7 % below the 400 m desirable minimum radius and 5 % at or above it (IRC:SP:84 cl. 2.9.3). **Vertical curves**: K ≥ K_min for the curve type and the sight distance claimed (TS-VCURVE-K; Minor when SSD is met but the claimed ISD is not); L = K·A (TS-VCURVE-LEN); L ≥ L_min(V) (TS-VCURVE-MINLEN). **The project's K table** must not be below IRC:SP:23 (TS-KTABLE); the requirement used is the larger of the two. | Formulas and values are shown in each observation. All code values are flagged VERIFY in `geometric_rules.json`. |

## Core and optional checks (formulas)

| § | Check | Formula (as implemented) | Edge cases | Tests |
|---|---|---|---|---|
| 5.1 | Grounding gate | accept iff `fold(quote) ⊂ fold(page_text)` and `value ∈ numbers(quote)`; fold = lower-case, whitespace, ₹/Rs, Indian/western digit grouping | missing page, empty quote, non-numeric value → quarantined with a reason | `test_robustness.py::test_grounding_*`, `test_hallucinating_llm_fully_quarantined` |
| 5.2 | BOQ arithmetic | `residual = |q·r − a|`, flagged if `> max(₹0.5, 0.005·|a|)`; totals `|stated − Σ lines|`; percentages `|stated − p·base|`; formula-error cells (#REF!, #N/A) aggregated per sheet; `q > 0 ∧ r = 0` flagged | tolerance relative to the *stated* amount; a bare "Total" closes a block | `test_line_residual_examples`, `test_tolerance_and_boundary`, `test_csv_indian_numbers…` |
| 5.3 | Rate benchmarking | `r_b' = r_b·CPI_t/CPI_base`; `d = (r − r_b')/r_b'`; robust `z = 0.6745(r − median)/MAD` when ≥ 5 comparables; flag `|d| > 0.20` **and** (`|z| > 3.5` when z exists); exposure `max(0, r − r_b')·q` | MAD = 0 → z undefined; items without a benchmark are never flagged; combination rule chosen by the held-out ablation (OR: precision 0.932 and 3 FPs on a clean pack) | `test_rate_deviation_and_index`, `test_robust_z_known_values` |
| 5.4 | Contradictions | `(max v − min v)/max(max|v|, ε₀) > ε_a` per (entity, attribute); ε: length 0.5 %, cost 1 %, width 1 %; entity resolution: normalised key + rapidfuzz ≥ 90 | single source or mixed units → skipped; procurement modes (HAM/EPC) are separate entities | `test_relative_spread`, `test_entity_resolution_fuzzy`, property `test_contradiction_symmetric_in_source_order` |
| 5.5 | Duplicates / overlaps | TF-IDF char 3–5-gram cosine > 0.85 ∧ same unit ∧ `|Δq|/max q < 0.05`; overlaps: sorted sweep over intervals of the same item, `overlap = min(e) − max(s) > 0`, exposure `overlap/span·q·r` | context filter (lift/layer/side/location words), differing numeric specs, zero quantities, disjoint chainages → not duplicates | `test_overlap_pairs_known`, property `test_sweep_line_equals_brute_force` |
| 5.6 | Scope | `R = Q_rep − (Q_orig + ΣΔQ_approved)`, flagged if `|R| > 0.01·max(1, |Q_final|)`; no origin → unauthorised; nature × ineligible head (config) → funding | pending or rejected change orders are ignored | `test_scope_residual`, API flow |
| 5.7 | Escalation | `(C_cur/L − C_sanc/L_sanc)/(C_sanc/L_sanc)`; ladder > 25 % MEDIUM, > 50 % HIGH | needs sanctioned cost, current cost and length, otherwise "not enough data" | `test_escalation_report_case` (+70.9 %) |
| 5.8 | Completeness | 7 required sections by heading (strong) or keyword (weak); score = found/7; missing BCR → HIGH | absence in the text ≠ the study was never done | pipeline tests (missing-BCR labels) |
| 5.9 | Standards | applicable edition `argmax_k {t_k ≤ T}`; cited ≠ applicable → superseded / not yet effective | no milestone date → not evaluated | `test_applicable_edition` |
| 5.10 | Benford | `P(d) = log10(1 + 1/d)`; `χ² = Σ(O−E)²/E` (df 8, crit 15.507); Nigrini `MAD = (1/9)Σ|p_d − P(d)|`; finding only if n ≥ 100 ∧ χ² > crit ∧ MAD > 0.015; first-two-digit MAD and a round-number spike (`hits/(n/1000) > 3`, ≥ 5 hits) reported | MAD bands are calibrated for large n, so the band is never used alone | `test_benford_exact_probabilities`, `…_conforming_sample_passes`, `…_manipulated_sample_fails`, `test_mad_bands_and_round_spike` |
| 5.13 | Spec limits | rule `{attribute, operator, threshold[, high], unit, effective_from}`; applies when `effective_from ≤ T` | unit mismatch → not evaluated; all shipped rules are UNVERIFIED | `test_custom_rule_parsing`, API custom-rule test |
| 5.14 | Plain-English rules | restricted grammar → `SpecRule` (Pydantic); blocklist for code-like input; never `eval` | malformed / malicious / over-long input → `RuleParseError` | `test_custom_rule_rejects_malformed_and_malicious` |
| 5.15 | Tender | order `dpr_approval ≤ sanction ≤ tender_issue ≤ award`; `(award − estimate)/estimate` beyond ±15 %; `turnover < k·estimate` with k read from the document; single bid; window < 21 days; DPR-ID link | k never assumed; the 15 % band and 21 days are illustrative screening values | `test_tender_order_and_deviation` |
| 5.16 | Quantities | `x̂_j = Σ_k a_jk·L_k` from the TCS schedule (volume = 1000·W·t, area = 1000·W, edge lines 4000 per km); flag `|q − x̂|/x̂ > 10 %`; NNLS `min ‖D(Ax − b)‖², x ≥ 0` (scipy), `D = 1/b` | an edge-line row makes the per-type lengths identifiable; missing items are reconstructed from `A·L` | `test_nnls_recovers_exact_solution`, `test_nnls_respects_nonnegativity`, `test_geometry_coefficients` |
| 5.17 | Learning | `c_rule = (2 + confirmed)/(4 + reviewed)`; `c_i = base·c_rule/0.5`, clipped to [0.01, 0.99] | escalations count as neither confirmed nor dismissed | `test_beta_bernoulli`, API flow (confidence rises after a confirmation) |
| 5.11 | Provenance | leaf `H(0x00‖data)`, node `H(0x01‖l‖r)`; ledger `entry = H(prev‖root‖ts‖actor)`; localise by descending only into differing subtrees | tamper-evident only | property `test_merkle_root_changes_iff_leaf_changes`, `test_ledger_chain_detects_tampering`, `test_tamper_localises_edited_row` |
| 6 | ARI | collapse findings by line item (keep max s·c); `ARI = 100(1 − Π(1 − s_i c_i))`; exposure = Σ over lines of the max exposure across rules; `priority = c·s·log10(1 + ₹)` | relative triage score, not a probability | property `test_ari_bounded`, `…_monotone`, `…_order_independent`, `test_ari_edges`, `test_ari_dedupes_same_line_item`, ordering test |

5.12 (portfolio Monte Carlo) is deferred; see LIMITATIONS.md.

## Traceability to the build brief

The research report itself (`deep-research-report.md`) was not in the workspace. Traceability is therefore against the brief's summary of it (Section 1) and the brief's requirements.

| Brief item | Module | Test / evidence |
|---|---|---|
| CAG: no credible DPR / CBA | `checks/completeness.py` | missing-BCR labels in the benchmark |
| CAG: DPR not appraised; spec drift | `checks/contradictions.py`, `checks/spec.py`, `checks/standards.py`, `checks/quantity.py` | benchmark rows XDOC, SPEC, STD, QTY |
| CAG: missing BCR | `COMPLETE-BCR` (HIGH) | benchmark |
| CAG: ineligible charges | `checks/scope.py` (`SCOPE-FUNDING`) | benchmark |
| CAG: cost escalation | `checks/escalation.py` + `/api/engine/escalation-case` | `test_escalation_report_case`, `test_escalation_case` |
| CAG: award without approved DPR / ineligible bidder | `checks/tender.py` | benchmark rows TENDER-* |
| MVP: DPR values vs code limits | `checks/spec.py` + `data/spec_rules.json` | API custom-rule test |
| Report 4.3 quantity reconstruction | `checks/quantity.py` | NNLS tests |
| Report 4.9 learning from reviewers | `scoring/learning.py`, `engine/store.py` | `test_beta_bernoulli`, API flow |
| Differentiator: evidence-first findings | `models.Finding`, UI evidence viewer | `test_every_finding_is_evidenced`, e2e |
| Differentiator: tamper evidence | `provenance/`, `tamper.py` | property and e2e tamper tests |
| Differentiator: ARI | `scoring/ari.py` | property tests |
| Honest evaluation | `synth/generate.py`, `evaluation/run_eval.py` | `RESULTS.md` |
| Human-in-the-loop | decisions API + UI | `test_full_review_flow`, e2e |
