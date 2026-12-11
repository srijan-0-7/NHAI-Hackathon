"""Technical-schedule validation: extraction from tables / drawings / GADs, structure matching, geometry, TCS, export."""
import io
import json
from pathlib import Path

import fitz
import pytest
from openpyxl import load_workbook

from app.engine.checks.technical import build_register, min_radius
from app.engine.extract.technical import chainages, classify_role, extract_technical, norm_span, structure_type
from app.engine.ingest.pack import load_pack
from app.engine.models import Document
from app.engine.pipeline import run_audit
from app.engine.reports.observation_sheet import to_xlsx

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def runs():
    return {p: run_audit(ROOT / "samples" / p) for p in ("clean", "moderate", "heavy")}


def _ts(findings):
    return {(f["rule_id"], f["location"]) for f in findings if f["rule_id"].startswith("TS-")}


def _labels(profile):
    lab = json.loads((ROOT / "samples" / profile / "labels.json").read_text(encoding="utf-8"))["anomalies"]
    return {(m["rule_id"], m["location"]) for a in lab for m in a["matches"] if m["rule_id"].startswith("TS-")}


def test_technical_findings_match_labels_exactly(runs):
    assert not _ts(runs["clean"]["findings"])
    for prof in ("moderate", "heavy"):
        assert _ts(runs[prof]["findings"]) == _labels(prof), prof


def test_every_technical_observation_has_requirement_and_action(runs):
    for f in runs["heavy"]["findings"]:
        if f["rule_id"].startswith("TS-"):
            assert f["evidence"] and all(e["quote"] for e in f["evidence"])
            assert f["data"]["action"] and f["data"]["value_found"]


def test_default_run_excludes_financial_module(runs):
    rules = {f["rule_id"] for f in runs["heavy"]["findings"]}
    assert not rules & {"RATE-DEV", "TENDER-ELIGIBILITY", "BENFORD", "COST-ESC", "SCOPE-UNAUTH"}
    assert runs["heavy"]["modules"] == ["technical", "core"]


def test_register_covers_all_roles(runs):
    reg = runs["moderate"]["technical"]["register"]
    assert [r["key"] for r in reg["roles"]] == ["schedule", "report", "plan_profile", "gad", "estimate"]
    assert reg["summary"]["structures"] >= 40 and reg["summary"]["with_observations"] >= 5


@pytest.mark.parametrize("text,expected", [
    ("VUP at Km 12+350", ("vup", [12350.0])), ("Light Vehicular Underpass CH 3+005", ("lvup", [3005.0])),
    ("PROP. BOX CULVERT (1x3.0x3.0 m) CH 36+390", ("box_culvert", [36390.0])),
    ("Minor Bridge | 4+005 | 3 x 12.0", ("minor_bridge", [4005.0])), ("BC 40 mm and DBM", (None, [])),
])
def test_type_and_chainage(text, expected):
    assert (structure_type(text), chainages(text)) == expected


def test_span_normalisation():
    assert norm_span("Span arrangement : 2 x 10.0 m") == "2x10"
    assert norm_span("1 x 3.0 x 3.0") == "1x3x3"
    assert norm_span("at Km 12+350 (1x20.0 m)") == "1x20"
    assert norm_span("no span here 12+350") is None


def test_roles():
    mk = lambda n, k="dpr_pdf": Document(name=n, kind=k, sha256="x")  # noqa: E731
    assert classify_role(mk("Schedule B R1.pdf")) == "schedule"
    assert classify_role(mk("Schedule A R1.pdf")) == "other"
    assert classify_role(mk("TCS Schedule.pdf")) == "tcs"
    assert classify_role(mk("Plan & Profile Vol IV.pdf")) == "plan_profile"
    assert classify_role(mk("GAD of structures.pdf")) == "gad"
    assert classify_role(mk("Cost Estimate R4.xlsx", "boq_xlsx")) == "estimate"
    assert classify_role(mk("Draft DPR (Main Report) R1.pdf")) == "report"


def test_min_radius_formula():
    assert min_radius(100) == 360 and min_radius(80) == 230


def _pdf(path: Path, lines: list[tuple[float, float, str]], landscape=False):
    doc = fitz.open()
    page = doc.new_page(width=842 if landscape else 595, height=595 if landscape else 842)
    for x, y, s in lines:
        page.insert_text((x, y), s, fontsize=8)
    doc.save(path)


def test_format_variants_and_existing_tables(tmp_path):
    """Column order, 'Ch.' prefixes, and an inventory of EXISTING structures that must not be compared."""
    _pdf(tmp_path / "Schedule B.pdf", [
        (40, 60, "Table 4: List of Vehicular Underpasses"),
        (40, 80, "Sl"), (90, 80, "Span Arrangement (m)"), (230, 80, "Vertical Clearance (m)"), (370, 80, "Location (Ch.)"),
        (40, 100, "1"), (90, 100, "1 x 20.0"), (230, 100, "5.50"), (370, 100, "Ch. 12+350"),
        (40, 120, "2"), (90, 120, "1 x 20.0"), (230, 120, "5.50"), (370, 120, "Ch. 18+900"),
        (40, 140, "3"), (90, 140, "1 x 20.0"), (230, 140, "5.50"), (370, 140, "Ch. 25+120")])
    _pdf(tmp_path / "DPR Main Report.pdf", [
        (40, 60, "5.2 Inventory of existing structures"),
        (40, 80, "VUP"), (120, 80, "12+100"), (200, 80, "1 x 7.5"),
        (40, 120, "6.1 Proposed structures"),
        (40, 140, "VUP"), (120, 140, "12+350"), (200, 140, "1 x 20.0"),
        (40, 160, "VUP"), (120, 160, "18+900"), (200, 160, "1 x 20.0"),
        (40, 180, "VUP"), (120, 180, "25+120"), (200, 180, "1 x 16.0")])
    p = load_pack(tmp_path)
    extract_technical(p)
    sched = sorted((s.chainage_m, s.span_text, s.vertical_clearance_m) for s in p.structures if s.role == "schedule")
    assert sched == [(12350.0, "1x20", 5.5), (18900.0, "1x20", 5.5), (25120.0, "1x20", 5.5)]
    rep = sorted(s.chainage_m for s in p.structures if s.role == "report")
    assert rep == [12350.0, 18900.0, 25120.0]  # the existing VUP at 12+100 is not part of the proposal
    reg = build_register(p)
    assert len(reg) == 3
    res = run_audit(tmp_path)
    assert _ts(res["findings"]) == {("TS-STRUCT-SPAN", "vup@25120")}


def test_observation_sheet(runs):
    data = to_xlsx(runs["moderate"], [])
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["Summary", "Observations", "Structure register", "Document reliability", "Covering memo", "Method"]
    ws = wb["Observations"]
    header = [c.value for c in ws[6]]
    assert header[:3] == ["S.No", "Obs. ID", "Severity"] and "Consultant reply" in header and "Most likely wrong document" in header
    rows = list(ws.iter_rows(min_row=7, values_only=True))
    assert len(rows) == len(runs["moderate"]["findings"])
    assert rows[0][2] == "Critical"
    status = header.index("Status")
    assert all(r[status].startswith("Machine-generated") for r in rows)
    assert any(r[header.index("Most likely wrong document")] for r in rows)


# ---------------------------------------------------------------------------------------------------------------
# Layouts observed in real DPR packs. All values below are invented; no supplied project data is used.
# ---------------------------------------------------------------------------------------------------------------
from openpyxl import Workbook  # noqa: E402

from app.engine.checks.technical import GeometryCheck, StructureRegisterCheck  # noqa: E402
from app.engine.extract.technical import prenormalise  # noqa: E402


def test_split_span_cells_and_widths():
    assert prenormalise("1 | 12+340 | - | 1 | x | 3.0 | 3.0 | Balancing") == "1 | 12+340 | - | 1x3.0 | 3.0 | Balancing"
    assert norm_span(prenormalise("2 | x 10.0 | 20.0 | 22.0"), "minor_bridge") == "2x10"
    assert norm_span("3 x 30.00 | 90.00 | Viaduct 2 x 12.775", "major_bridge") == "3x30"  # width is not a span
    assert norm_span("4x30 + 4x35 + 4x30", "flyover") == norm_span("4x35 + 8x30", "flyover") == "4x35 + 8x30"
    assert norm_span("1 x 3.0 x 3.0", "box_culvert") == "1x3"  # culvert height is not compared
    assert norm_span("SPAN: 1X1.2Øm", "pipe_culvert") == "1x1.2"
    assert norm_span(prenormalise("1@20.0"), "vup") == "1x20"


def _mkpdf(path, lines, size=(595, 842)):
    doc = fitz.open()
    page = doc.new_page(width=size[0], height=size[1])
    for x, y, s in lines:
        page.insert_text((x, y), s, fontsize=8)
    doc.save(path)


def test_contract_schedule_layout(tmp_path):
    """Multi-line headers, span split over cells, clearance after the span, a running footer with chainages, a
    generic 'Culverts' table resolved by opening, and a stretch table (two chainages) that is not a structure."""
    rows = [(40, 40, "2.9.2 Vehicle Underpasses (VUP)"),
            (40, 60, "Design"), (120, 60, "*Clear Span"), (260, 60, "Minimum"),
            (40, 72, "Chainage"), (120, 72, "Arrangement"), (260, 72, "Vertical Clearance (m)"),
            (40, 90, "1"), (80, 90, "12+340"), (120, 90, "22.50"), (170, 90, "1 x 20"), (260, 90, "5.5"),
            (40, 110, "2"), (80, 110, "18+120"), (120, 110, "22.50"), (170, 110, "1 x 20"), (260, 110, "5.0"),
            (40, 130, "3"), (80, 130, "21+600"), (120, 130, "22.50"), (170, 130, "1 x 20"), (260, 130, "5.5"),
            (40, 160, "7.2.8 Reconstruction of Existing Culverts:"),
            (40, 175, "Sr."), (80, 175, "Design Chainage (km)"), (200, 175, "Span (m)"), (300, 175, "Vertical Clearance (m)"),
            (40, 190, "1"), (80, 190, "13+010"), (200, 190, "1"), (225, 190, "x"), (245, 190, "2.0"), (300, 190, "2.0"),
            (40, 205, "2"), (80, 205, "14+250"), (200, 205, "1"), (225, 205, "x"), (245, 205, "3.0"), (300, 205, "3.0"),
            (40, 220, "3"), (80, 220, "15+480"), (200, 220, "1"), (225, 220, "x"), (245, 220, "1.2"), (300, 220, "-"),
            (40, 250, "2.10 Typical Cross Section (TCS)"), (40, 265, "Sr."), (80, 265, "From"), (140, 265, "To"), (200, 265, "TCS No."),
            (40, 280, "1"), (80, 280, "10+000"), (140, 280, "16+000"), (200, 280, "TCS-1"), (260, 280, "Two-Lane Flyover with slip road"),
            (40, 820, "Fictional Highway Section (Design Ch. 10+000 to Design Ch. 30+000) – Schedule B")]
    for i in range(6):  # the footer repeats on every page of a real schedule
        if i == 0:
            _mkpdf(tmp_path / "Schedule B.pdf", rows)
    doc = fitz.open(tmp_path / "Schedule B.pdf")
    for i in range(5):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((40, 820), f"Fictional Highway Section (Design Ch. 10+000 to Design Ch. 30+000) – Schedule B | {i + 2}", fontsize=8)
    doc.saveIncr()
    p = load_pack(tmp_path)
    extract_technical(p)
    got = sorted((s.stype, s.chainage_m, s.span_text, s.vertical_clearance_m) for s in p.structures)
    assert got == [("box_culvert", 13010.0, "1x2", None), ("box_culvert", 14250.0, "1x3", None),
                   ("pipe_culvert", 15480.0, "1x1.2", None),
                   ("vup", 12340.0, "1x20", 5.5), ("vup", 18120.0, "1x20", 5.0), ("vup", 21600.0, "1x20", 5.5)]
    assert [(s.from_m, s.to_m, s.tcs_type) for s in p.tcs_segments] == [(10000.0, 16000.0, "TCS-1")]


def test_drawing_labels_split_and_merged(tmp_path):
    lines = [(100, 100, "TYPE: HPC CHAINAGE: 12+335 SPAN: 1X1.2Øm"),
             (400, 100, "TYPE: BOX CULVERT CHAINAGE: 12+910 SPAN: 1X2m 2+240"),
             (100, 300, "CHAINAGE: 13+300 SPAN: 1X20m"), (100, 312, "TYPE: VUP"),
             (100, 500, "TYPE: MNB CHAINAGE: 14+810 SPAN: 2X6m"),
             (600, 500, "TYPE: CANAL SHYPHONE CHAINAGE: 15+285 SPAN: 1X2M")]
    _mkpdf(tmp_path / "Plan and Profile.pdf", lines, size=(1191, 842))
    p = load_pack(tmp_path)
    extract_technical(p)
    got = sorted((s.stype, s.chainage_m, s.span_text) for s in p.structures)
    assert got == [("box_culvert", 12910.0, "1x2"), ("canal_syphon", 15285.0, "1x2"), ("minor_bridge", 14810.0, "2x6"),
                   ("pipe_culvert", 12335.0, "1x1.2"), ("vup", 13300.0, "1x20")]


def _wb(path, sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(path)


def test_estimate_workbook_numeric_chainages_and_stale_sheet(tmp_path):
    _mkpdf(tmp_path / "Schedule B.pdf", [
        (40, 40, "List of Minor Bridges"), (40, 60, "Sr."), (80, 60, "Design Chainage"), (200, 60, "Span (m)"),
        (40, 80, "1"), (80, 80, "11+200"), (200, 80, "2 x 7.0"),
        (40, 95, "2"), (80, 95, "12+500"), (200, 95, "1 x 22.0"),
        (40, 110, "3"), (80, 110, "13+700"), (200, 110, "3 x 10.0")])
    _wb(tmp_path / "Cost Estimate.xlsx", {
        "Abs-Bridge": [["S.No", "Description", "Unit", "Qty", "Rate", "Amount"], [1, "Minor bridge works", "LS", 1, 100, 100]],
        "Bridge": [["Sl. No.", "Existing Chainage", "Design Chainage", "Structure", "Proposed structure (No. x Span) (m)", None, None],
                   [1, 11150, 11200, "Minor Bridge", 2, "x", 6.5],
                   [2, 12450, 12500, "Minor Bridge", 1, "x", 22],
                   [3, 13650, 13700, "Minor Bridge", 3, "x", 10]],
        "Grade Seperator": [["Chainage", "Structure", "Size"], [10500, "Flyover", "13x30"], [11650, "Flyover", "13x30"],
                            [13000, "Flyover", "14x30"], [14200, "CUP", "1x7"]],
        "SR VOL": [["Chainage", "Structure", "Span"], [12500, "Minor Bridge", "3x7"]]})
    p = load_pack(tmp_path)
    extract_technical(p)
    est = sorted((s.source.sheet, s.chainage_m, s.span_text) for s in p.structures if s.role == "estimate")
    assert ("Bridge", 11200.0, "2x6.5") in est and ("Bridge", 12500.0, "1x22") in est
    assert not any(sheet == "SR VOL" for sheet, _, _ in est)  # volume sheets tag stations, they are not lists
    fs = StructureRegisterCheck().run(p)
    keys = {(f.rule_id, f.location) for f in fs}
    assert ("TS-STRUCT-SPAN", "minor_bridge@11200") in keys
    assert ("TS-STRUCT-MISSING", "sheet:Grade Seperator") in keys  # one observation for the superseded sheet
    assert not any(f.location.startswith("flyover@") for f in fs)


def test_speed_stretches_and_alignment_report(tmp_path):
    _mkpdf(tmp_path / "Schedule B.pdf", [
        (40, 40, "2.2 Design Speed:"), (40, 55, "designed for a design speed of 100 kmph in Plain & Rolling Terrain"),
        (40, 80, "Sr."), (80, 80, "From"), (140, 80, "To"), (200, 80, "Type of deficiency"),
        (40, 95, "01"), (80, 95, "12+000"), (140, 95, "12+800"), (200, 95, "Sharp Curve"), (300, 95, "design speed of at least 80 kmph"),
        (40, 110, "02"), (80, 110, "14+000"), (140, 110, "14+300"), (200, 110, "Sharp Curve"), (300, 110, "design speed of at least 80 kmph"),
        (40, 125, "03"), (80, 125, "19+600"), (140, 125, "19+800"), (200, 125, "Sharp Curve"), (300, 125, "design speed of at least 80 kmph")])
    _mkpdf(tmp_path / "Schedule D.pdf", [
        (40, 40, "Design Speed: sections with a deviation in design speed"),
        (40, 60, "1"), (80, 60, "11+500"), (140, 60, "13+000"), (200, 60, "1500"), (260, 60, "80 km/h"),
        (40, 75, "2"), (80, 75, "13+900"), (140, 75, "14+500"), (200, 75, "600"), (260, 75, "80 km/h"),
        (40, 90, "3"), (80, 90, "22+000"), (140, 90, "23+000"), (200, 90, "1000"), (260, 90, "80 km/h")])
    _wb(tmp_path / "Curve Report.xlsx", {"HCR": [
        ["Sr. No.", "Radius", None, "Start Station", "End Station", "Hand of Arc", "Design Speed", "Super Elevation", "Type"],
        [1, "500.000m", None, "12+100.00m", "12+300.00m", "Left", "80 km/h", 7, "Curve"],
        [2, "1200.000m", None, "16+100.00m", "16+300.00m", "Right", "80 km/h", None, "Curve"],
        [3, "250.000m", None, "17+100.00m", "17+200.00m", "Right", "80 km/h", None, "Curve"],
        [4, "75.000m", None, "17+000.00m", "17+100.00m", None, "80 km/h", None, "Spiral-Curve-Spiral"]]})
    p = load_pack(tmp_path)
    extract_technical(p)
    assert sorted((c.radius_m, c.from_m) for c in p.curves) == [(250.0, 17100.0), (500.0, 12100.0), (1200.0, 16100.0)]
    fs = GeometryCheck().run(p)
    got = {(f.rule_id, f.location, f.severity) for f in fs}
    assert ("TS-SPEED-STRETCH", "19600-19800", "MAJOR") in got  # Schedule B stretch not in Schedule D
    assert not any(r == "TS-SPEED-STRETCH" and loc.startswith("22000") for r, loc, _ in got)  # D is the authority
    assert ("TS-CURVE-SPEED", "C 16+100.00", "ADVISORY") in got  # 80 km/h outside D, but radius meets 100 km/h
    assert ("TS-CURVE-SPEED", "C 17+100.00", "MAJOR") in got
    assert not any(loc == "C 12+100.00" for _, loc, _ in got)  # inside a listed stretch, radius fine for 80 km/h


def test_summary_counts_existing_vs_proposed(tmp_path):
    _mkpdf(tmp_path / "DPR Main Report.pdf", [
        (40, 40, "Table 2-2 Key Features of the Project (existing road)"), (40, 55, "1. Box Culvert = 15 Nos."),
        (40, 300, "Table 6-2 Key Features of the Proposed Alignment"), (40, 315, "14"), (80, 315, "Box Culverts"), (200, 315, "44 Nos."),
        (40, 500, "Table 14-1 Salient features"), (40, 515, "Proposed features"), (200, 515, "Current road"), (300, 515, "Proposed"),
        (40, 530, "Box Culverts (Nos.)"), (200, 530, "15"), (300, 530, "42")])
    p = load_pack(tmp_path)
    extract_technical(p)
    assert sorted(c.count for c in p.counts if c.stype == "box_culvert") == [42, 44]  # existing-road count ignored


def test_schedule_table_arithmetic_and_tcs_references(tmp_path):
    from app.engine.checks.tables import TableCheck
    _mkpdf(tmp_path / "Schedule B.pdf", [
        (40, 40, "2.10 Typical Cross Section (TCS)"), (40, 55, "Sr."), (80, 55, "From"), (140, 55, "To"), (200, 55, "TCS No."),
        (40, 70, "1"), (80, 70, "10+000"), (140, 70, "11+000"), (200, 70, "TCS-1"),
        (40, 85, "2"), (80, 85, "11+000"), (140, 85, "12+000"), (200, 85, "TCS-2"),
        (40, 120, "6.1 Lined drains"), (40, 135, "Sr."), (80, 135, "From"), (140, 135, "To"), (200, 135, "LHS"), (240, 135, "RHS"),
        (300, 135, "Total Length (m)"),
        (40, 150, "1"), (80, 150, "10+100"), (140, 150, "10+300"), (200, 150, "200"), (240, 150, "200"), (300, 150, "400"), (360, 150, "TCS-1"),
        (40, 165, "2"), (80, 165, "11+200"), (140, 165, "11+400"), (200, 165, "200"), (240, 165, "200"), (300, 165, "300"), (360, 165, "TCS-1"),
        (40, 180, "3"), (80, 180, "11+500"), (140, 180, "11+600"), (200, 180, "250"), (240, 180, "-"), (300, 180, "250"), (360, 180, "TCS-2"),
        (40, 195, "Total Length (m)"), (300, 195, "950")])
    p = load_pack(tmp_path)
    extract_technical(p)
    got = {(f.rule_id, f.location) for f in TableCheck().run(p)}
    assert ("TS-TABLE-ARITH", "row:11200-11400:total") in got   # 200 + 200 ≠ 300
    assert ("TS-TABLE-ARITH", "row:11500-11600:len") in got     # 250 m on a 100 m stretch
    assert ("TS-TCS-REF", "tcsref:11200-11400") in got           # TCS-1 quoted where the schedule has TCS-2
    assert not any(loc == "row:10100-10300:total" for _, loc in got)
    assert not any(r == "TS-TABLE-ARITH" and loc.startswith("total:") for r, loc in got)  # 400 + 300 + 250 = 950


# ---------------------------------------------------------------------------------------------------------------
# AI assist: grounded row recovery and the review memo (stand-in models; no network)
# ---------------------------------------------------------------------------------------------------------------
import re as _re  # noqa: E402

from app.engine import ai  # noqa: E402


class _Faithful:
    """Stand-in for a model that copies values from each row (what a good model does)."""
    model, local, ai_assist, label = "faithful-mock", True, True, "mock"

    def complete(self, system, user):
        if "memo" in system:
            obs = json.loads(user)["observations"]
            return json.dumps({"memo": "Please reply to: " + "; ".join(f"[{o['id']}] {o['title']}" for o in obs[:3])})
        rows = []
        for line in user.splitlines():
            m = _re.match(r"Row (\d+): \[table: (.*?)\] (.*)", line)
            if not m:
                continue
            text = m.group(3)
            km = _re.search(r"(\d{1,3}\.\d{3})", text)
            sp = _re.search(r"(\d+\s*x\s*\d+(?:\.\d+)?)", text)
            st = structure_type(text) or structure_type(m.group(2))
            rows.append({"i": int(m.group(1)), "type": st, "chainage": km.group(1) if km else None, "span": sp.group(1) if sp else None})
        return json.dumps({"rows": rows})


class _Inventor(_Faithful):
    """Stand-in for a model that invents values."""
    def complete(self, system, user):
        if "memo" in system:
            return json.dumps({"memo": "Reply to [X-999]: the bridge at 99+999 is 7 m short."})
        n = len([ln for ln in user.splitlines() if ln.startswith("Row ")])
        return json.dumps({"rows": [{"i": i, "type": "vup", "chainage": "99+999", "span": "9 x 99"} for i in range(1, n + 1)]})


def _decimal_km_pack(tmp_path):
    """A layout the rules cannot read: chainage in km with no chainage header, type in the table title."""
    _mkpdf(tmp_path / "Schedule B.pdf", [
        (40, 40, "List of Minor Bridges"), (40, 60, "Sl"), (80, 60, "Location"), (200, 60, "Arrangement"), (300, 60, "Remarks"),
        (40, 80, "1"), (80, 80, "Near village A, 12.340"), (200, 80, "2 x 10.0"), (300, 80, "New"),
        (40, 95, "2"), (80, 95, "Near village B, 18.120"), (200, 95, "3 x 12.0"), (300, 95, "New"),
        (40, 110, "3"), (80, 110, "Near village C, 21.600"), (200, 110, "1 x 20.0"), (300, 110, "New")])
    p = load_pack(tmp_path)
    extract_technical(p)
    return p


def test_ai_row_recovery_is_grounded(tmp_path):
    p = _decimal_km_pack(tmp_path)
    assert not p.structures  # the rules cannot read this layout
    st = ai.recover_rows(p, _Faithful(), tmp_path / "c")
    assert st["accepted"] == 3 and st["rejected"] == 0
    assert sorted((s.stype, s.chainage_m, s.span_text, s.method) for s in p.structures) == [
        ("minor_bridge", 12340.0, "2x10", "ai"), ("minor_bridge", 18120.0, "3x12", "ai"), ("minor_bridge", 21600.0, "1x20", "ai")]
    assert all(s.source.quote and s.source.page == 1 for s in p.structures)


def test_ai_invented_values_are_rejected(tmp_path):
    p = _decimal_km_pack(tmp_path)
    st = ai.recover_rows(p, _Inventor(), tmp_path / "c")
    assert st["accepted"] == 0 and st["rejected"] == 3 and not p.structures
    assert {r["reason"] for r in st["rejected_rows"]} == {"chainage not printed in the row"}


def test_review_memo_is_validated(runs, tmp_path):
    res = runs["moderate"]
    good = ai.draft_memo(res, _Faithful(), tmp_path / "c1")
    assert good["by"].startswith("AI") and "[" in good["text"]
    bad = ai.draft_memo(res, _Inventor(), tmp_path / "c2")
    assert bad["by"] == "template" and "rejected" in bad["note"]
    assert res["memo"]["by"] == "template" and res["findings"][0]["finding_id"] in res["memo"]["text"]


def test_restricted_data_only_goes_to_a_local_model(monkeypatch):
    monkeypatch.setenv("RAKSHAK_LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    client, why = ai.get_client("REAL")
    assert client is None and "local model" in why
    monkeypatch.setenv("RAKSHAK_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("RAKSHAK_OLLAMA_HOST", "http://example.com:11434")
    client, why = ai.get_client("REAL")
    assert client is None and "localhost" in why
