"""Audit report export: JSON, CSV and PDF (findings, evidence, formulas, reviewer decisions, methodology, limitations)."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

METHODOLOGY = [
    "Every document is classified by role (Schedule B, DPR report, plan & profile, GAD, estimate, TCS schedule) and read page by "
    "page; table rows are rebuilt from word positions, drawings from their text labels and title blocks.",
    "Structures are matched across documents by type and chainage (±60 m; Schedule B rows are anchors). Omissions and differences in "
    "chainage, span arrangement and vertical clearance are reported; a document from which fewer than three structures were read is "
    "not checked for omissions.",
    "Requirements are taken from the project's Schedule B where stated, otherwise from the cited IRC / MoRTH clause in the rule pack "
    "(values marked VERIFY until confirmed against the current edition). Curve radius: R = V²/127(e + f), e = 7 %, f = 0.15.",
    "Core checks: estimate arithmetic, cross-document facts, duplicates and overlaps, required DPR chapters, cited code editions.",
    "Optional LLM extraction is accepted only if its quote is found on the cited page; real and uploaded data are never sent out.",
]
LIMITATIONS = [
    "Observations are machine-generated and assist – they do not replace – the reviewing officer, the Domain Experts and the "
    "Appraisal Committee. None is final until the officer records a decision.",
    "Drawings are read from their text layer; geometry not printed as text is not assessed. Scanned pages require OCR.",
    "Rule-pack values marked VERIFY must be confirmed against the current edition of the cited code before reliance.",
    "Same-type structures closer than the matching window, or named differently across documents, can be mis-matched; such cases "
    "appear as observations for checking, never as silent merges.",
    "Synthetic benchmark results are a consistency check, not field accuracy.",
]


def to_json(res: dict, decisions: list[dict]) -> bytes:
    body = {k: v for k, v in res.items() if not k.startswith("_") and k != "graph"}
    body["decisions"] = decisions
    body["methodology"] = METHODOLOGY
    body["limitations"] = LIMITATIONS
    body["exported_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return json.dumps(body, indent=1, default=str).encode("utf-8")


def _latest(decisions: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for d in decisions:
        out[d["finding_id"]] = d
    return out


def to_csv(res: dict, decisions: list[dict]) -> bytes:
    latest = _latest(decisions)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["finding_id", "rule_id", "severity", "title", "formula", "exposure_inr", "confidence", "priority",
                "evidence", "provenance", "cag_failure_mode", "decision", "reason", "reviewer"])
    for f in res["findings"]:
        d = latest.get(f["finding_id"], {})
        ev = " | ".join(_ev(e) for e in f["evidence"])
        w.writerow([f["finding_id"], f["rule_id"], f["severity"], f["title"], f["formula"], f["exposure_inr"],
                    round(f["confidence"], 3), round(f["priority"], 3), ev, "/".join(f["provenance"]), f["cag_failure_mode"],
                    d.get("decision", "pending"), d.get("reason", ""), d.get("reviewer", "")])
    return buf.getvalue().encode("utf-8-sig")


def _ev(e: dict) -> str:
    parts = [e["document"]]
    for k, fmt in (("page", "p.{}"), ("sheet", "sheet {}"), ("row", "row {}"), ("cell", "{}")):
        if e.get(k) is not None:
            parts.append(fmt.format(e[k]))
    return ", ".join(parts) + (f" — “{e['quote'][:90]}”" if e.get("quote") else "") + f" [{e.get('provenance', '')}]"


def to_pdf(res: dict, decisions: list[dict]) -> bytes:
    latest = _latest(decisions)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title="RAKSHAK DPR review observations", author="RAKSHAK", invariant=1)
    ss = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=ss["BodyText"], fontSize=8, leading=10)
    p = lambda t, st=small: Paragraph(escape(str(t)).replace("₹", "Rs ").replace("≤", "<=").replace("≥", ">="), st)  # noqa: E731
    proj = res["project"]
    story = [Paragraph("RAKSHAK – DPR review: machine-generated observations", ss["Title"]), p(proj["name"], ss["Heading3"])]
    if res.get("synthetic_notice"):
        story.append(p("NOTICE: " + res["synthetic_notice"], ParagraphStyle("warn", parent=small, textColor=colors.HexColor("#9a3412"), fontSize=10)))
    else:
        story.append(p("Restricted project data, processed locally. Every observation is machine-generated and marked for the officer's review."))
    story += [Spacer(1, 4 * mm), Table([
        ["Observations", ", ".join(f"{k.title()}: {res['by_severity'][k]}" for k in ("CRITICAL", "MAJOR", "MINOR", "ADVISORY") if res["by_severity"].get(k)) or "none"],
        ["Structure register", (lambda s: f"{s['structures']} structures matched; {s['consistent']} consistent, {s['with_observations']} with observations")(
            ((res.get("technical") or {}).get("register") or {}).get("summary") or {"structures": 0, "consistent": 0, "with_observations": 0})],
        ["Extraction mode", f"{res['mode']}; grounding acceptance {res['grounding']['acceptance_rate']}"],
        ["Documents", "; ".join(f"{d['name']} ({d['pages']} p.)" for d in res["documents"])],
    ], colWidths=[40 * mm, 140 * mm], style=TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                                                       ("VALIGN", (0, 0), (-1, -1), "TOP")]))]
    story += [Spacer(1, 5 * mm), p("Observations (by severity)", ss["Heading2"])]
    rows = [[p("Severity / rule"), p("Observation, value found, requirement, action and evidence"), p("Exposure (Rs)"), p("Officer decision")]]
    for f in res["findings"]:
        d = latest.get(f["finding_id"], {})
        o = f.get("data") or {}
        extra = "".join(f"<br/><i>{lab}:</i> {escape(str(o[k]))}" for lab, k in (("Requirement", "requirement"), ("Relied on", "code_ref"),
                                                                                  ("Suggested action", "action")) if o.get(k))
        text = (f"<b>{escape(f['title'])}</b><br/>{escape(f['explanation'])}<br/><font face='Courier'>{escape(f['formula'])}</font>{extra}<br/>"
                + "<br/>".join("Evidence: " + escape(_ev(e)) for e in f["evidence"]))
        rows.append([p(f"{f['severity'].title()}\n{f['rule_id']}"),
                     Paragraph(text.replace("₹", "Rs ").replace("≤", "<=").replace("≥", ">="), small),
                     p(f"{f['exposure_inr']:,.0f}" if f["exposure_inr"] else "—"),
                     p(f"{d.get('decision', 'pending review')}\n{d.get('reason', '')}")])
    story.append(Table(rows, colWidths=[28 * mm, 112 * mm, 20 * mm, 22 * mm], repeatRows=1,
                       style=TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                         ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0"))])))
    story += [Spacer(1, 5 * mm), p("Methodology", ss["Heading2"])] + [p("• " + m) for m in METHODOLOGY]
    story += [Spacer(1, 3 * mm), p("Limitations", ss["Heading2"])] + [p("• " + m) for m in LIMITATIONS]
    doc.build(story)
    return buf.getvalue()
