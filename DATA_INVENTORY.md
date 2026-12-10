# Data inventory – supplied hackathon pack (restricted)

The sample DPR material supplied for NHAI Hackathon 8.0 may be used **only** for the hackathon and must not be shared or published. It is therefore **not** in this repository, and this file records no project names, values or excerpts from it. The pack is read in place via `RAKSHAK_REAL_PACK_DIR`. Any verification notes, screenshots and outputs that contain source content are written to `submissions/restricted/`, which is git-ignored, and are shared only through the official submission channel.

## What the engine reads from a pack like the supplied one

| Document type | Role | Used for |
|---|---|---|
| DPR main report / design reports | report | structure lists and summary counts, curve and gradient tables, facts (length, design speed, costs), completeness, code citations |
| Schedule B | schedule | structure lists (anchors of the register), design speed, minimum clearances, TCS schedule |
| Schedules A, C, D | other | read, but not compared (site inventory / facilities / specifications) |
| TCS schedule | tcs | TCS stretches (coverage) |
| Plan & profile drawings | plan_profile | structure labels with chainage, curve labels |
| GADs | gad | one structure per sheet: type, chainage, span arrangement, clearance, length |
| Cost estimate workbook | estimate | abstract sheets (BOQ arithmetic), structure-wise rows, summary/recap facts |
| Curve (alignment) report workbook | alignment | horizontal curves (radius, start/end, design speed, superelevation) and PVI grades |
| Schedule D | schedule_d | sections with restricted design speed (authoritative list) |
| Presentation deck | other | facts for cross-document comparison |
| Traffic, pavement, road-furniture reports; TCS drawings | other | read; not structure lists |

## Gap handling

* A document role from which fewer than three structures could be read is not checked for omissions.
* Requirements are taken from the project's own Schedule B where stated; otherwise the code value from `geometric_rules.json` is used and labelled VERIFY.
* Post-sanction records (sanction order, change orders, tender and award records) do not exist at DPR stage. The optional financial module reports "not enough data" for them instead of a manufactured result.
* Synthetic data is used only in the labelled sample packs and is never mixed into a review of supplied data.
