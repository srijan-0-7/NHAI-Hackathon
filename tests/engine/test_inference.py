"""Truth discovery, sequence alignment / chainage shifts, residual risk and the geometry calculations."""
import json
import math
from pathlib import Path

import pytest

from app.engine.checks.geometry_math import GeometryMathCheck, superelevation_required, transition_required
from app.engine.inference.align import ShiftMap, detect_shifts, segment
from app.engine.inference.risk import (capture_recapture, chapman, clopper_pearson, precision_lower_bound, sprt_plan,
                                       zero_failure_n)
from app.engine.inference.truth import dawid_skene
from app.engine.models import KValueRow, Project, SourceRef, StructureRecord, VerticalCurveRecord, CurveRecord
from app.engine.pipeline import run_audit

ROOT = Path(__file__).resolve().parents[2]
RELATED = [{"box_culvert", "pipe_culvert"}]


def _src(doc="d.pdf", page=1):
    return SourceRef(document=doc, page=page, quote="x")


# ------------------------------------------------------------------------------------------------ truth discovery
def test_dawid_skene_breaks_a_tie_by_track_record():
    # 'good' and 'bad' agree with 'ref' on 20 items, except 'bad' is wrong on 6 of them; then a 1-vs-1 dispute.
    items = []
    for i in range(20):
        wrong = i < 6
        items.append({"values": [0, 1] if wrong else [0], "obs": {"ref": 0, "good": 0, "bad": 1 if wrong else 0}})
    items.append({"values": [0, 1], "obs": {"good": 0, "bad": 1}})
    pi, post, _ = dawid_skene(items)
    assert pi["good"] > pi["bad"]
    assert post[-1][0] > 0.75  # the reliable document's value wins the tie
    assert all(abs(sum(p) - 1) < 1e-9 for p in post)


def test_truth_discovery_names_the_wrong_document_in_samples():
    res = run_audit(ROOT / "samples" / "heavy")
    lab = json.loads((ROOT / "samples" / "heavy" / "labels.json").read_text(encoding="utf-8"))["anomalies"]
    by = {(f["rule_id"], f["location"]): f for f in res["findings"]}
    checked = 0
    for a in lab:
        t = a.get("truth")
        if not t or "wrong_role" not in t:
            continue
        f = by[(a["matches"][0]["rule_id"], a["matches"][0]["location"])]
        assert f["data"]["truth"]["likely_wrong"][0]["role"] == t["wrong_role"], a["note"]
        checked += 1
    assert checked >= 4
    assert any(a.get("truth", {}).get("wrong_role") == "schedule" for a in lab)  # Schedule B itself wrong is covered
    assert res["technical"]["truth"]["sources"]


# ------------------------------------------------------------------------------------------------ alignment
def _recs(chs, role, doc, types=None):
    types = types or ["box_culvert"] * len(chs)
    return [StructureRecord(stype=t, chainage_m=c, role=role, source=_src(doc, i + 1)) for i, (c, t) in enumerate(zip(chs, types))]


def test_segmentation_finds_a_step():
    segs = segment([0, 1, -1, 0, 150, 151, 149, 150, 150, 0, 1])
    meds = [round(m) for _, _, m in segs]
    assert 150 in meds and meds.count(150) == 1


def test_alignment_detects_a_constant_offset_larger_than_the_window():
    chs = [1000, 1600, 2300, 2900, 3500, 4200, 4800, 5600, 6100]
    types = ["box_culvert", "vup", "box_culvert", "pipe_culvert", "minor_bridge", "box_culvert", "vup", "box_culvert", "pipe_culvert"]
    sched = _recs(chs, "schedule", "sb.pdf", types)
    draw = _recs([c + (200 if 2000 <= c <= 5000 else 0) for c in chs], "plan_profile", "pp.pdf", types)
    shifts, strips = detect_shifts(sched + draw, RELATED, ["schedule", "plan_profile"])
    assert len(shifts) == 1 and shifts[0]["offset_m"] == 200 and shifts[0]["n"] == 5
    smap = ShiftMap(shifts)
    assert smap.of(draw[3]) == 2900 and smap.of(draw[0]) == 1000


def test_no_shift_for_isolated_chainage_errors():
    chs = [1000, 1600, 2300, 2900, 3500, 4200, 4800]
    sched = _recs(chs, "schedule", "sb.pdf")
    draw = _recs([c + (40 if i == 3 else 0) for i, c in enumerate(chs)], "plan_profile", "pp.pdf")
    shifts, _ = detect_shifts(sched + draw, RELATED, ["schedule", "plan_profile"])
    assert shifts == []


def test_shift_collapses_into_one_observation_in_samples():
    res = run_audit(ROOT / "samples" / "moderate")
    shift = [f for f in res["findings"] if f["rule_id"] == "TS-CHAINAGE-SHIFT"]
    assert len(shift) == 1 and len(shift[0]["data"]["structure_keys"]) >= 3
    off = run_audit(ROOT / "samples" / "moderate", overrides={"struct_align": False})
    n_on = sum(f["rule_id"].startswith("TS-STRUCT") for f in res["findings"])
    n_off = sum(f["rule_id"].startswith("TS-STRUCT") for f in off["findings"])
    assert n_off > n_on + 4  # without alignment the stretch shows up as many separate observations


# ------------------------------------------------------------------------------------------------ residual risk
def test_chapman_and_bounds():
    n, var = chapman(100, 90, 85)
    assert n == pytest.approx(101 * 91 / 86 - 1)
    assert var > 0
    assert precision_lower_bound(47, 47) == pytest.approx(0.05 ** (1 / 47))
    assert round(precision_lower_bound(47, 47), 3) == 0.938
    lo, hi = clopper_pearson(5, 10)
    assert lo < 0.5 < hi
    plan = sprt_plan()
    assert plan["clean_checks_to_accept"] == math.ceil(math.log(0.05 / 0.95) / math.log(0.9 / 0.98))
    n0 = zero_failure_n(167)
    assert 20 <= n0 <= 30


def test_capture_recapture_upper_bound_not_degenerate():
    clusters = [{"stype": "box_culvert", "records": _recs([i], "schedule", "a") + (_recs([i], "plan_profile", "b") if i != 3 else [])}
                for i in range(40)]
    cr = capture_recapture(clusters)
    assert cr["seen"] == 40 and cr["unseen_ci95_upper"] > 0


# ------------------------------------------------------------------------------------------------ geometry maths
def test_transition_and_superelevation_formulas():
    req, l1, l2, c = transition_required(100, 360)
    assert c == 0.5 and l1 == pytest.approx(0.0215 * 100 ** 3 / (0.5 * 360)) and l2 == pytest.approx(2.7 * 100 ** 2 / 360)
    assert req == pytest.approx(max(l1, l2))
    assert superelevation_required(100, 300) == (7.0, 7.0)  # below the desirable minimum radius: 7 % cap
    assert superelevation_required(100, 600) == (5.0, 5.0)  # at or above it: 5 % cap (IRC:SP:84 cl. 2.9.3)
    assert superelevation_required(80, 2000)[0] == pytest.approx(80 ** 2 / (225 * 2000) * 100)


def test_vertical_curve_checks():
    p = Project(project_id="t", name="t")
    p.vertical_curves = [
        VerticalCurveRecord(pvi_m=1000, a_pct=2.0, ctype="crest", k=60.0, length_m=120.0, design_speed_kmph=100, sight="SSD", source=_src()),
        VerticalCurveRecord(pvi_m=2000, a_pct=2.0, ctype="sag", k=50.0, length_m=140.0, design_speed_kmph=100, sight="HSD", source=_src()),
        VerticalCurveRecord(pvi_m=3000, a_pct=1.0, ctype="sag", k=45.0, length_m=45.0, design_speed_kmph=100, sight="HSD", source=_src()),
        VerticalCurveRecord(pvi_m=4000, a_pct=2.0, ctype="crest", k=100.0, length_m=200.0, design_speed_kmph=100, sight="ISD", source=_src()),
    ]
    p.k_table = [KValueRow(speed_kmph=100, ssd=60.0, isd=135, osd=426.7, hsd=41.5, source=_src())]
    p.curves = [CurveRecord(curve_id="C1", radius_m=360, design_speed_kmph=100, transition_m=60, superelevation_pct=7, role="alignment", source=_src())]
    fs = {(f.rule_id, f.location): f for f in GeometryMathCheck().run(p)}
    assert ("TS-VCURVE-K", "vc@1000") in fs and fs[("TS-VCURVE-K", "vc@1000")].severity == "MAJOR"
    assert ("TS-VCURVE-LEN", "vc@2000") in fs
    assert ("TS-VCURVE-MINLEN", "vc@3000") in fs
    assert fs[("TS-VCURVE-K", "vc@4000")].severity == "MINOR"  # meets SSD, not the ISD it claims
    assert ("TS-KTABLE", "ktable:100:ssd") in fs
    assert ("TS-TRANSITION", "C1") in fs  # 60 m < 119.4 m
