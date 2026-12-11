"""Synthetic technical-schedule volume for a generated DPR pack (structures, geometry, drawings).

Adds to a pack written by synth/generate.py:
  schedule_b.pdf                  Schedule B: design speed, clearance requirements, structure lists, TCS schedule
  dpr_volume3_design_report.pdf   DPR Volume III design report: structure summary + lists, horizontal curves, gradients
  plan_profile_drawings.pdf       A3 landscape plan & profile sheets (5 km each) with structure and curve labels
  gad_drawings.pdf                one general arrangement drawing per underpass / bridge
  structure_estimate.xlsx         structure-wise cost estimate ('Structures' sheet)

The 'truth' corridor is generated first; injected anomalies then alter ONE document's view of it and are labelled
with (rule_id, location) pairs for the benchmark. EVERYTHING HERE IS SYNTHETIC.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from pathlib import Path

from openpyxl import Workbook
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.pdfgen import canvas

SYN_BANNER = "SYNTHETIC DEMONSTRATION DATA - NOT A REAL PROJECT"

TECH_PROFILES: dict[str, dict[str, int]] = {
    "clean": {},
    "moderate": {"missing_drawing": 1, "missing_gad": 1, "chainage": 1, "span": 1, "clearance_min": 1,
                 "missing_schedule": 1, "curve_radius": 1, "gradient": 1, "tcs_gap": 1, "count": 1, "missing_estimate": 1,
                 "table_total": 1, "tcs_ref": 1, "speed_stretch": 1, "type": 1,
                 "schedule_span": 1, "chainage_shift": 1, "transition": 1, "vcurve_k": 1},
    "heavy": {"missing_drawing": 2, "missing_gad": 1, "chainage": 2, "span": 2, "clearance_min": 1, "clearance_mismatch": 1,
              "missing_schedule": 1, "curve_radius": 1, "curve_mismatch": 1, "curve_speed": 1, "gradient": 2,
              "tcs_overlap": 1, "count": 1, "missing_estimate": 1, "missing_report": 1,
              "table_total": 1, "length_exceeds": 1, "tcs_ref": 1, "speed_stretch": 1, "type": 1,
              "schedule_span": 1, "schedule_chainage": 1, "chainage_shift": 1, "transition": 1, "superelev": 1,
              "vcurve_k": 1, "vcurve_len": 1, "ktable": 1},
}

NAMES = {"vup": "Vehicular Underpass", "lvup": "Light Vehicular Underpass", "svup": "Small Vehicular Underpass",
         "pup": "Pedestrian Underpass", "minor_bridge": "Minor Bridge", "major_bridge": "Major Bridge",
         "box_culvert": "Box Culvert", "pipe_culvert": "Pipe Culvert"}
SHORT = {"vup": "VUP", "lvup": "LVUP", "svup": "SVUP", "pup": "PUP", "minor_bridge": "Minor Bridge",
         "major_bridge": "Major Bridge", "box_culvert": "Box Culvert", "pipe_culvert": "Pipe Culvert"}
CLEARANCE_REQ = {"vup": 5.5, "lvup": 4.0, "svup": 4.0, "pup": 3.0}  # as stated in the synthetic Schedule B
GAD_TYPES = {"vup", "lvup", "svup", "pup", "minor_bridge", "major_bridge"}
LIST_ORDER = ["major_bridge", "minor_bridge", "vup", "lvup", "svup", "pup", "box_culvert", "pipe_culvert"]


def plural(stype: str) -> str:
    n = NAMES[stype]
    return n + ("es" if n.endswith("s") else "s")


def ch(m: float) -> str:
    km, rem = divmod(int(round(m)), 1000)
    return f"{km}+{rem:03d}"


@dataclass
class Struct:
    sid: str
    stype: str
    ch: float
    span: str  # display, e.g. "1 x 20.0"
    vc: float | None
    length: float


@dataclass
class Curve:
    cid: str
    ch: float
    radius: float
    speed: int
    e: float
    ls: float | None = None  # transition length (report only)


@dataclass
class VCurve:
    pvi: float
    gin: float
    gout: float
    ctype: str
    k: float
    length: float
    sight: str
    speed: int = 100


K_CODE = {100: {"SSD": 73.6, "ISD": 135.0, "OSD": 426.7, "HSD": 41.5}, 80: {"SSD": 38.4, "ISD": 70.4, "OSD": 230.1, "HSD": 27.9}}


def transition_req(v: float, r: float) -> float:
    c = min(0.8, max(0.5, 80 / (75 + v)))
    return max(0.0215 * v ** 3 / (c * r), 2.7 * v ** 2 / r)


def _span_display(stype: str, r: random.Random) -> tuple[str, float]:
    if stype == "vup":
        return "1 x 20.0", 20.0
    if stype == "lvup":
        return "1 x 12.0", 12.0
    if stype == "svup":
        return "1 x 7.0", 7.0
    if stype == "pup":
        return "1 x 6.0", 6.0
    if stype == "minor_bridge":
        n, s = r.choice([(1, 15.0), (2, 10.0), (3, 12.0), (2, 15.0)])
        return f"{n} x {s:.1f}", n * s
    if stype == "major_bridge":
        n, s = r.choice([(5, 30.0), (6, 30.0), (4, 40.0)])
        return f"{n} x {s:.1f}", n * s
    if stype == "box_culvert":
        n, s = r.choice([(1, 2.0), (1, 3.0), (2, 3.0)])
        return f"{n} x {s:.1f} x {s:.1f}", n * s
    n = r.choice([1, 2])
    return f"{n} x 1.2", 1.2 * n


def build_truth(r: random.Random, length_km: float) -> tuple[list[Struct], list[Curve], list[tuple[float, float, float]]]:
    L = length_km * 1000
    counts = {"major_bridge": 2, "minor_bridge": 5, "vup": 4, "lvup": 3, "svup": 2, "pup": 2, "box_culvert": 14,
              "pipe_culvert": 8}
    taken: list[float] = []
    out: list[Struct] = []
    for stype, n in counts.items():
        for _ in range(n):
            for _try in range(500):
                c = round(r.uniform(600, L - 600) / 5) * 5
                if all(abs(c - t) >= 450 for t in taken):
                    break
            taken.append(c)
            span, ln = _span_display(stype, r)
            vc = CLEARANCE_REQ.get(stype)
            if vc is not None:
                vc = round(vc + r.choice([0.0, 0.0, 0.1, 0.2]), 2)
            out.append(Struct("", stype, float(c), span, vc, ln))
    out.sort(key=lambda s: s.ch)
    for i, s in enumerate(out, 1):
        s.sid = f"S{i:02d}"
    curves = []
    cps = sorted(round(r.uniform(1500, L - 1500) / 10) * 10 for _ in range(10))
    cps = [c for i, c in enumerate(cps) if i == 0 or c - cps[i - 1] > 1500] or cps[:1]
    for i, c in enumerate(cps, 1):
        rad = float(r.choice([450, 500, 600, 750, 900, 1200, 1500]))
        e = round(min(7.0, max(2.5, 100 ** 2 / (127 * rad) * 100 * 0.55)), 1)
        curves.append(Curve(f"HIP-{i}", float(c), rad, 100, e))
    grads, pos = [], 0.0
    while pos < L - 1:
        nxt = min(L, pos + r.choice([1500, 2000, 2500, 3000]))
        grads.append((pos, nxt, round(r.choice([-1, 1]) * r.uniform(0.3, 2.2), 2)))
        pos = nxt
    return out, curves, grads


@dataclass
class Views:
    """What each document shows (copies of the truth, then mutated by anomalies)."""
    schedule: list[Struct]
    report: list[Struct]
    drawing: list[Struct]
    gad: list[Struct]
    estimate: list[Struct]
    report_curves: list[Curve]
    drawing_curves: list[Curve]
    grads: list[tuple[float, float, float]]
    tcs: list[tuple[float, float, str]]
    count_override: dict
    drains: list = None  # [a, b, lhs, rhs, total, tcs]
    speed_b: list = None  # [(a, b)] restricted-speed stretches in Schedule B
    speed_d: list = None  # [(a, b)] in Schedule D
    est_type: dict = None  # sid -> type written in the estimate
    vcurves: list = None  # [VCurve] in the report
    ktable: dict = None  # speed -> {SSD, ISD, OSD, HSD} as printed in the report


ROLE_OF = {"report": "report", "drawing": "plan_profile", "gad": "gad", "estimate": "estimate", "schedule": "schedule"}


def loc(s: Struct) -> str:
    return f"{s.stype}@{int(round(s.ch))}"


def build(p, counts: dict[str, int], label) -> Views:
    r = random.Random(f"{p.seed}:{p.profile}:technical")
    truth, curves, grads = build_truth(r, p.length_km)
    cp = lambda xs: [replace(x) for x in xs]  # noqa: E731
    tcs = [(ty["from"], ty["to"], ty["name"]) for ty in p.types]
    v = Views(cp(truth), cp(truth), cp(truth), [replace(s) for s in truth if s.stype in GAD_TYPES], cp(truth),
              cp(curves), cp(curves), list(grads), list(tcs), {})
    used: set[str] = set()

    def pick(types: set[str] | None = None) -> Struct:
        pool = [s for s in truth if s.sid not in used and (types is None or s.stype in types)]
        s = r.choice(pool)
        used.add(s.sid)
        return s

    def find(view: list[Struct], s: Struct) -> Struct:
        return next(x for x in view if x.sid == s.sid)

    for _ in range(counts.get("missing_drawing", 0)):
        s = pick()
        v.drawing = [x for x in v.drawing if x.sid != s.sid]
        label("ts_missing_drawing", [("TS-STRUCT-MISSING", loc(s) + ":plan_profile")], None,
              f"{SHORT[s.stype]} at {ch(s.ch)} listed in Schedule B but not shown on the plan & profile")
    for _ in range(counts.get("missing_gad", 0)):
        s = pick(GAD_TYPES)
        v.gad = [x for x in v.gad if x.sid != s.sid]
        label("ts_missing_gad", [("TS-STRUCT-MISSING", loc(s) + ":gad")], None, f"no GAD for {SHORT[s.stype]} at {ch(s.ch)}")
    for _ in range(counts.get("missing_estimate", 0)):
        s = pick()
        v.estimate = [x for x in v.estimate if x.sid != s.sid]
        label("ts_missing_estimate", [("TS-STRUCT-MISSING", loc(s) + ":estimate")], None,
              f"{SHORT[s.stype]} at {ch(s.ch)} not in the structure estimate")
    for _ in range(counts.get("missing_report", 0)):
        s = pick()
        v.report = [x for x in v.report if x.sid != s.sid]
        label("ts_missing_report", [("TS-STRUCT-MISSING", loc(s) + ":report")], None,
              f"{SHORT[s.stype]} at {ch(s.ch)} missing from the DPR structure list")
    for _ in range(counts.get("missing_schedule", 0)):
        s = pick({"box_culvert", "pipe_culvert", "minor_bridge"})
        v.schedule = [x for x in v.schedule if x.sid != s.sid]
        label("ts_missing_schedule", [("TS-STRUCT-MISSING", loc(s) + ":schedule")], None,
              f"{SHORT[s.stype]} at {ch(s.ch)} in report, drawings and estimate but not in Schedule B")
    for _ in range(counts.get("chainage", 0)):
        s = pick()
        delta = r.choice([-1, 1]) * r.choice([25, 30, 40, 50])
        target = r.choice(["report", "drawing"] + (["gad"] if s.stype in GAD_TYPES else []))
        view = {"report": v.report, "drawing": v.drawing, "gad": v.gad}[target]
        find(view, s).ch = s.ch + delta
        label("ts_chainage", [("TS-STRUCT-CHAINAGE", loc(s))], None,
              f"{SHORT[s.stype]} at {ch(s.ch)} shown at {ch(s.ch + delta)} in the {target}",
              truth={"attr": "chainage", "wrong_role": ROLE_OF[target]})
    for _ in range(counts.get("span", 0)):
        s = pick({"minor_bridge", "major_bridge", "vup", "lvup", "box_culvert"})
        n, rest = s.span.split(" x ", 1)
        bad = f"{int(n) + 1} x {rest}" if s.stype != "vup" else "1 x 16.0"
        target = r.choice(["report", "gad"] if s.stype in GAD_TYPES else ["report", "estimate"])
        view = {"report": v.report, "gad": v.gad, "estimate": v.estimate}[target]
        find(view, s).span = bad
        label("ts_span", [("TS-STRUCT-SPAN", loc(s))], None, f"span {s.span} in Schedule B vs {bad} in the {target}",
              truth={"attr": "span", "wrong_role": ROLE_OF[target]})
    for _ in range(counts.get("clearance_min", 0)):
        s = pick({"vup", "lvup", "svup"})
        bad = round(CLEARANCE_REQ[s.stype] - r.choice([0.3, 0.5, 0.7]), 2)
        for view in (v.schedule, v.report, v.gad, v.drawing, v.estimate):
            if any(x.sid == s.sid for x in view):
                find(view, s).vc = bad
        label("ts_clearance_min", [("TS-CLEARANCE-MIN", loc(s))], None,
              f"vertical clearance {bad} m below the {CLEARANCE_REQ[s.stype]} m requirement")
    for _ in range(counts.get("clearance_mismatch", 0)):
        s = pick({"vup", "lvup", "svup", "pup"})
        find(v.gad, s).vc = round((s.vc or 0) + 0.5, 2)
        label("ts_clearance_mismatch", [("TS-STRUCT-CLEARANCE", loc(s))], None, "GAD clearance differs from Schedule B",
              truth={"attr": "clearance", "wrong_role": "gad"})
    for _ in range(counts.get("curve_radius", 0)):
        c = r.choice([c for c in curves if c.cid not in used])
        used.add(c.cid)
        bad = float(r.choice([250, 280, 300, 320]))
        for view in (v.report_curves, v.drawing_curves):
            x = next(x for x in view if x.cid == c.cid)
            x.radius, x.e = bad, 7.0
        label("ts_curve_radius", [("TS-CURVE-RADIUS", c.cid)], None, f"{c.cid} radius {bad:g} m below minimum for 100 km/h")
    for _ in range(counts.get("curve_mismatch", 0)):
        c = r.choice([c for c in curves if c.cid not in used])
        used.add(c.cid)
        next(x for x in v.drawing_curves if x.cid == c.cid).radius = c.radius + 150
        label("ts_curve_mismatch", [("TS-CURVE-MISMATCH", c.cid)], None, f"{c.cid} radius differs between report and drawing")
    for _ in range(counts.get("curve_speed", 0)):
        c = r.choice([c for c in curves if c.cid not in used])
        used.add(c.cid)
        next(x for x in v.report_curves if x.cid == c.cid).speed = 80
        label("ts_curve_speed", [("TS-CURVE-SPEED", c.cid)], None, f"{c.cid} designed for 80 km/h against 100 km/h")
    gi = r.sample(range(len(v.grads)), min(len(v.grads), counts.get("gradient", 0)))
    for i in gi:
        a, b, g = v.grads[i]
        bad = round(math.copysign(r.uniform(3.5, 4.2), g), 2)
        v.grads[i] = (a, b, bad)
        label("ts_gradient", [("TS-GRADIENT", f"{int(a)}-{int(b)}")], None, f"gradient {bad} % exceeds the limiting gradient")
    if counts.get("tcs_gap") and len(v.tcs) >= 2:
        a, b, t = v.tcs[1]
        gap = r.choice([200, 300, 500])
        v.tcs[1] = (a + gap, b, t)
        label("ts_tcs_gap", [("TS-TCS-COVERAGE", f"gap:{int(round(a))}")], None, f"TCS not specified for {gap} m after {ch(a)}")
    if counts.get("tcs_overlap") and len(v.tcs) >= 2:
        a, b, t = v.tcs[0]
        v.tcs[0] = (a, b + 400, t)
        label("ts_tcs_overlap", [("TS-TCS-COVERAGE", f"overlap:{int(round(v.tcs[1][0]))}")], None, "two TCS types overlap")
    # linear-item table (lined drains) and restricted-speed stretches, placed away from curves
    L = p.length_km * 1000
    tcs_at = lambda m: next((t for a, b, t in v.tcs if a <= m < b), v.tcs[-1][2])  # noqa: E731
    pos, drains = 800.0, []
    while len(drains) < 6 and pos < L - 1500:
        a = round((pos + r.uniform(200, 2500)) / 10) * 10
        b = a + round(r.uniform(150, 900) / 10) * 10
        if b >= L - 500 or any(ta < a < tb < b for ta, tb, _ in v.tcs) or any(ta < b < tb and a < ta for ta, tb, _ in v.tcs):
            pos = b
            continue
        drains.append([a, b, b - a, b - a, 2 * (b - a), tcs_at(a)])
        pos = b
    v.drains = drains
    curve_ch = [c.ch for c in curves]
    spans_ok = [m for m in range(2000, int(L) - 2000, 1500) if all(abs(m - c) > 1500 for c in curve_ch)]
    picks = r.sample(spans_ok, min(4, len(spans_ok))) if len(spans_ok) >= 4 else spans_ok
    stretches = sorted((float(m), float(m + 400)) for m in picks)
    v.speed_b, v.speed_d = stretches[:3], list(stretches[:3])
    v.est_type = {}
    if counts.get("table_total") and drains:
        d0 = drains[0]
        d0[4] = d0[4] - r.choice([100, 150, 200])
        label("ts_table_total", [("TS-TABLE-ARITH", f"row:{int(d0[0])}-{int(d0[1])}:total")], None, "row total is not LHS + RHS")
    if counts.get("length_exceeds") and len(drains) > 1:
        d1 = drains[1]
        d1[2] = d1[2] + r.choice([100, 200])
        d1[4] = d1[2] + d1[3]
        label("ts_length_exceeds", [("TS-TABLE-ARITH", f"row:{int(d1[0])}-{int(d1[1])}:len")], None, "side length longer than the stretch")
    if counts.get("tcs_ref") and len(drains) > 2:
        d2 = drains[2]
        others = sorted({t for _, _, t in v.tcs} - {d2[5]})
        if others:
            d2[5] = others[0]
            label("ts_tcs_ref", [("TS-TCS-REF", f"tcsref:{int(d2[0])}-{int(d2[1])}")], None, "drain table quotes the wrong TCS")
    if counts.get("speed_stretch") and len(stretches) >= 4:
        v.speed_b.append(stretches[3])
        a, b = stretches[3]
        label("ts_speed_stretch", [("TS-SPEED-STRETCH", f"{int(a)}-{int(b)}")], None, "Schedule B restricted stretch not in Schedule D")
    if counts.get("type"):
        s = pick({"box_culvert", "pipe_culvert"})
        new = "pipe_culvert" if s.stype == "box_culvert" else "box_culvert"
        v.est_type[s.sid] = new
        label("ts_type", [("TS-STRUCT-TYPE", f"{new}@{int(round(s.ch))}")], None, f"estimate calls the {s.stype} at {ch(s.ch)} a {new}")
    if counts.get("count"):
        st = r.choice(["box_culvert", "pipe_culvert", "minor_bridge"])
        n = sum(1 for s in v.schedule if s.stype == st)
        v.count_override[st] = n + r.choice([-1, 1])
        label("ts_count", [("TS-STRUCT-COUNT", st)], None, f"summary count of {st} differs from the listed structures")
    _geometry_and_inference(p, v, truth, counts, label, used, find)
    return v


def _geometry_and_inference(p, v: Views, truth: list[Struct], counts: dict[str, int], label, used: set, find) -> None:
    """Transition lengths, vertical curves and the K table (report), and the anomalies that exercise truth discovery
    (Schedule B itself wrong) and sequence alignment (a stretch of drawings on a shifted chainage). A separate random
    stream keeps every earlier anomaly identical to previous versions of the generator."""
    r = random.Random(f"{p.seed}:{p.profile}:inference")

    def pick(types: set[str] | None = None) -> Struct:
        pool = [s for s in truth if s.sid not in used and (types is None or s.stype in types)]
        s = r.choice(pool)
        used.add(s.sid)
        return s
    # --- horizontal: transitions for every report curve
    for c in v.report_curves:
        c.ls = 5 * math.ceil(1.1 * transition_req(c.speed, c.radius) / 5)
    free = [c for c in v.report_curves if c.cid not in used]
    if counts.get("transition") and free:
        c = r.choice(free)
        used.add(c.cid)
        c.ls = 5 * math.floor(0.6 * transition_req(c.speed, c.radius) / 5)
        label("ts_transition", [("TS-TRANSITION", c.cid)], None, f"{c.cid} transition {c.ls:g} m, below the minimum")
    free = [c for c in v.report_curves if c.cid not in used and c.radius >= 400]
    if counts.get("superelev") and free:
        c = r.choice(free)
        used.add(c.cid)
        c.e = 2.8 if c.radius < 1200 else 2.6
        req = min(c.speed ** 2 / (225 * c.radius) * 100, 7.0 if c.radius < 400 else 5.0)
        if req > 2.5 + 0.3 + 0.3:
            for d in v.drawing_curves:
                if d.cid == c.cid:
                    d.e = c.e
            label("ts_superelev", [("TS-SUPERELEV-REQ", c.cid)], None, f"{c.cid} superelevation {c.e} % below the required {req:.1f} %")
        else:
            c.e = round(min(7.0, max(2.5, 100 ** 2 / (127 * c.radius) * 100 * 0.55)), 1)
    # --- vertical curves at every change of grade
    v.ktable = {sp: dict(vals) for sp, vals in K_CODE.items()}
    vcs = []
    for (a0, b0, g0), (a1, b1, g1) in zip(v.grads, v.grads[1:]):
        A = abs(g1 - g0)
        if A < 0.01:
            continue  # no change of grade: no vertical curve
        ctype = "Crest" if g0 > g1 else "Sag"
        sight = r.choice(["SSD", "ISD"]) if ctype == "Crest" else "HSD"
        k = round(K_CODE[100][sight] * r.uniform(1.05, 1.8), 1)
        length = k * A
        if length < 60:
            length, k = 60.0, round(60.0 / A, 3)
        vcs.append(VCurve(b0, g0, g1, ctype, k, round(k * A, 3), sight))
    v.vcurves = vcs
    if counts.get("vcurve_k"):
        crest = sorted((x for x in vcs if x.ctype == "Crest"), key=lambda x: -abs(x.gout - x.gin))
        if crest:
            x = crest[0]
            x.k = round(0.75 * K_CODE[100][x.sight], 1)
            x.length = round(x.k * abs(x.gout - x.gin), 3)
            m = [("TS-VCURVE-K", f"vc@{int(round(x.pvi))}")] + ([("TS-VCURVE-MINLEN", f"vc@{int(round(x.pvi))}")] if x.length < 60 else [])
            label("ts_vcurve_k", m, None, f"crest curve at {ch(x.pvi)} with K {x.k} below the {x.sight} minimum")
    if counts.get("vcurve_len"):
        pool = [x for x in vcs if f"{x.pvi}" not in used and x.k >= K_CODE[100][x.sight]]
        if pool:
            x = r.choice(pool)
            used.add(f"{x.pvi}")
            x.length = round(x.k * abs(x.gout - x.gin) * 1.25 + 10, 3)
            label("ts_vcurve_len", [("TS-VCURVE-LEN", f"vc@{int(round(x.pvi))}")], None, f"curve length at {ch(x.pvi)} is not K × A")
    if counts.get("ktable"):
        v.ktable[100]["SSD"] = 60.0
        label("ts_ktable", [("TS-KTABLE", "ktable:100:ssd")], None, "K table gives 60 for SSD at 100 km/h (code 73.6)")
    # --- truth discovery: Schedule B itself carries the error, every other document is right
    if counts.get("schedule_span"):
        s = pick({"minor_bridge", "major_bridge", "lvup", "box_culvert"})
        n, rest = s.span.split(" x ", 1)
        bad = f"{int(n) + 1} x {rest}"
        find(v.schedule, s).span = bad
        label("ts_schedule_span", [("TS-STRUCT-SPAN", loc(s))], None, f"Schedule B gives {bad} for the {s.span} {SHORT[s.stype]} at {ch(s.ch)}",
              truth={"attr": "span", "wrong_role": "schedule"})
    if counts.get("schedule_chainage"):
        s = pick({"box_culvert", "pipe_culvert", "minor_bridge"})
        delta = r.choice([-1, 1]) * r.choice([25, 30, 40])
        find(v.schedule, s).ch = s.ch + delta
        label("ts_schedule_chainage", [("TS-STRUCT-CHAINAGE", f"{s.stype}@{int(round(s.ch + delta))}")], None,
              f"Schedule B places the {SHORT[s.stype]} at {ch(s.ch + delta)}; it is at {ch(s.ch)} in every other document",
              truth={"attr": "chainage", "wrong_role": "schedule"})
    # --- sequence alignment: a 10 km stretch of plan & profile labels on a shifted chainage system
    if counts.get("chainage_shift"):
        L = p.length_km * 1000
        best = None
        for k in range(1, int(L // 5000) - 1):
            a, b = k * 5000.0, (k + 2) * 5000.0
            n = sum(1 for x in v.drawing if a <= x.ch < b)
            if best is None or n > best[2]:
                best = (a, b, n)
        if best and best[2] >= 5:
            a, b, n = best
            delta = r.choice([150, -180, 200, 240])
            for x in v.drawing:
                if a <= x.ch < b:
                    x.ch = x.ch + delta
            label("ts_chainage_shift", [("TS-CHAINAGE-SHIFT", f"shift:plan_profile:{delta}")], None,
                  f"plan & profile labels from {ch(a)} to {ch(b)} ({n} structures) carry a {delta:+d} m chainage offset",
                  truth={"kind": "shift", "role": "plan_profile", "offset": delta, "n": n})


# --------------------------------------------------------------------------------------------- PDF helpers
class Doc:
    def __init__(self, path: Path, size=A4):
        self.c = canvas.Canvas(str(path), pagesize=size, invariant=1, pageCompression=1)
        self.w, self.h = size
        self.y = 0.0
        self.new_page()

    def new_page(self, title: str | None = None):
        if self.y:
            self.c.showPage()
        self.c.setFont("Helvetica", 7)
        self.c.drawString(40, self.h - 25, SYN_BANNER)
        self.y = self.h - 55
        if title:
            self.heading(title, 13)

    def heading(self, text: str, size: int = 11):
        self.need(40)
        self.c.setFont("Helvetica-Bold", size)
        self.c.drawString(40, self.y, text)
        self.y -= size + 10

    def para(self, text: str):
        self.need(16)
        self.c.setFont("Helvetica", 9)
        self.c.drawString(40, self.y, text)
        self.y -= 14

    def need(self, dy: float):
        if self.y - dy < 50:
            self.c.showPage()
            self.c.setFont("Helvetica", 7)
            self.c.drawString(40, self.h - 25, SYN_BANNER)
            self.y = self.h - 55

    def table(self, cols: list[tuple[str, float]], rows: list[list[str]]):
        x0 = 40
        xs = []
        x = x0
        for _, wdt in cols:
            xs.append(x)
            x += wdt
        def row(vals, bold=False):
            self.need(16)
            self.c.setFont("Helvetica-Bold" if bold else "Helvetica", 8)
            for xv, v in zip(xs, vals):
                self.c.drawString(xv + 3, self.y, str(v))
            self.c.setLineWidth(0.3)
            self.c.line(x0, self.y - 4, x, self.y - 4)
            self.y -= 15
        row([c for c, _ in cols], bold=True)
        for rv in rows:
            row(rv)
        self.y -= 8

    def save(self):
        self.c.save()


def _struct_rows(view: list[Struct], stype: str, with_vc: bool) -> list[list[str]]:
    out = []
    for i, s in enumerate(sorted((x for x in view if x.stype == stype), key=lambda x: x.ch), 1):
        row = [str(i), ch(s.ch), s.span, f"{s.length:.1f}"]
        if with_vc:
            row.append(f"{s.vc:.2f}" if s.vc is not None else "-")
        row.append("New construction")
        out.append(row)
    return out


def write_schedule(p, v: Views, path: Path) -> None:
    d = Doc(path)
    d.heading("SCHEDULE - B", 15)
    d.para("DEVELOPMENT OF THE PROJECT HIGHWAY (synthetic contract schedule)")
    d.para(p.name)
    d.heading("1. Design standards")
    d.table([("Parameter", 230), ("Requirement", 200)], [
        ["Design Speed (plain / rolling terrain)", "100 km/h"], ["Terrain", "Plain / rolling"],
        ["Number of lanes", "4-lane divided"], ["Maximum superelevation", "7.0 %"]])
    d.heading("2. Minimum vertical clearance at underpasses")
    d.table([("Type of underpass", 230), ("Minimum vertical clearance (m)", 200)],
            [[SHORT[t], f"{CLEARANCE_REQ[t]:.2f}"] for t in ("vup", "lvup", "svup", "pup")])
    d.heading("3. Structures")
    for stype in LIST_ORDER:
        with_vc = stype in CLEARANCE_REQ
        d.heading(f"Table 3.{LIST_ORDER.index(stype) + 1}: List of {plural(stype)}", 10)
        cols = [("S.No", 40), ("Design Chainage (km)", 110), ("Span Arrangement (m)", 120), ("Total Length (m)", 90)]
        if with_vc:
            cols.append(("Vertical Clearance (m)", 110))
        cols.append(("Remarks", 90))
        d.table(cols, _struct_rows(v.schedule, stype, with_vc))
    d.heading("4. Typical cross-section schedule")
    d.table([("From (km)", 90), ("To (km)", 90), ("TCS type", 80), ("Description", 200)],
            [[f"Km {ch(a)}", f"Km {ch(b)}", t, "4-lane divided"] for a, b, t in v.tcs])
    d.heading("5. Lined drains")
    d.table([("Sr.", 30), ("From", 70), ("To", 70), ("LHS (m)", 60), ("RHS (m)", 60), ("Total Length (m)", 90), ("TCS", 60)],
            [[str(i), ch(a), ch(b), f"{l:g}", f"{rr:g}", f"{tot:g}", tc] for i, (a, b, l, rr, tot, tc) in enumerate(v.drains or [], 1)]
            + [["Total Length (m)", "", "", "", "", f"{sum(x[4] for x in v.drains or []):g}", ""]])
    d.heading("6. Improvement of the existing road geometrics")
    d.table([("Sr.", 30), ("From", 70), ("To", 70), ("Type of deficiency", 110), ("Remarks", 230)],
            [[f"{i:02d}", ch(a), ch(b), "Sharp Curve", "design speed of at least 80 kmph"] for i, (a, b) in enumerate(v.speed_b or [], 1)])
    d.save()


def write_schedule_d(p, v: Views, path: Path) -> None:
    d = Doc(path)
    d.heading("SCHEDULE - D", 15)
    d.para("Design Speed: sections where there is a deviation in design speed (synthetic)")
    d.table([("Sr.", 30), ("From (km)", 80), ("To (km)", 80), ("Length (m)", 80), ("Design Speed", 90)],
            [[str(i), ch(a), ch(b), f"{b - a:g}", "80 km/h"] for i, (a, b) in enumerate(v.speed_d or [], 1)])
    d.save()


def write_report(p, v: Views, path: Path) -> None:
    d = Doc(path)
    d.heading("DETAILED PROJECT REPORT - VOLUME III: DESIGN REPORT", 13)
    d.para(p.name)
    d.heading("1. Summary of structures")
    for stype in LIST_ORDER:
        n = v.count_override.get(stype, sum(1 for s in v.schedule if s.stype == stype))
        d.para(f"{plural(stype)} = {n} Nos")
    d.heading("2. Structures proposed")
    for stype in LIST_ORDER:
        with_vc = stype in CLEARANCE_REQ
        d.heading(f"Table 2.{LIST_ORDER.index(stype) + 1}: {plural(stype)}", 10)
        cols = [("Sl.", 40), ("Chainage", 110), ("Span (m)", 120), ("Length (m)", 90)]
        if with_vc:
            cols.append(("Vertical Clearance (m)", 110))
        cols.append(("Proposal", 90))
        d.table(cols, _struct_rows(v.report, stype, with_vc))
    d.new_page("3. GEOMETRIC DESIGN")
    d.heading("Table 3.1: Horizontal curves", 10)
    d.table([("Curve", 50), ("Chainage", 70), ("Radius (m)", 65), ("Design Speed (km/h)", 95), ("Superelevation (%)", 90),
             ("Transition Length (m)", 105)],
            [[c.cid, ch(c.ch), f"{c.radius:.0f}", str(c.speed), f"{c.e:.1f}", f"{c.ls:g}" if c.ls else "-"] for c in v.report_curves])
    d.heading("Table 3.2: Vertical gradients", 10)
    d.table([("From", 90), ("To", 90), ("Gradient (%)", 90)], [[ch(a), ch(b), f"{g:+.2f}"] for a, b, g in v.grads])
    if v.vcurves:
        d.heading("Table 3.3: Vertical curves", 10)
        d.table([("PVI Chainage", 72), ("Grade In (%)", 68), ("Grade Out (%)", 75), ("A (%)", 42), ("Type", 46), ("K Value", 56),
                 ("Sight", 46), ("Length (m)", 64)],
                [[ch(x.pvi), f"{x.gin:+.2f}", f"{x.gout:+.2f}", f"{abs(x.gout - x.gin):.2f}", x.ctype, f"{x.k:g}", x.sight,
                  f"{x.length:.3f}"] for x in v.vcurves])
    if v.ktable:
        d.heading("Table 3.4: Minimum K values adopted (IRC:SP:23)", 10)
        d.table([("Design Speed (km/h)", 100), ("Summit: SSD", 80), ("Summit: ISD", 80), ("Summit: OSD", 80),
                 ("Valley: HSD", 80)],
                [[str(sp), f"{k['SSD']:g}", f"{k['ISD']:g}", f"{k['OSD']:g}", f"{k['HSD']:g}"] for sp, k in sorted(v.ktable.items())])
    d.save()


def write_plan_profile(p, v: Views, path: Path) -> None:
    size = landscape(A3)
    c = canvas.Canvas(str(path), pagesize=size, invariant=1, pageCompression=1)
    W, H = size
    L = p.length_km * 1000
    sheet_len = 5000.0
    n_sheets = int(math.ceil(L / sheet_len))
    for k in range(n_sheets):
        a, b = k * sheet_len, min(L, (k + 1) * sheet_len)
        c.setFont("Helvetica", 7)
        c.drawString(30, H - 20, SYN_BANNER)
        c.setLineWidth(1)
        c.rect(20, 20, W - 40, H - 40)
        x0, x1 = 60, W - 60

        def X(m):
            return x0 + (m - a) / sheet_len * (x1 - x0)
        # plan band
        c.setLineWidth(1.5)
        c.line(x0, 560, X(b), 560)
        c.setLineWidth(0.4)
        c.line(x0, 575, X(b), 575)
        c.line(x0, 545, X(b), 545)
        c.setFont("Helvetica", 6)
        for t in range(int(a), int(b) + 1, 500):
            c.line(X(t), 552, X(t), 568)
            c.drawString(X(t) - 10, 530, ch(t))
        levels = [740, 700, 660, 620]
        for i, s in enumerate(sorted((s for s in v.drawing if a <= s.ch < b), key=lambda s: s.ch)):
            y = levels[i % 4]
            c.setLineWidth(0.6)
            c.rect(X(s.ch) - 3, 555, 6, 10)
            c.line(X(s.ch), 565, X(s.ch), y - 4)
            c.setFont("Helvetica", 7)
            vc = f" VC {s.vc:.2f} m" if s.vc is not None else ""
            text = f"PROP. {SHORT[s.stype].upper()} ({s.span.replace(' ', '')} m){vc} CH {ch(s.ch)}"
            tx = min(X(s.ch) - 20, W - 40 - c.stringWidth(text, "Helvetica", 7))
            c.drawString(tx, y, text)
        for j, cv in enumerate(cv for cv in v.drawing_curves if a <= cv.ch < b):
            c.setFont("Helvetica-Oblique", 7)
            text = f"{cv.cid} R={cv.radius:.0f}m V={cv.speed}km/h e={cv.e:.1f}%"
            c.drawString(min(X(cv.ch) - 20, W - 40 - c.stringWidth(text, "Helvetica-Oblique", 7)), 500 - 22 * (j % 2), text)
        # profile band
        c.setLineWidth(0.8)
        c.line(x0, 300, X(b), 300)
        yv = 360.0
        for ga, gb, g in v.grads:
            sa, sb = max(ga, a), min(gb, b)
            if sb <= sa:
                continue
            y2 = yv + g * (sb - sa) / 200
            c.line(X(sa), yv, X(sb), y2)
            yv = y2
        # title block
        c.setLineWidth(1)
        c.rect(W - 360, 30, 330, 110)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(W - 350, 120, "PLAN & PROFILE")
        c.setFont("Helvetica", 8)
        c.drawString(W - 350, 100, f"FROM KM {ch(a)} TO KM {ch(b)}")
        c.drawString(W - 350, 80, f"DRG. NO. SYN-{p.seed}-PP-{k + 1:02d}   SHEET {k + 1} OF {n_sheets}")
        c.drawString(W - 350, 60, "SYNTHETIC CONSULTANTS (FICTIONAL)")
        c.showPage()
    c.save()


def write_gads(p, v: Views, path: Path) -> None:
    size = landscape(A4)
    c = canvas.Canvas(str(path), pagesize=size, invariant=1, pageCompression=1)
    W, H = size
    for i, s in enumerate(sorted(v.gad, key=lambda s: s.ch), 1):
        c.setFont("Helvetica", 7)
        c.drawString(30, H - 20, SYN_BANNER)
        c.rect(20, 20, W - 40, H - 40)
        # elevation sketch
        n = int(s.span.split(" x ")[0])
        x0, x1 = 120, W - 120
        c.setLineWidth(2)
        c.line(x0, 380, x1, 380)
        for j in range(n + 1):
            xx = x0 + j * (x1 - x0) / n
            c.rect(xx - 6, 260, 12, 120)
        c.setFont("Helvetica", 8)
        c.drawString(x0, 400, "ELEVATION")
        c.drawString(W / 2 - 70, 240, "SECTION AT CENTRE OF SPAN")
        # notes
        c.setFont("Helvetica", 9)
        c.drawString(40, 200, f"SPAN ARRANGEMENT : {s.span} m")
        if s.vc is not None:
            c.drawString(40, 180, f"VERTICAL CLEARANCE : {s.vc:.2f} m")
        c.drawString(40, 160, f"OVERALL LENGTH : {s.length:.1f} m")
        c.drawString(40, 140, "ALL DIMENSIONS ARE IN METRES UNLESS OTHERWISE NOTED")
        # title block
        c.rect(W - 330, 30, 300, 100)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(W - 320, 110, "GENERAL ARRANGEMENT DRAWING")
        c.setFont("Helvetica", 8)
        c.drawString(W - 320, 90, f"{NAMES[s.stype].upper()} AT KM {ch(s.ch)}")
        c.drawString(W - 320, 70, f"DRG. NO. SYN-{p.seed}-GAD-{i:02d}")
        c.drawString(W - 320, 50, "SYNTHETIC CONSULTANTS (FICTIONAL)")
        c.showPage()
    c.save()


def write_estimate(p, v: Views, path: Path, save_wb) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Structures"
    ws.append([SYN_BANNER])
    ws.append(["Structure-wise abstract of cost (synthetic)"])
    ws.append(["S.No", "Structure", "Design Chainage", "Span Arrangement (m)", "Total Length (m)", "Amount (Rs)"])
    rate = {"vup": 3.2e7, "lvup": 2.1e7, "svup": 1.5e7, "pup": 1.1e7, "minor_bridge": 1.6e6, "major_bridge": 1.9e6,
            "box_culvert": 4.5e5, "pipe_culvert": 2.5e5}
    for i, s in enumerate(sorted(v.estimate, key=lambda s: s.ch), 1):
        if (v.est_type or {}).get(s.sid):
            s = replace(s, stype=v.est_type[s.sid])
        amt = round(rate[s.stype] * (s.length if s.stype in ("minor_bridge", "major_bridge") else 1) / 1e3) * 1e3
        ws.append([i, NAMES[s.stype], f"Km {ch(s.ch)}", s.span, s.length, amt])
    save_wb(wb, path)


def add_technical(p, out: Path, save_wb) -> list[str]:
    counts = TECH_PROFILES.get(p.profile, {})
    v = build(p, counts, p.label)
    write_schedule(p, v, out / "schedule_b.pdf")
    write_report(p, v, out / "dpr_volume3_design_report.pdf")
    write_plan_profile(p, v, out / "plan_profile_drawings.pdf")
    write_gads(p, v, out / "gad_drawings.pdf")
    write_estimate(p, v, out / "structure_estimate.xlsx", save_wb)
    write_schedule_d(p, v, out / "schedule_d.pdf")
    return ["schedule_d.pdf", "schedule_b.pdf", "dpr_volume3_design_report.pdf", "plan_profile_drawings.pdf", "gad_drawings.pdf",
            "structure_estimate.xlsx"]
