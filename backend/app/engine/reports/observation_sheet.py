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
SEV_FILL = {"CRITICAL": "F8D7DA", "MAJOR": "FFE5CC", "MINOR": "FFF6CC", "ADVISORY": "E2E8F0"}
SEV_DEF = [("Critical", "Affects approval: contractual scope, safety-critical clearance or a requirement that cannot be met as designed."),
           ("Major", "A discrepancy or non-compliance that must be corrected before the DPR is accepted."),
           ("Minor", "An inconsistency to be corrected; no effect on the design basis."),
           ("Advisory", "For information or justification by the consultant.")]
DECISION = {"confirm": "Accepted by reviewer", "dismiss": "Not accepted", "escalate": "Referred to domain expert"}
MACHINE = "Machine-generated – for review by the NHAI officer"
THIN = Side(style="thin", color="94A3B8")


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
        c.fill = PatternFill("solid", fgColor="1E3A5F")
        c.alignment = Alignment(wrap_text=True, vertical="center")
        c.border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.row_dimensions[row].height = 32


def to_xlsx(res: dict, decisions: list[dict]) -> bytes:
    latest = _latest(decisions)
    wb = Workbook()
    ws = wb.active
    ws.title = "Observations"
    proj = res["project"]
    ws["A1"] = "DPR review – machine-generated observations"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Project: {proj['name']}"
    ws["A3"] = (f"Generated {datetime.now(timezone.utc).strftime('%d %b %Y %H:%M UTC')} · {len(res['findings'])} observations · "
                + ", ".join(f"{SEV_TEXT.get(k, k)} {v}" for k, v in sorted(res["by_severity"].items(), key=lambda kv: SEV_ORDER.get(kv[0], 9))))
    ws["A4"] = (res.get("synthetic_notice") or "Restricted data: for the authorised review only.") + "  " + MACHINE + ". No observation is final until the officer records a decision."
    ws["A4"].font = Font(italic=True, color="9A3412")
    cols = [("S.No", 6), ("Obs. ID", 22), ("Severity", 10), ("Category", 18), ("Observation", 48), ("Document / location", 34),
            ("Value found in DPR", 26), ("Requirement", 30), ("Code clause / schedule relied on", 34), ("Suggested compliance action", 40),
            ("Evidence (quoted)", 44), ("Status", 22), ("Reviewer decision", 18), ("Reviewer remarks", 30),
            ("Consultant reply", 30), ("Compliance status", 16)]
    hr = 6
    _header(ws, cols, hr)
    findings = sorted(res["findings"], key=lambda f: (SEV_ORDER.get(f["severity"], 9), -f.get("priority", 0)))
    for n, f in enumerate(findings, start=1):
        d = latest.get(f["finding_id"], {})
        o = f.get("data") or {}
        ev = f.get("evidence") or []
        row = [n, f["finding_id"], SEV_TEXT.get(f["severity"], f["severity"]), f["check"],
               f"{f['title']}. {f['explanation']}", "\n".join(_where(e) for e in ev[:4]),
               o.get("value_found") or f["formula"], o.get("requirement") or "",
               o.get("code_ref") or "", o.get("action") or "Verify against the source and correct the inconsistent document.",
               "\n".join(f"“{(e.get('quote') or '')[:140]}”" for e in ev[:3] if e.get("quote")), MACHINE,
               DECISION.get(d.get("decision", ""), "Pending review"), d.get("reason", ""), "", ""]
        r = hr + n
        for i, v in enumerate(row, start=1):
            c = ws.cell(row=r, column=i, value=v)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
        ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor=SEV_FILL.get(f["severity"], "FFFFFF"))
    if findings:
        dv = DataValidation(type="list", formula1='"Pending review,Accepted by reviewer,Not accepted,Referred to domain expert"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"M{hr + 1}:M{hr + len(findings)}")
        dv2 = DataValidation(type="list", formula1='"Open,Complied,Partly complied,Not complied"', allow_blank=True)
        ws.add_data_validation(dv2)
        dv2.add(f"P{hr + 1}:P{hr + len(findings)}")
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
        fills = {"ok": "D1FAE5", "differs": "FFE5CC", "missing": "F8D7DA", "n/a": "F1F5F9"}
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

    memo = (res.get("memo") or {}).get("text")
    if memo:
        wsm = wb.create_sheet("Covering memo")
        wsm.column_dimensions["A"].width = 130
        wsm["A1"] = f"Covering memo – draft ({(res.get('memo') or {}).get('by', 'template')})"
        wsm["A1"].font = Font(bold=True, size=12)
        for i, line in enumerate(memo.splitlines(), start=3):
            c = wsm.cell(row=i, column=1, value=line)
            c.alignment = Alignment(wrap_text=True)
    ws3 = wb.create_sheet("Method")
    lines = [("How these observations are produced", True),
             ("1. Every document is classified (Schedule B, DPR report, plan & profile, GAD, estimate, TCS schedule) and read page by page; "
              "tables are rebuilt from word positions, drawings from their text labels and title blocks.", False),
             ("2. Structures are matched across documents by type and chainage (±60 m window). Chainage, span arrangement and clearance are "
              "compared; a structure absent from a document that lists structures is reported.", False),
             ("3. Design values are checked against the project's own Schedule B where it states a requirement, otherwise against the cited "
              "IRC / MoRTH clause. Rule values marked VERIFY must be confirmed against the current edition of the code.", False),
             ("4. Every observation quotes the text it was read from. Nothing is asserted that is not printed in the submitted documents.", False),
             ("", False), ("Severity", True)] + [(f"{a}: {b}", False) for a, b in SEV_DEF] + [
             ("", False), ("Limitations", True),
             ("Observations assist, and do not replace, the Principal / Domain Experts and the Appraisal Committee.", False),
             ("Drawings are read from their text layer; geometry not printed as text is not assessed. Scanned pages need OCR.", False),
             ("A document from which fewer than three structures could be read is not checked for omissions.", False)]
    ws3.column_dimensions["A"].width = 140
    for i, (t, bold) in enumerate(lines, start=1):
        c = ws3.cell(row=i, column=1, value=t)
        c.font = Font(bold=bold, size=12 if bold else 10)
        c.alignment = Alignment(wrap_text=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
