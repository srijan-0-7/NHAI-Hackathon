# 3-minute demo script

Setup: run `python tasks.py demo` and open http://127.0.0.1:8000 in a browser at 1440×900. Do one dry run first. Reviewer decisions persist in `var/engine.sqlite`; delete that file to reset them.

| Time | Screen | Say |
|---|---|---|
| 0:00 | Landing | "A highway DPR runs to thousands of pages: Schedule B, design reports, plan and profile, GADs, estimates. The same bridge or underpass appears in five places. Today a reviewer checks a sample of them by hand. RAKSHAK checks all of them and writes the observation sheet, with evidence for every line." |
| 0:20 | Click **Load sample DPR** | "This is a synthetic 52 km four-laning pack with eight documents: Schedule B, two DPR volumes, eleven plan-and-profile sheets, seventeen GADs and the structure estimate. It is fully offline and takes about a third of a second." |
| 0:35 | **Overview** | "Nineteen observations. Two are Critical, meaning they affect approval. Forty structures were matched across five document types, and thirty-three agree everywhere." |
| 0:50 | **Structure register** | "One row per structure, one column per document. Green agrees, orange differs, red means missing. This box culvert is in the DPR, the drawings and the estimate, but not in Schedule B, so it is outside the contract scope. That is Critical. This LVUP is 30 m away in the DPR. This PUP has no GAD." Click a cell: "Every cell opens the source page with the row outlined." |
| 1:30 | Open the Critical clearance observation | "The VUP at 2+115 has 5.00 m vertical clearance. Schedule B requires 5.50 m, and that requirement is read from the project's own Schedule B, page 1. Here is the value found, the requirement, the clause relied on and the suggested action. Both pages are shown with the row outlined." |
| 1:55 | **Geometry & TCS** | "Curve HIP-1 has a 280 m radius at 100 km/h. The minimum is V² / 127(e + f) = 360 m, and the formula is shown. There is a gradient of 4.03 % against a 3.3 % limit, and a 300 m stretch with no typical cross-section in Schedule B." |
| 2:15 | Back to the observation, type a reason, **Confirm** | "The officer decides. A reason is mandatory for every decision, and it goes into the record." |
| 2:30 | **Observation sheet (Excel)** | "This goes to the consultant: severity, location, value found, requirement, clause, action, reviewer decision, and empty columns for the consultant's reply and compliance status. A second sheet holds the structure register." |
| 2:45 | **Accuracy** tab | "On thirty held-out synthetic packs every injected discrepancy is found, with zero false alarms on clean packs. Because we built the generator, we also test formats it does not produce, and we hand-verify every observation on the supplied pack. Thank you." |

## 90-second version

Load sample (0:00) → Structure register, click the red Schedule B cell (0:15) → open the Critical clearance observation (0:40) → Excel observation sheet (1:05) → accuracy and close (1:20).

## If the live demo fails

Use the screenshots in `documentation/screenshots/` (overview, register, geometry, observation) and the sample observation sheet in `submissions/`. The API works without the UI: `curl -X POST localhost:8000/api/engine/runs -H 'Content-Type: application/json' -d '{"pack":"moderate"}'`.
