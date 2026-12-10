# Accuracy on the supplied (restricted) DPR pack

The supplied hackathon pack is restricted. This page reports **only aggregate figures about RAKSHAK**. No project values, names or excerpts appear here. The observation-by-observation verification log, the observation sheet and the screenshots are held locally in `submissions/restricted/` (git-ignored) and are shared only through the official submission channel.

## Method

1. Read the whole pack in place: contract schedules, DPR main report, plan & profile drawing volume, TCS schedule, cost-estimate workbook (every sheet) and the alignment (curve) report.
2. Run the default modules (technical + core). The financial screening module is off.
3. Open every observation's cited page or sheet row and record a verdict: confirmed, wrong, or not verifiable.
4. Check extraction completeness independently. For each structure type, compare the number of structures read from the contract-schedule lists with the schedule's own summary table.

## Results (current reader, 11 Dec 2026)

| Measure | Result |
|---|---|
| Observations produced | 47 (technical 38, core 9). None Critical. |
| Observations confirmed against the cited source | **47 of 47**. 0 wrong. |
| Extraction completeness (Schedule B lists vs Schedule B summary table) | Equal for **every** structure type |
| Structures matched across documents | Schedule B, DPR report, plan & profile and estimate. About 90 % agree everywhere. |
| Run time | About 50 s for the first read of the pack (drawing volume included), then about 4 s per review (parsed pack cached locally) |

The observations found include:

* span arrangements that differ between Schedule B, the drawings and the estimate;
* chainage differences of 10–70 m;
* structures that the estimate costs as a different type from Schedule B and the drawings;
* two estimate sheets that appear superseded;
* a summary count in the DPR report that disagrees with Schedule B;
* a restricted-speed stretch in Schedule B that Schedule D does not list;
* curves designed for a lower speed outside the listed stretches;
* side lengths longer than their stretch, and a row total that is not LHS + RHS, in Schedule B tables;
* a drain table that quotes a different cross-section type from the TCS schedule;
* formula-error cells in abstract sheets.

## How the reader got here

The first run of the technical reader on this pack produced 943 observations, almost all of them false. Each cause was fixed generally, with a regression test that uses invented values (`tests/engine/test_technical.py`, "Layouts observed in real DPR packs"):

| Cause on first run | Fix |
|---|---|
| Traffic, pavement, road-furniture and TCS-drawing volumes treated as DPR structure lists | Role rules for supporting volumes |
| TCS rows that mention "flyover", and from–to stretches, read as structures | Rows with two chainages are stretches unless the header declares existing and design chainage columns |
| A table titled only "Culverts" | Resolved per row by opening (pipe ≤ 1.5 m, else box) |
| Running footer ("Design Ch. … to …") read on every page | Repeated header/footer lines removed (top and bottom of the page, two cells or fewer) |
| Spans split over cells ("1 \| x \| 3.0"), deck widths after spans, multi-part spans | Span normalisation (`prenormalise`, `norm_span`) |
| Drawing labels split into two text pieces or merged with neighbours | Label splitting and re-joining on "TYPE:" / "CHAINAGE:" |
| Estimate sheets with numeric chainages and several chainage columns | Header-mapped workbook reading (design chainage preferred) |
| Earthwork-volume sheets tagging structures at every station | Only structure-list sheets are read from an estimate |
| Superseded estimate sheets producing many "missing" observations | One observation per sheet when ≥ 3 and ≥ 50 % of its structures match nothing |
| The DPR listing only some structure types | Omission checks per (document, structure type) |
| Existing-road counts compared with proposed counts | Counts in "existing" context ignored; "Current / Proposed" tables read from the proposed column |
| Schedule D (authoritative) vs Schedule B restricted-speed lists compared both ways | Schedule D is the authority when present |
| Curves at 80 km/h whose radius already meets 100 km/h | Advisory, not Major |
| Grades of 3.302 % against a 3.3 % limit | Compared at 0.01 %. Grades between the ruling and limiting gradient are grouped into one Advisory. |

## Layout stress test (layouts the generator never produces)

Of 8 hand-made layouts, **6 are read fully** (decimal-km chainage, separate existing and design chainage columns, "1@20" spans, type in its own column, MNB/HPC abbreviations, GAD titles of the form "… @ CH. x+xxx" with "1 NO. x 20.0 M") and **2 partly**. A span written in words ("single span of 20 m") and a span cell wrapped onto two lines lose the span value but keep the structure.
