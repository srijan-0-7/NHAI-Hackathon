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
    assert wb.sheetnames == ["Observations", "Structure register", "Method"]
    ws = wb["Observations"]
    header = [c.value for c in ws[6]]
    assert header[:3] == ["S.No", "Obs. ID", "Severity"] and "Consultant reply" in header
    rows = list(ws.iter_rows(min_row=7, values_only=True))
    assert len(rows) == len(runs["moderate"]["findings"])
    assert rows[0][2] == "Critical"
    assert all(r[11].startswith("Machine-generated") for r in rows)
