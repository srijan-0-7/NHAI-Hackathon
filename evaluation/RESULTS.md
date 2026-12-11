# Synthetic benchmark results

> **SYNTHETIC DATA ONLY.** These numbers measure detection of anomalies injected by `synth/generate.py` into generated DPR packs. They are **not** real-world performance. Regenerate with `make eval` (or `python tasks.py eval`).

> **Read with care:** the generator and the checks were written by the same team, so high scores mainly show that each check finds the pattern it was designed for, at the stated thresholds, without firing on clean packs. Real DPRs are messier; see LIMITATIONS.md and the hand-verified real-data log.

* Train seed (threshold tuning only): [1] — overall P 0.990 / R 0.980 / F1 0.985
* Held-out seeds (reported): 101–110 × profiles ['clean', 'moderate', 'heavy'] = 30 packs

## Held-out results per rule

| Rule | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| ARITH-LINE | 50 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| ARITH-PCT | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| ARITH-TOTAL | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| BENFORD | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| COMPLETE-BCR | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| COST-ESC | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| DUP-NEAR | 29 | 0 | 1 | 1.000 | 0.967 | 0.983 |
| DUP-OVERLAP | 30 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| QTY-PLAUS | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| RATE-DEV | 71 | 0 | 9 | 1.000 | 0.887 | 0.940 |
| ROUND-SPIKE | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| SCOPE-FUNDING | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| SCOPE-RESIDUAL | 30 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| SCOPE-UNAUTH | 30 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| SPEC-LIMIT | 30 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| STD-VERSION | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TENDER-DEVIATION | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TENDER-ELIGIBILITY | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TENDER-ORDER | 11 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TENDER-SHORT-WINDOW | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TENDER-SINGLE-BID | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TENDER-UNLINKED | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-CHAINAGE-SHIFT | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-CLEARANCE-MIN | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-CURVE-MISMATCH | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-CURVE-RADIUS | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-CURVE-SPEED | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-GRADIENT | 30 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-KTABLE | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-SPEED-STRETCH | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-STRUCT-CHAINAGE | 40 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-STRUCT-CLEARANCE | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-STRUCT-COUNT | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-STRUCT-MISSING | 100 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-STRUCT-SPAN | 50 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-STRUCT-TYPE | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-SUPERELEV-REQ | 9 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-TABLE-ARITH | 30 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-TCS-COVERAGE | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-TCS-REF | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-TRANSITION | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-VCURVE-K | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| TS-VCURVE-LEN | 10 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| XDOC-CONFLICT | 30 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| **Overall** | **990** | **0** | **10** | **1.000** | **0.990** | **0.995** |

**Targets:** recall ≥ 0.90 → MET (0.990); precision ≥ 0.80 → MET (1.000); ≤ 2 false positives on each clean pack → MET (max 0).

## Audit Risk Index by profile (held-out)

| Profile | mean | min | max |
|---|---:|---:|---:|
| clean | 0.0 | 0.0 | 0.0 |
| moderate | 99.59 | 99.56 | 99.61 |
| heavy | 100.0 | 100.0 | 100.0 |

Ordering clean < moderate < heavy holds on every seed: **True**

## Runtime and grounding

* Mean audit runtime per pack: 0.332 s (max 0.487 s)
* Grounding acceptance rate (rule extraction): 1.0
* Hallucinating mock LLM: 0 invented facts accepted, 864 candidates quarantined

## Ablations (held-out)

| Variant | Precision | Recall | F1 | Max FP on clean |
|---|---:|---:|---:|---:|
| Default (rate tests combined with AND, rule extraction) | 1.000 | 0.990 | 0.995 | 0 |
| Rate tests combined with OR | 0.965 | 0.999 | 0.982 | 3 |
| + LLM extraction (offline faithful mock) | 1.000 | 0.990 | 0.995 | 0 |

The LLM ablation uses an offline mock that quotes the page faithfully, so it shows the pipeline is stable when LLM facts are added (grounded duplicates are merged); it does not measure a real model's extraction quality.

## Technical rules: confidence bounds

Technical (TS-*) rules on held-out packs: TP 509, FP 0, FN 0. One-sided 95 % Clopper–Pearson bounds: recall ≥ 0.994, precision ≥ 0.994 (with no errors in n, the bound is 0.05^(1/n)).

## Sequence alignment (chainage shifts) – ablation

| Variant | TS TP | TS FP | TS FN | Technical observations shown |
|---|---:|---:|---:|---:|
| With alignment (default) | 509 | 0 | 0 | 509 |
| Alignment off | 488 | 383 | 21 | 871 |

Moderate and heavy packs carry a 10 km stretch of plan & profile labels on a shifted chainage (+150 to +240 m). Without alignment every structure on it appears twice ("not in the drawings" and "only in the drawings"); with alignment it is one TS-CHAINAGE-SHIFT observation and the structures are compared at their corrected chainage.

## Truth discovery – which document is wrong

Held-out anomalies whose label names the wrong document: 100 (30 where Schedule B itself is wrong).

| Rule | Correct attribution |
|---|---:|
| Schedule B is always right | 0.700 |
| Majority vote (decisive only) | 1.000 |
| Dawid–Skene EM (RAKSHAK) | 1.000 |

Mean posterior of the chosen value: 1.000. In the generated packs every other document agrees, so majority vote is decisive; the simulation below adds unreliable documents and two-document disputes.

### Simulation study (`evaluation/truth_sim.py`, 200 runs × 200 structures, seed 7)

| Scenario | Disputed | Schedule B always right | Majority | Dawid–Skene | Ties | Majority on ties | D–S on ties | Calibration error |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| one sloppy document | 11970 | 0.904 | 0.974 | 0.985 | 504 | 0.508 | 0.796 | 0.006 |
| schedule carries typos | 12486 | 0.521 | 0.960 | 0.972 | 794 | 0.475 | 0.700 | 0.008 |
| uniformly good | 4603 | 0.740 | 0.977 | 0.980 | 176 | 0.420 | 0.506 | 0.010 |

## Remaining errors (held-out)

* seed 103 moderate: MISS rate_padding@6.05: rate padded by 48%
* seed 104 moderate: MISS rate_padding@1.07: rate padded by 37%
* seed 104 heavy: MISS near_duplicate@1.14: 1.14 duplicates 1.08
* seed 107 moderate: MISS rate_padding@9.19: rate padded by 37%
* seed 107 heavy: MISS rate_padding@6.01: rate padded by 43%
* seed 108 heavy: MISS rate_padding@6.20: rate padded by 41%
* seed 109 heavy: MISS rate_padding@6.27: rate padded by 40%
* seed 110 moderate: MISS rate_padding@9.09: rate padded by 42%
* seed 110 heavy: MISS rate_padding@6.06: rate padded by 48%
* seed 110 heavy: MISS rate_padding@9.20: rate padded by 37%

_Generated in 48.4 s._
