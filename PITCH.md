# Pitch (6 slides) and answers to likely judge questions

## 1. Problem
A National Highway DPR runs to thousands of pages: reports, Schedule B, plan & profile, GADs, TCS, BOQ and estimates. The same structure appears in five or more of them. Review today is largely manual and sample-based. Errors such as a culvert missing from Schedule B, a GAD with a different span, or an underpass below the clearance requirement often surface only at execution, as change of scope.

## 2. Insight
NHAI already checks schedules against codes. What nobody checks exhaustively is **the DPR against itself**: whether every structure, chainage, span, clearance, curve and cross-section agrees across every document. That job is deterministic and exhaustive, so a machine can do it completely.

## 3. Solution: RAKSHAK
* Reads every document by role (Schedule B, reports, plan & profile, GADs, estimate, TCS). It rebuilds tables from word positions and reads drawings from their labels and title blocks.
* Builds a **structure register** with every structure × every document, then flags omissions and chainage, span and clearance differences.
* Checks geometry against the project's own Schedule B, else the cited IRC clause: clearance, curve radius for the design speed, superelevation, gradients and TCS coverage.
* Writes the **observation sheet**: severity (Critical/Major/Minor/Advisory), document and page/row, value found, requirement, clause relied on, suggested action, reviewer decision, and columns for the consultant's reply.
* Every value comes from a quoted row, shown outlined on the source page. The officer decides.

## 4. Why it is credible
* Deterministic and offline: the same pack gives the same observations, project data never leaves the machine, and no API key is needed.
* No unsupported assertions: every observation quotes its source. Optional LLM extraction is accepted only when its quote is found on the cited page.
* Fail-safe: a document that cannot be parsed never produces "missing" observations, and existing-structure inventories are ignored.
* Builds on NHAI's own process: it complements schedule-vs-code checking and exports the observation format appraisal teams already circulate.

## 5. Evidence
* Synthetic held-out benchmark (30 packs, 8 documents each): all injected technical discrepancies found, 0 false alarms on clean packs. Because we wrote the generator, we report this as a consistency check.
* Format-variant tests the generator never produces: different column orders, `Ch.` prefixes, and existing-structure tables that must be ignored.
* Supplied pack: every observation hand-verified against the source page (restricted log submitted separately, not published).
* 0.3 s per sample pack. 109 automated tests.

## 6. Roadmap / ask
Load verified IRC:SP:84 / SP:87 / IRC:73 / MoRTH tables into the rule pack, add NHAI circulars and Schedule C/D checks, and add OCR for scanned drawings. Then pilot on live DPRs with a DPR cell, using officers' accept/reject decisions to calibrate rules. **Ask:** 3 pilot DPRs and access to the current code editions.

---

## Answers to likely judge questions

1. **How is this different from a document chatbot?** It answers no questions. It checks every structure and parameter deterministically and produces a reproducible observation sheet. Every line is traceable to a page or row.
2. **Hallucination?** Checks are code, not generation. Values are read from quoted rows. The optional LLM path is grounded (the quote must be on the page) and is refused for real or uploaded data.
3. **False alarms?** 0 on clean synthetic packs. Roles that could not be parsed are never checked for omissions. Officers' rejections lower a rule's weight.
4. **Drawings?** CAD-exported PDFs carry text: plan & profile labels and GAD title blocks and notes are read. Geometry drawn only as lines is not assessed yet, and we say so.
5. **Where do the requirements come from?** First from the project's own Schedule B, cited by page. Otherwise from a rule pack naming the IRC clause, marked VERIFY until confirmed against the current edition.
6. **Severity?** Critical affects approval (outside Schedule B scope, clearance below the requirement). Major must be corrected before acceptance. Minor is an inconsistency. Advisory needs justification.
7. **Scale?** Stateless checks taking about 0.3 s per pack; the supplied pack is reviewed in seconds on a laptop.
8. **Privacy?** Fully offline. Supplied data is read in place, never committed and never sent out.
9. **Can it be wrong?** Yes. Two same-type structures closer than 60 m, or a type named differently in two documents, can be mis-matched. That surfaces as an observation for the officer to check, never as a silent merge.
10. **What's next?** Verified code tables, Schedule C/D and circular checks, OCR for scanned drawings, and a pilot with a DPR cell.
