"""DPR review observation sheet (XLSX) in the form an appraisal team circulates to the DPR consultant.

Sheet 'Observations'   one row per machine-generated observation: severity, observation, where it was found
                       (document / page / table / drawing / sheet-row), the value read from the DPR, the requirement and
                       the code clause or schedule relied on, the suggested compliance action, the reviewer's decision,
                       and empty columns for the consultant's reply and the compliance status.
Sheet 'Structure register'  every structure × document with the chainage / span read from each.
Sheet 'Method'         how observations are produced, severity definitions and limitations.
"""
from __future__ import annotations

import io
from datetime import datetime, timezone

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

SEV_ORDER = {"CRITICAL": 0, "MAJOR": 1, "MINOR": 2, "ADVISORY": 3}
SEV_TEXT = {"CRITICAL": "Critical", "MAJOR": "Major", "MINOR": "Minor", "ADVISORY": "Advisory"}
SEV_FILL = {"CRITICAL": "FFD7D9", "MAJOR": "FFD9BE", "MINOR": "FCF4D6", "ADVISORY": "E0E0E0"}
SEV_FONT = {"CRITICAL": "A2191F", "MAJOR": "8A3800", "MINOR": "684E00", "ADVISORY": "393939"}
NAVY = "0B3D91"
ROLE = {"schedule": "Schedule B", "report": "DPR report", "plan_profile": "Plan & profile", "gad": "GAD", "estimate": "Estimate"}
SEV_DEF = [("Critical", "Affects approval: contractual scope, safety-critical clearance or a requirement that cannot be met as designed."),
           ("Major", "A discrepancy or non-compliance that must be corrected before the DPR is accepted."),
           ("Minor", "An inconsistency to be corrected; no effect on the design basis."),
           ("Advisory", "For information or justification by the consultant.")]
DECISION = {"confirm": "Accepted by reviewer", "dismiss": "Not accepted", "escalate": "Referred to domain expert"}
MACHINE = "Machine-generated, for the reviewing officer's decision"
THIN = Side(style="thin", color="C6C6C6")


def _where(e: dict) -> str:
    if e.get("sheet"):
        return f"{e['document']} › sheet '{e['sheet']}'" + (f", row {e['row']}" if e.get("row") else "")
    return f"{e['document']}" + (f", p.{e['page']}" if e.get("page") else "")


def _latest(decisions: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for d in decisions:
        out[d["finding_id"]] = d
    return out


def _header(ws, cols: list[tuple[str, int]], row: int = 1) -> None:
    for i, (name, width) in enumerate(cols, start=1):
        c = ws.cell(row=row, column=i, value=name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(wrap_text=True, vertical="center")
        c.border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.row_dimensions[row].height = 32


def to_xlsx(res: dict, decisions: list[dict]) -> bytes:
    latest = _latest(decisions)
    wb = Workbook()
    proj = res["project"]
    tech = res.get("technical") or {}
    _summary(wb.active, res, tech)
    ws = wb.create_sheet("Observations")
    ws["A1"] = "DPR technical review: observations"
    ws["A1"].font = Font(bold=True, size=14, color=NAVY)
    ws["A2"] = f"Project: {proj['name']}"
    ws["A3"] = (f"Generated {datetime.now(timezone.utc).strftime('%d %b %Y %H:%M UTC')} · {len(res['findings'])} observations · "
                + ", ".join(f"{SEV_TEXT.get(k, k)} {v}" for k, v in sorted(res["by_severity"].items(), key=lambda kv: SEV_ORDER.get(kv[0], 9))))
    ws["A4"] = MACHINE + ". No observation is final until the officer records a decision."
    ws["A4"].font = Font(italic=True, color="525252")
    cols = [("S.No", 6), ("Obs. ID", 22), ("Severity", 10), ("Category", 18), ("Observation", 48), ("Document / location", 34),
            ("Value found in DPR", 26), ("Requirement", 30), ("Code clause / schedule relied on", 34), ("Suggested compliance action", 40),
            ("Most likely wrong document", 30), ("Probability of the stated correct value", 14),
            ("Evidence (quoted)", 44), ("Status", 22), ("Reviewer decision", 18), ("Reviewer remarks", 30),
            ("Consultant reply", 30), ("Compliance status", 16)]
    hr = 6
    _header(ws, cols, hr)
    findings = sorted(res["findings"], key=lambda f: (SEV_ORDER.get(f["severity"], 9), -f.get("priority", 0)))
    for n, f in enumerate(findings, start=1):
        d = latest.get(f["finding_id"], {})
        o = f.get("data") or {}
        ev = f.get("evidence") or []
        t = o.get("truth") or {}
        lw = (t.get("likely_wrong") or [{}])[0]
        wrong = f"{ROLE.get(lw.get('role'), lw.get('role', ''))} ({lw.get('source', '')})" if lw else ""
        if t.get("verdict") == "balanced":
            wrong = "Evenly balanced: confirm against the design basis"
        row = [n, f["finding_id"], SEV_TEXT.get(f["severity"], f["severity"]), f["check"],
               f"{f['title']}. {f['explanation']}", "\n".join(_where(e) for e in ev[:4]),
               o.get("value_found") or f["formula"], o.get("requirement") or "",
               o.get("code_ref") or "", o.get("action") or "Verify against the source and correct the inconsistent document.",
               wrong, (f"{t['map']}: {t['posterior']:.2f}" if t else ""),
               "\n".join(f"“{(e.get('quote') or '')[:140]}”" for e in ev[:3] if e.get("quote")), MACHINE,
               DECISION.get(d.get("decision", ""), "Pending review"), d.get("reason", ""), "", ""]
        r = hr + n
        for i, v in enumerate(row, start=1):
            c = ws.cell(row=r, column=i, value=v)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
        ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor=SEV_FILL.get(f["severity"], "FFFFFF"))
        ws.cell(row=r, column=3).font = Font(bold=True, color=SEV_FONT.get(f["severity"], "161616"))
    if findings:
        dv = DataValidation(type="list", formula1='"Pending review,Accepted by reviewer,Not accepted,Referred to domain expert"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"O{hr + 1}:O{hr + len(findings)}")
        dv2 = DataValidation(type="list", formula1='"Open,Complied,Partly complied,Not complied"', allow_blank=True)
        ws.add_data_validation(dv2)
        dv2.add(f"R{hr + 1}:R{hr + len(findings)}")
    ws.freeze_panes = ws.cell(row=hr + 1, column=6)
    ws.auto_filter.ref = f"A{hr}:{get_column_letter(len(cols))}{hr + max(1, len(findings))}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.print_title_rows = f"{hr}:{hr}"

    reg = (res.get("technical") or {}).get("register") or {}
    if reg.get("rows"):
        ws2 = wb.create_sheet("Structure register")
        roles = reg["roles"]
        cols2 = [("Structure", 16), ("Chainage (Schedule B)", 16)] + [(r["label"], 26) for r in roles] + [("Observations", 30)]
        _header(ws2, cols2)
        fills = {"ok": "EAF7EC", "differs": "FFE8D6", "missing": "FFE3E5", "n/a": "F4F4F4"}
        for i, row in enumerate(reg["rows"], start=2):
            ws2.cell(row=i, column=1, value=row["type"])
            ws2.cell(row=i, column=2, value=row["chainage"])
            for j, role in enumerate(roles, start=3):
                cell = row["cells"].get(role["key"], {"status": "n/a"})
                if cell["status"] in ("ok", "differs"):
                    v = f"{cell['chainage']} · {cell['span']}" + (f" · VC {cell['clearance']:.2f}" if cell.get("clearance") else "")
                else:
                    v = "not found" if cell["status"] == "missing" else "not applicable"
                c = ws2.cell(row=i, column=j, value=v)
                c.fill = PatternFill("solid", fgColor=fills[cell["status"]])
            ws2.cell(row=i, column=3 + len(roles), value=", ".join(row["findings"]))
        ws2.freeze_panes = "C2"

    truth = tech.get("truth") or {}
    if truth.get("sources"):
        wr = wb.create_sheet("Document reliability")
        _header(wr, [("Document", 54), ("Read as", 16), ("Reliability", 12), ("90% interval", 16), ("Values compared", 16),
                     ("In disputes", 12), ("Expected errors", 14)])
        for i, src in enumerate(truth["sources"], start=2):
            for j, v in enumerate([src["source"], ROLE.get(src["role"], src["role"]), round(src["reliability"], 3),
                                   f"{src['ci90'][0]:.2f} to {src['ci90'][1]:.2f}", src["items"], src["in_disputes"],
                                   src["expected_errors"]], start=1):
                wr.cell(row=i, column=j, value=v)
        wr.cell(row=len(truth["sources"]) + 3, column=1,
                value="Reliability is estimated from each document's agreement with the others across every structure (Dawid-Skene, Beta(8,2) prior).")

    memo = (res.get("memo") or {}).get("text")
    if memo:
        wsm = wb.create_sheet("Covering memo")
        wsm.column_dimensions["A"].width = 130
        wsm["A1"] = f"Covering memo :  draft ({(res.get('memo') or {}).get('by', 'template')})"
        wsm["A1"].font = Font(bold=True, size=12)
        for i, line in enumerate(memo.splitlines(), start=3):
            c = wsm.cell(row=i, column=1, value=line)
            c.alignment = Alignment(wrap_text=True)
    ws3 = wb.create_sheet("Method")
    lines = [("How these observations are produced", True),
             ("0. Each document is aligned to Schedule B in road order, and where documents disagree each document's track record across "
              "all structures decides which value is most likely correct (columns 'Most likely wrong document' and 'Probability').", False),
             ("1. Every document is classified (Schedule B, DPR report, plan & profile, GAD, estimate, TCS schedule) and read page by page; "
              "tables are rebuilt from word positions, drawings from their text labels and title blocks.", False),
             ("2. Structures are matched across documents by type and chainage (±60 m window). Chainage, span arrangement and clearance are "
              "compared; a structure absent from a document that lists structures is reported.", False),
             ("3. Design values are checked against the project's own Schedule B where it states a requirement, otherwise against the cited "
              "IRC / MoRTH clause. Rule values marked VERIFY must be confirmed against the current edition of the code.", False),
             ("4. Every observation quotes the text it was read from. Nothing is asserted that is not printed in the submitted documents.", False),
             ("", False), ("Severity", True)] + [(f"{a}: {b}", False) for a, b in SEV_DEF] + [
             ("", False), ("Role of the officer", True),
             ("Observations assist, and do not replace, the Principal / Domain Experts and the Appraisal Committee.", False)]
    ws3.column_dimensions["A"].width = 140
    for i, (t, bold) in enumerate(lines, start=1):
        c = ws3.cell(row=i, column=1, value=t)
        c.font = Font(bold=bold, size=12 if bold else 10)
        c.alignment = Alignment(wrap_text=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _summary(ws, res: dict, tech: dict) -> None:
    """First sheet: what was reviewed and what was found, in one screen."""
    ws.title = "Summary"
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 70
    ws["A1"] = "RAKSHAK · DPR technical review"
    ws["A1"].font = Font(bold=True, size=16, color=NAVY)
    ws["A2"] = res["project"]["name"]
    ws["A2"].font = Font(bold=True, size=12)
    ws["A3"] = f"Generated {datetime.now(timezone.utc).strftime('%d %b %Y')} · {MACHINE}"
    ws["A3"].font = Font(italic=True, color="525252")
    reg = (tech.get("register") or {}).get("summary") or {}
    truth, risk, g = tech.get("truth") or {}, tech.get("risk") or {}, tech.get("geometry_checked") or {}
    cr = risk.get("capture_recapture") or {}
    rows = [("Observations", None)] + [(SEV_TEXT[k], res["by_severity"].get(k, 0)) for k in SEV_ORDER] + [
        ("", None), ("Coverage", None), ("Documents read", len(res["documents"])),
        ("Structures in the register", reg.get("structures", 0)), ("Consistent in every document", reg.get("consistent", 0)),
        ("Structures with observations", reg.get("with_observations", 0)),
        ("Horizontal curves recomputed", g.get("curves_checked", 0)), ("Vertical curves recomputed", g.get("vertical_curves_checked", 0)),
        ("", None), ("Assurance", None), ("Disputed values resolved (most likely wrong document named)", truth.get("disputed", 0)),
        ("Systematic chainage shifts", len((tech.get("alignment") or {}).get("shifts") or []))]
    if cr:
        rows.append(("Structures possibly unread (95% upper bound)", cr.get("unseen_ci95_upper")))
    for i, (a, b) in enumerate(rows, start=5):
        ca = ws.cell(row=i, column=1, value=a)
        if b is None and a:
            ca.font = Font(bold=True, color="FFFFFF")
            ca.fill = PatternFill("solid", fgColor=NAVY)
            ws.cell(row=i, column=2).fill = PatternFill("solid", fgColor=NAVY)
        elif a:
            cb = ws.cell(row=i, column=2, value=b)
            cb.alignment = Alignment(horizontal="left")
            if a in SEV_TEXT.values():
                k = [k for k, v in SEV_TEXT.items() if v == a][0]
                ca.fill = PatternFill("solid", fgColor=SEV_FILL[k])
                ca.font = Font(bold=True, color=SEV_FONT[k])
