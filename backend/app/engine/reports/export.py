"""Review report export: JSON, CSV and PDF (observations, evidence, formulas, reviewer decisions, method)."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

METHODOLOGY = [
    "Every document is classified by role (Schedule B, Schedule D, DPR report, plan & profile, GAD, estimate, TCS schedule, "
    "alignment report) and read page by page; table rows are rebuilt from word positions, drawings from their text labels and "
    "title blocks, workbooks row by row.",
    "Structures are matched across documents by type and chainage, with windows sized by structure class, and each document is "
    "aligned to Schedule B in road order so that a stretch on a shifted chainage is recognised as one cause.",
    "Requirements are taken from the project's own Schedule B where stated, otherwise from the cited IRC / MoRTH clause in the rule "
    "pack. Every curve is recomputed: radius, transition length, superelevation, vertical-curve K, L = K·A and minimum length.",
    "Where documents disagree, each document's reliability is estimated from its record across all structures (Dawid-Skene) and "
    "the most probable value and the document most likely in error are stated.",
    "Every observation quotes the text it was read from. Optional AI reading is accepted only when every value it returns is printed "
    "in the cited row; project data is processed on this machine only.",
]
SCOPE = [
    "Observations are recommendations to the reviewing officer, the Domain Experts and the Appraisal Committee; none is final "
    "until the officer records a decision.",
    "Drawings are read from their text layer. Code values in the rule pack carry the clause and edition relied on.",
]

FONT_DIR = Path(__file__).resolve().parents[1] / "data" / "fonts"
NAVY, INK, MUTE, RULE, PANEL = (colors.HexColor(c) for c in ("#0b3d91", "#161616", "#525252", "#d6d6d6", "#f3f3f1"))
SEV = {"CRITICAL": ("Critical", "#a2191f", "#ffd7d9"), "MAJOR": ("Major", "#8a3800", "#ffd9be"),
       "MINOR": ("Minor", "#684e00", "#fcf4d6"), "ADVISORY": ("Advisory", "#393939", "#e0e0e0")}
ROLE = {"schedule": "Schedule B", "report": "DPR report", "plan_profile": "Plan & profile", "gad": "GAD", "estimate": "Estimate"}
_fonts = {"ready": False}


def _register_fonts() -> tuple[str, str, str, str]:
    if not _fonts["ready"]:
        try:
            for name, file in (("Plex", "IBMPlexSans-Regular.ttf"), ("Plex-SemiBold", "IBMPlexSans-SemiBold.ttf"),
                               ("Plex-Bold", "IBMPlexSans-Bold.ttf"), ("Plex-Italic", "IBMPlexSans-Italic.ttf"),
                               ("PlexMono", "IBMPlexMono-Regular.ttf")):
                pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file)))
            pdfmetrics.registerFontFamily("Plex", normal="Plex", bold="Plex-Bold", italic="Plex-Italic", boldItalic="Plex-Bold")
            _fonts["ready"] = "plex"
        except Exception:  # fonts missing: fall back to the built-in faces
            _fonts["ready"] = "base"
    if _fonts["ready"] == "plex":
        return "Plex", "Plex-SemiBold", "PlexMono", "Plex-Italic"
    return "Helvetica", "Helvetica-Bold", "Courier", "Helvetica-Oblique"


def to_json(res: dict, decisions: list[dict]) -> bytes:
    body = {k: v for k, v in res.items() if not k.startswith("_") and k != "graph"}
    body["decisions"] = decisions
    body["methodology"] = METHODOLOGY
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
    w.writerow(["finding_id", "rule_id", "severity", "title", "formula", "value_found", "requirement", "relied_on", "action",
                "likely_wrong_document", "probability", "evidence", "decision", "reason", "reviewer"])
    for f in res["findings"]:
        d = latest.get(f["finding_id"], {})
        o = f.get("data") or {}
        t = o.get("truth") or {}
        lw = (t.get("likely_wrong") or [{}])[0]
        w.writerow([f["finding_id"], f["rule_id"], f["severity"], f["title"], f["formula"], o.get("value_found", ""),
                    o.get("requirement", ""), o.get("code_ref", ""), o.get("action", ""), lw.get("source", ""),
                    t.get("posterior", ""), " | ".join(_ev(e) for e in f["evidence"]),
                    d.get("decision", "pending"), d.get("reason", ""), d.get("reviewer", "")])
    return buf.getvalue().encode("utf-8-sig")


def _ev(e: dict) -> str:
    parts = [e["document"]]
    for k, fmt in (("page", "p.{}"), ("sheet", "sheet {}"), ("row", "row {}"), ("cell", "{}")):
        if e.get(k) is not None:
            parts.append(fmt.format(e[k]))
    return ", ".join(parts) + (f": “{e['quote'][:110]}”" if e.get("quote") else "")


def _decor(canvas, doc, title: str, base: str, semi: str):
    w, h = A4
    canvas.saveState()
    for i, c in enumerate(("#ff9933", "#ffffff", "#138808")):
        canvas.setFillColor(colors.HexColor(c))
        canvas.rect(i * w / 3, h - 2 * mm, w / 3, 2 * mm, stroke=0, fill=1)
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.3)
    canvas.line(15 * mm, 12 * mm, w - 15 * mm, 12 * mm)
    canvas.setFont(semi, 7)
    canvas.setFillColor(NAVY)
    canvas.drawString(15 * mm, 8.5 * mm, "RAKSHAK")
    canvas.setFont(base, 7)
    canvas.setFillColor(MUTE)
    canvas.drawString(31 * mm, 8.5 * mm, f"·  {title[:90]}")
    canvas.drawRightString(w - 15 * mm, 8.5 * mm, f"{doc.page}")
    canvas.restoreState()


def to_pdf(res: dict, decisions: list[dict]) -> bytes:
    base, semi, mono, ital = _register_fonts()
    latest = _latest(decisions)
    buf = io.BytesIO()
    proj = res["project"]
    title = proj["name"]
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=17 * mm,
                          title=f"RAKSHAK review: {title}", author="RAKSHAK", invariant=1)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=lambda c, d: _decor(c, d, title, base, semi))])
    st = {
        "body": ParagraphStyle("body", fontName=base, fontSize=8.4, leading=11.4, textColor=INK),
        "small": ParagraphStyle("small", fontName=base, fontSize=7.4, leading=9.6, textColor=MUTE),
        "kick": ParagraphStyle("kick", fontName=semi, fontSize=7.4, leading=9, textColor=colors.HexColor("#d9730d")),
        "h1": ParagraphStyle("h1", fontName=semi, fontSize=17, leading=21, textColor=INK, spaceAfter=2 * mm),
        "h2": ParagraphStyle("h2", fontName=semi, fontSize=11.5, leading=14, textColor=INK, spaceBefore=5 * mm, spaceAfter=2 * mm),
        "obs": ParagraphStyle("obs", fontName=semi, fontSize=9.2, leading=12, textColor=INK),
        "mono": ParagraphStyle("mono", fontName=mono, fontSize=7.6, leading=10, textColor=NAVY),
        "num": ParagraphStyle("num", fontName=semi, fontSize=17, leading=19, textColor=INK),
    }
    P = lambda t, s="body": Paragraph(escape(str(t)), st[s])  # noqa: E731
    sev = res["by_severity"]
    reg = ((res.get("technical") or {}).get("register") or {}).get("summary") or {}
    tech = res.get("technical") or {}
    gen = datetime.now(timezone.utc).strftime("%d %b %Y")
    story = [P("DPR TECHNICAL REVIEW · OBSERVATIONS FOR THE REVIEWING OFFICER", "kick"), Spacer(1, 1.5 * mm), P(title, "h1"),
             P(f"Generated {gen} · {len(res['documents'])} documents read · {len(res['findings'])} observations · "
               f"{'processed on this machine' if proj.get('provenance') == 'REAL' else (res.get('synthetic_notice') or 'sample DPR')}", "small"),
             Spacer(1, 5 * mm)]
    tiles = [[Paragraph(f"<font color='{SEV[k][1]}'>{sev.get(k, 0)}</font>", st["num"]) for k in SEV]
             + [Paragraph(f"{reg.get('consistent', 0)}<font size='9' color='#525252'> / {reg.get('structures', 0)}</font>", st["num"])],
             [P(SEV[k][0], "small") for k in SEV] + [P("structures consistent in every document", "small")]]
    t = Table(tiles, colWidths=[30 * mm] * 4 + [60 * mm])
    t.setStyle(TableStyle([("LINEABOVE", (i, 0), (i, 0), 2, colors.HexColor(SEV[k][1])) for i, k in enumerate(SEV)]
                          + [("LINEABOVE", (4, 0), (4, 0), 2, colors.HexColor("#198038")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, 0), 3)]))
    story.append(t)
    truth, risk, g = tech.get("truth") or {}, tech.get("risk") or {}, tech.get("geometry_checked") or {}
    cr = risk.get("capture_recapture") or {}
    sched = sum(1 for i in truth.get("items", []) if i.get("verdict") != "balanced"
                and any(w.get("role") == "schedule" for w in i.get("likely_wrong", [])))
    facts = [["Disputed values resolved", f"{truth.get('disputed', 0)}" + (f" ({sched} where Schedule B is the likely error)" if sched else "")],
             ["Systematic chainage shifts", str(len((tech.get("alignment") or {}).get("shifts") or []))],
             ["Curves recomputed", f"{g.get('curves_checked', 0)} horizontal, {g.get('vertical_curves_checked', 0)} vertical"]]
    if cr:
        facts.append(["Structures possibly unread", f"at most {cr.get('unseen_ci95_upper')} (95% bound)"])
    story += [Spacer(1, 4 * mm), Table([[P(a, "small"), P(b)] for a, b in facts], colWidths=[50 * mm, 130 * mm],
                                       style=TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                                         ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2),
                                                         ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))]
    roles = tech.get("roles") or {}
    story += [P("Documents read", "h2"),
              Table([[P("Document", "small"), P("Read as", "small"), P("Pages / sheets", "small")]]
                    + [[P(d["name"]), P({"schedule_d": "Schedule D", "tcs": "TCS schedule", "alignment": "Alignment report",
                                          "other": "Supporting volume"}.get(roles.get(d["name"], ""), ROLE.get(roles.get(d["name"], ""), "Supporting volume"))),
                        P(d["pages"])] for d in res["documents"]],
                    colWidths=[105 * mm, 45 * mm, 30 * mm], repeatRows=1,
                    style=TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, RULE), ("BACKGROUND", (0, 0), (-1, 0), PANEL),
                                      ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))]
    story.append(P("Observations, highest severity first", "h2"))
    order = {"CRITICAL": 0, "MAJOR": 1, "MINOR": 2, "ADVISORY": 3}
    for n, f in enumerate(sorted(res["findings"], key=lambda f: (order.get(f["severity"], 9), -f.get("priority", 0))), start=1):
        d = latest.get(f["finding_id"], {})
        o = f.get("data") or {}
        name, fg, bg = SEV.get(f["severity"], SEV["ADVISORY"])
        head = Table([[Paragraph(f"<font color='{fg}'><b>{name}</b></font>", st["small"]),
                       Paragraph(f"<font name='{mono}' color='#525252'>{n:02d} · {escape(f['rule_id'])}</font>", st["small"])]],
                     colWidths=[18 * mm, 162 * mm],
                     style=TableStyle([("BACKGROUND", (0, 0), (0, 0), colors.HexColor(bg)), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                                       ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
        block = [head, Spacer(1, 1.2 * mm), P(f["title"], "obs"), Spacer(1, 1 * mm), P(f["explanation"]), Spacer(1, 1.2 * mm),
                 Table([[P(f["formula"], "mono")]], colWidths=[180 * mm],
                       style=TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef2fa")), ("LINEBEFORE", (0, 0), (0, 0), 2, NAVY)]))]
        rows = [(a, o.get(k)) for a, k in (("Value found", "value_found"), ("Requirement", "requirement"), ("Relied on", "code_ref"),
                                          ("Action", "action")) if o.get(k)]
        t = o.get("truth")
        if t:
            lw = (t.get("likely_wrong") or [{}])[0]
            rows.append(("Most likely wrong", f"{ROLE.get(lw.get('role'), lw.get('role', ''))} ({lw.get('source', '')}); most probable value "
                                              f"{t.get('map')} at probability {t.get('posterior', 0):.2f}"))
        rows += [("Evidence", _ev(e)) for e in f["evidence"][:4]]
        rows.append(("Officer decision", {"confirm": "Accepted", "dismiss": "Not accepted", "escalate": "Referred to domain expert"}
                     .get(d.get("decision", ""), "Pending") + (f": {d.get('reason')}" if d.get("reason") else "")))
        block.append(Table([[P(a, "small"), P(b)] for a, b in rows], colWidths=[30 * mm, 150 * mm],
                           style=TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                             ("TOPPADDING", (0, 0), (-1, -1), 1.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2)])))
        block.append(Spacer(1, 2 * mm))
        block.append(Table([[""]], colWidths=[180 * mm], rowHeights=[0.5], style=TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE)])))
        block.append(Spacer(1, 3 * mm))
        story.append(KeepTogether(block))
    story += [P("How these observations were produced", "h2")] + [P("·  " + m) for m in METHODOLOGY + SCOPE]
    doc.build(story)
    return buf.getvalue()
