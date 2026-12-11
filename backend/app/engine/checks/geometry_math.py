"""Highway geometry calculations: transition lengths, superelevation, vertical curves (NHAI Hackathon 8.0, area ii).

Each curve in the alignment / design report is recomputed from first principles and compared with what the
consultant states. All formulas and code values are in data/geometric_rules.json and flagged VERIFY.

TS-TRANSITION     Ls ≥ max(0.0215·V³ / (C·R), 2.7·V² / R),  C = 80 / (75 + V) bounded to [0.5, 0.8]
TS-SUPERELEV-REQ  e ≥ min(V² / (225·R), e_max) when that exceeds the camber
TS-VCURVE-K       K provided ≥ K required for the curve type and the sight distance it claims
                  (crest: SSD / ISD / OSD as stated, SSD if not stated; sag: headlight sight distance).
                  The requirement is the larger of the project's own K table and the code table.
TS-VCURVE-LEN     L = K · A  (A in %): the stated curve length must equal the stated K times the grade change
TS-VCURVE-MINLEN  L ≥ L_min(V) where the grade change exceeds the threshold that needs a vertical curve
TS-KTABLE         the project's K-value table is not below the code values
"""
from __future__ import annotations

from typing import Any

from app.engine.checks.base import make_finding
from app.engine.checks.technical import _obs, declared_design_speed, fch, geo_rules
from app.engine.models import Finding, Project

SIGHT_COL = {"SSD": "ssd", "ISD": "isd", "OSD": "osd", "HSD": "hsd"}
SIGHT_NAME = {"ssd": "stopping sight distance", "isd": "intermediate sight distance", "osd": "overtaking sight distance",
              "hsd": "headlight sight distance"}


def transition_required(v: float, r: float) -> tuple[float, float, float, float]:
    t = geo_rules()["transition"]
    c = min(t["c_max"], max(t["c_min"], 80.0 / (75.0 + v)))
    l1 = 0.0215 * v ** 3 / (c * r)
    l2 = t["k_plain"] * v ** 2 / r
    return max(l1, l2), l1, l2, c


def superelevation_required(v: float, r: float) -> tuple[float, float]:
    """(required e %, cap %). IRC:SP:84 cl. 2.9.3: 7 % below the desirable minimum radius, 5 % at or above it."""
    se = geo_rules()["superelevation_required"]
    cap = se["cap_below_desirable_pct"] if r < se["desirable_min_radius_m"] else se["cap_at_or_above_desirable_pct"]
    return min(v ** 2 / (225.0 * r) * 100.0, cap), cap


def _code_k(speed: float) -> dict[str, float] | None:
    return geo_rules()["vertical_curve"]["k_values"].get(str(int(round(speed))))


def k_required(project: Project, speed: float, col: str) -> tuple[float | None, str, Any]:
    """Larger of the project's K table and the code table; returns (K, basis text, source of the project row)."""
    vc = geo_rules()["vertical_curve"]
    code = (_code_k(speed) or {}).get(col)
    row = next((r for r in project.k_table if abs(r.speed_kmph - speed) < 0.5), None)
    proj = getattr(row, col) if row is not None else None
    if proj is not None and (code is None or proj >= code - 1e-9):
        return proj, f"project K-value table ({row.source.document}{' › ' + row.source.sheet if row.source.sheet else ''})", row.source
    if code is not None:
        return code, f"{vc['standard']} [{vc['status'].split(' ')[0]}]", None
    return None, "", None


class GeometryMathCheck:
    name = "Geometric design"

    def __init__(self, overrides: dict | None = None):
        self.ov = overrides or {}
        self.stats: dict[str, int] = {}

    def run(self, project: Project) -> list[Finding]:
        out: list[Finding] = []
        g = geo_rules()
        ds = declared_design_speed(project)
        proj_v = ds[0] if ds else None
        ev_h: dict[str, dict] = {}
        ev_v: list[dict] = []
        st = {"curves_checked": 0, "transitions_checked": 0, "superelevation_checked": 0, "vertical_curves_checked": 0,
              "k_table_rows_checked": 0}
        # ---------------------------------------------------------------- horizontal: transitions, superelevation
        t, se = g["transition"], g["superelevation_required"]
        seen: set[str] = set()
        for c in sorted((c for c in project.curves if c.role != "plan_profile"), key=lambda c: (c.chainage_m or 0, c.curve_id)):
            if c.curve_id in seen:
                continue
            seen.add(c.curve_id)
            v = c.design_speed_kmph or proj_v
            if not v:
                continue
            st["curves_checked"] += 1
            where = f"{fch(c.from_m)}–{fch(c.to_m)}" if c.from_m is not None else fch(c.chainage_m)
            e_req0, cap0 = superelevation_required(v, c.radius_m)
            ev_h[c.curve_id] = {"v": v, "ls_req": round(transition_required(v, c.radius_m)[0], 1), "e_req": round(e_req0, 2), "e_cap": cap0}
            if c.transition_m:
                st["transitions_checked"] += 1
                req, l1, l2, cc = transition_required(v, c.radius_m)
                if c.transition_m < req - max(t["tolerance_m"], t["tolerance_rel"] * req):
                    out.append(make_finding(
                        "TS-TRANSITION", severity="MAJOR" if c.transition_m < 0.75 * req else "MINOR",
                        title=f"{c.curve_id} ({where}): transition {c.transition_m:g} m shorter than the {req:.1f} m required",
                        explanation=(f"For V = {v:g} km/h and R = {c.radius_m:g} m the minimum transition length is the larger of "
                                     f"0.0215·V³/(C·R) = {l1:.1f} m (C = 80/(75+V) = {cc:.3f}) and 2.7·V²/R = {l2:.1f} m "
                                     f"({t['standard']}; {t['status']})."),
                        formula=f"max({l1:.1f}, {l2:.1f}) = {req:.1f} m > Ls = {c.transition_m:g} m",
                        evidence=[c.source], location=c.curve_id, line_key=f"curve:{c.curve_id}:ls",
                        data=_obs(f"Transition ≥ {req:.1f} m", f"Ls = {c.transition_m:g} m", f"{t['standard']} – {t['clause']} [{t['status']}]",
                                  "Lengthen the transition curves or justify the shorter length (e.g. a design-speed restriction).")))
            if c.superelevation_pct is not None:
                st["superelevation_checked"] += 1
                e_req, cap = superelevation_required(v, c.radius_m)
                if e_req > se["camber_pct"] and c.superelevation_pct < e_req - se["tolerance_pct"]:
                    out.append(make_finding(
                        "TS-SUPERELEV-REQ", title=f"{c.curve_id} ({where}): superelevation {c.superelevation_pct:g} % below the {e_req:.1f} % required",
                        explanation=(f"Superelevation to counter the centrifugal force at 75 % of {v:g} km/h without friction is "
                                     f"V²/(225·R) = {v ** 2 / (225 * c.radius_m) * 100:.2f} %, capped at {cap:g} % for "
                                     f"{'R below' if cap > 5 else 'R at or above'} the {se['desirable_min_radius_m']:g} m desirable minimum "
                                     f"({se['standard']}; {se['status']})."),
                        formula=f"min({v:g}²/(225×{c.radius_m:g}), {cap:g}) = {e_req:.2f} % > {c.superelevation_pct:g} %",
                        evidence=[c.source], location=c.curve_id, line_key=f"curve:{c.curve_id}:ereq",
                        data=_obs(f"e ≥ {e_req:.1f} %", f"e = {c.superelevation_pct:g} %", f"{se['standard']} – {se['clause']} [{se['status']}]",
                                  "Revise the superelevation for the curve or check the radius / design speed assigned to it.")))
        # ---------------------------------------------------------------- the project's K table vs the code
        vcfg = g["vertical_curve"]
        for row in project.k_table:
            code = _code_k(row.speed_kmph)
            if not code:
                continue
            st["k_table_rows_checked"] += 1
            for col in ("ssd", "isd", "osd", "hsd"):
                pv, cv = getattr(row, col), code.get(col)
                if pv is not None and cv is not None and pv < cv * (1 - vcfg["k_tolerance_rel"]):
                    out.append(make_finding(
                        "TS-KTABLE", title=f"K-value table: {pv:g} for {row.speed_kmph:g} km/h ({SIGHT_NAME[col]}) is below the code value {cv:g}",
                        explanation=(f"The project's table of minimum K values gives {pv:g} for {row.speed_kmph:g} km/h, "
                                     f"{'summit' if col != 'hsd' else 'valley'} curves, {SIGHT_NAME[col]}; {vcfg['standard']} gives {cv:g} "
                                     f"[{vcfg['status'].split(' ')[0]}]. Curves are checked against the larger value."),
                        formula=f"{pv:g} < {cv:g}", evidence=[row.source], location=f"ktable:{int(row.speed_kmph)}:{col}",
                        line_key=f"ktable:{int(row.speed_kmph)}:{col}",
                        data=_obs(f"K ≥ {cv:g}", f"K = {pv:g}", f"{vcfg['standard']} – {vcfg['clause']} [{vcfg['status'].split(' ')[0]}]",
                                  "Correct the design-basis K table and re-check the vertical curves designed with it.")))
        # ---------------------------------------------------------------- vertical curves
        for vc in sorted(project.vertical_curves, key=lambda v: v.pvi_m):
            v = vc.design_speed_kmph or proj_v
            if not v or vc.k is None:
                continue
            st["vertical_curves_checked"] += 1
            loc = f"vc@{int(round(vc.pvi_m))}"
            kind = vc.ctype or "crest"
            claimed = SIGHT_COL.get(vc.sight or "", None)
            col = "hsd" if kind == "sag" else (claimed if claimed in ("ssd", "isd", "osd") else "ssd")
            kreq, basis, ksrc = k_required(project, v, col)
            ml0 = vcfg["min_length"].get(str(int(round(v))))
            ev_v.append({"pvi_m": vc.pvi_m, "v": v, "col": col, "k_req": kreq, "basis": basis,
                         "ka": round(vc.k * vc.a_pct, 1) if vc.a_pct else None, "l_min": ml0[1] if ml0 and vc.a_pct and vc.a_pct > ml0[0] else None})
            if kreq is not None and vc.k < kreq * (1 - vcfg["k_tolerance_rel"]):
                kmin_ssd = k_required(project, v, "ssd")[0] if kind == "crest" else None
                meets_ssd = kmin_ssd is not None and col != "ssd" and vc.k >= kmin_ssd * (1 - vcfg["k_tolerance_rel"])
                out.append(make_finding(
                    "TS-VCURVE-K", severity="MINOR" if meets_ssd else "MAJOR",
                    title=f"{kind.capitalize()} curve at {fch(vc.pvi_m)}: K = {vc.k:g} below {kreq:g} for {SIGHT_NAME[col]} at {v:g} km/h",
                    explanation=(f"The {kind} curve at PVI {fch(vc.pvi_m)} ({vc.source.document}) is designed with K = {vc.k:g}"
                                 + (f" and states {vc.sight}" if vc.sight else "") + f"; the minimum for {SIGHT_NAME[col]} at {v:g} km/h is "
                                 f"{kreq:g} ({basis})."
                                 + (f" It does meet the stopping-sight-distance minimum ({kmin_ssd:g}): the stated sight distance is not achieved."
                                    if meets_ssd else "")),
                    formula=f"K = {vc.k:g} < K_min({col.upper()}, {v:g} km/h) = {kreq:g}",
                    evidence=[vc.source] + ([ksrc] if ksrc is not None else []), location=loc, line_key=f"{loc}:k",
                    data=_obs(f"K ≥ {kreq:g}", f"K = {vc.k:g}", basis,
                              "Lengthen the vertical curve (L = K·A) or record the sight distance actually provided.")))
            if vc.length_m is not None and vc.a_pct:
                ka = vc.k * vc.a_pct
                if abs(vc.length_m - ka) > max(vcfg["length_tolerance_m"], vcfg["length_tolerance_rel"] * ka):
                    out.append(make_finding(
                        "TS-VCURVE-LEN", title=f"Vertical curve at {fch(vc.pvi_m)}: length {vc.length_m:g} m ≠ K × A = {ka:.1f} m",
                        explanation=(f"For a parabolic vertical curve L = K·A with A the algebraic grade difference in %. "
                                     f"The table states K = {vc.k:g} and A = {vc.a_pct:.3f} %, so L should be {ka:.1f} m; it states {vc.length_m:g} m."),
                        formula=f"{vc.k:g} × {vc.a_pct:.3f} = {ka:.1f} ≠ {vc.length_m:g}",
                        evidence=[vc.source], location=loc, line_key=f"{loc}:len",
                        data=_obs("L = K × A", f"L = {vc.length_m:g} m; K × A = {ka:.1f} m", "Internal consistency of the vertical profile table",
                                  "Correct the curve length or the K value in the profile table.")))
            ml = vcfg["min_length"].get(str(int(round(v))))
            if ml and vc.length_m is not None and vc.a_pct is not None and vc.a_pct > ml[0] and vc.length_m < ml[1] - 0.5:
                out.append(make_finding(
                    "TS-VCURVE-MINLEN", title=f"Vertical curve at {fch(vc.pvi_m)}: length {vc.length_m:g} m below the {ml[1]:g} m minimum",
                    explanation=(f"At {v:g} km/h a grade change above {ml[0]:g} % needs a vertical curve of at least {ml[1]:g} m "
                                 f"({vcfg['standard']} [{vcfg['status'].split(' ')[0]}]); A = {vc.a_pct:.2f} %."),
                    formula=f"A = {vc.a_pct:.2f} % > {ml[0]:g} %; L = {vc.length_m:g} m < {ml[1]:g} m",
                    evidence=[vc.source], location=loc, line_key=f"{loc}:minlen",
                    data=_obs(f"L ≥ {ml[1]:g} m", f"L = {vc.length_m:g} m", f"{vcfg['standard']} [{vcfg['status'].split(' ')[0]}]",
                              "Lengthen the vertical curve to the minimum.")))
        project.meta["geometry_checked"] = st
        project.meta["curve_eval"] = ev_h
        project.meta["vertical_curve_eval"] = ev_v
        return out
