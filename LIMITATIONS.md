# Limitations

* **Synthetic evaluation only.** No labelled real DPRs exist, so precision and recall are measured on generated packs with injected discrepancies; real-data precision is measured by hand-verifying every observation on the supplied pack (recorded locally, not published). The same team wrote the generator and the checks, so the scores mostly show that each check finds the pattern it targets without firing on clean packs. They are not field accuracy.
* **Illustrative reference data.** `illustrative_sor.json` (61 items, CPI series), `standards_versions.json` and `spec_rules.json` are placeholders marked ILLUSTRATIVE / UNVERIFIED. Replace them with official SOR, IRC and MoRTH sources before any real use. On the real pack, 203 BOQ lines are "unbenchmarked" and never flagged.
* **Thresholds are configurable heuristics** (20 % rate band, 0.85 cosine, 10 % quantity tolerance, 25 % escalation, …), not legal or contractual limits.
* **Benford and round-number tests are screening signals** that prioritise review, not evidence of wrongdoing.
* **Tamper-evident, not tamper-proof, and not a blockchain.** Hashes detect changes. They cannot stop someone with write access from rebuilding the ledger; anchoring roots externally would be needed for that.
* **The officer decides.** Every observation is machine-generated and marked for review. The review priority index only orders the queue.
* **Drawings are read from their text layer.** Plan & profile labels and GAD title blocks/notes are read; geometry drawn but not written as text (e.g. a span measured only graphically) is not assessed. Scanned drawings need OCR and are lower-confidence.
* **Layouts still read only partly:** a span written in words ("single span of 20 m") or a span cell wrapped onto two lines loses the span value; plan & profile labels truncated in the PDF text layer (e.g. "121+") are skipped; a structure listed only by its existing chainage is not checked against the drawings.
* **Matching is by type and chainage (±60 m for culverts, wider for large structures).** Two structures of the same type closer than the window, or a structure whose type is named differently in two documents (e.g. "VUP" vs "LVUP"), can be mis-matched; such cases surface as observations for the officer, never as silent merges.
* **Rule pack values are marked VERIFY.** Minimum radius (R = V²/127(e+f)), ruling/limiting gradient, maximum superelevation and default clearances are as commonly applied and must be confirmed against the current IRC/MoRTH edition; Schedule B values take precedence when stated.
* **Post-sanction checks are optional.** Rate benchmarking, change orders, escalation, Benford and tender checks need records that do not exist at DPR stage; they are off by default.
* **Parsing.** The engine handles the layouts seen in the synthetic and real packs: header detection, merged headers, column-numbering rows, two-row items, priced sub-rows, block totals and formula errors. Other layouts may need adapters. Scanned PDFs require OCR (`pytesseract` hook in the engine; RapidOCR in the document workspace).
* **LLM extraction is optional and only partly evaluated.** The ablation uses an offline faithful mock and a hallucinating mock. A real model's extraction quality is not measured here, and real data is never sent to it.
* **Deferred: 5.12 portfolio Monte Carlo** (milestone DAG, idle-cost exposure). It was left out to protect demo stability; the core phases have priority.
* **Not verified here:** `docker compose up` (Docker was not available on the build workstation; the Dockerfile and compose file are written but unexercised). The non-Docker path (`python tasks.py demo`) was exercised.
* **Single-operator prototype:** the role comes from a client header, runs are held in memory and there is one server worker.

## Mathematical layer

* Truth discovery assumes documents err independently. A value copied from one wrong document into another counts as two votes. Posteriors rank which document to correct first; they are not proof, and observations with posterior < 0.75 say so.
* Capture–recapture assumes the two reads (Schedule B lists, plan & profile labels) miss structures independently, at the same rate within a type. A structure dropped from both documents is invisible to it, so the bound concerns reading, not design omissions.
* Sequence alignment needs at least 4 structures from a document and 3 consecutive structures with a common offset. Shorter shifted stretches appear as individual chainage observations.
* Geometry formulas and code values (IRC:73 / IRC:38 transitions, IRC:SP:84 superelevation caps, IRC:SP:23 K values and minimum lengths) are flagged VERIFY. The checks use the plain / rolling terrain values only.
* The SPRT panel keeps its marks in the browser session; they are not yet saved with the run.
