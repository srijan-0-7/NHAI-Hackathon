"""Technical-schedule validation and cross-document consistency (NHAI Hackathon 8.0, areas ii–v).

StructureRegisterCheck  every bridge / underpass / culvert matched across Schedule B, the DPR report, the plan &
                        profile, the GADs and the estimate: omissions, chainage, span and clearance differences,
                        clearance below the requirement, summary counts that disagree with the lists.
GeometryCheck           horizontal curves (minimum radius for the design speed, design speed below the project
                        design speed, superelevation, report vs drawing radius) and vertical gradients.
TcsCheck                typical cross-section schedule covers the full length with no gaps or overlaps.

Each observation carries: the documents and pages/rows, the values read, the requirement and its source (the
project's own schedule first, else the cited code clause), and a suggested compliance action.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from functools import lru_cache
from typing import Any

from app.engine.checks.base import make_finding
from app.engine.config import DATA_DIR
from app.engine.extract.technical import (GAD_TYPES, ROLE_LABEL, TYPE_LABEL, declared_clearances, declared_design_speed,
                                          span_total, structure_type)
from app.engine.models import Finding, Project, SourceRef, StructureRecord

ROLE_ORDER = ["schedule", "report", "plan_profile", "gad", "estimate"]


@lru_cache
def geo_rules() -> dict[str, Any]:
    import json
    return json.loads((DATA_DIR / "geometric_rules.json").read_text(encoding="utf-8"))


def fch(m: float | None) -> str:
    if m is None:
        return "—"
    km, rem = divmod(int(round(m)), 1000)
    return f"Km {km}+{rem:03d}"


def _span_disp(s: str | None) -> str:
    return (s or "—").replace("x", " × ")


def _obs(requirement: str, value_found: str, code_ref: str, action: str) -> dict[str, str]:
    return {"requirement": requirement, "value_found": value_found, "code_ref": code_ref, "action": action}


# ------------------------------------------------------------------------------------------ structure register
def build_register(project: Project, window_m: float | None = None) -> list[dict[str, Any]]:
    """Group structure mentions into physical structures. Schedule B rows are anchors; every other mention joins
    the nearest same-type structure within the window that has no mention from that document yet."""
    cfg = geo_rules()["structure_matching"]
    window = window_m or cfg["window_m"]
    by_type: dict[str, list[StructureRecord]] = defaultdict(list)
    for s in project.structures:
        if s.role in ROLE_ORDER:  # 'other' documents (e.g. site schedules listing existing structures) are not compared
            by_type[s.stype].append(s)
    clusters: list[dict[str, Any]] = []
    for stype, recs in sorted(by_type.items()):
        recs.sort(key=lambda s: (ROLE_ORDER.index(s.role) if s.role in ROLE_ORDER else 9, s.chainage_m, s.source.document))
        mine: list[dict[str, Any]] = []
        for r in recs:
            best, best_d = None, None
            for c in mine:
                if any(x.source.document == r.source.document for x in c["records"]):
                    continue
                d = abs(c["anchor"] - r.chainage_m)
                if d <= window and (best_d is None or d < best_d):
                    best, best_d = c, d
            if best is None:
                best = {"stype": stype, "anchor": r.chainage_m, "records": []}
                mine.append(best)
            best["records"].append(r)
        clusters += mine
    clusters.sort(key=lambda c: (c["anchor"], c["stype"]))
    for c in clusters:
        sched = [r for r in c["records"] if r.role == "schedule"]
        if sched:
            c["anchor"] = sched[0].chainage_m
        c["key"] = f"{c['stype']}@{int(round(c['anchor']))}"
    return clusters


def active_roles(project: Project) -> dict[str, int]:
    n: dict[str, int] = defaultdict(int)
    for s in project.structures:
        n[s.role] += 1
    need = geo_rules()["structure_matching"]["min_records_for_role"]
    return {r: k for r, k in n.items() if k >= need}


def register_matrix(project: Project, clusters: list[dict[str, Any]], findings: list[Finding]) -> dict[str, Any]:
    """Structures × document roles grid for the UI: per cell the value read and whether it agrees."""
    roles = [r for r in ROLE_ORDER if r in active_roles(project)]
    issue_by_key: dict[str, list[str]] = defaultdict(list)
    for f in findings:
        k = f.data.get("structure_key")
        if k:
            issue_by_key[k].append(f.finding_id)
    rows = []
    for c in clusters:
        cells = {}
        recs = {r.role: r for r in c["records"]}
        for role in roles:
            r = recs.get(role)
            expected = role != "gad" or c["stype"] in GAD_TYPES
            if r is None:
                cells[role] = {"status": "missing" if expected else "n/a"}
                continue
            dev = abs(r.chainage_m - c["anchor"])
            cells[role] = {"status": "ok", "chainage": fch(r.chainage_m), "span": _span_disp(r.span_text),
                           "clearance": r.vertical_clearance_m, "dev_m": round(dev, 1), "source": r.source.model_dump()}
        def majority(vals):
            vals = [v for v in vals if v is not None]
            return max(sorted(set(vals), key=str), key=vals.count) if vals else None
        span_ref = next((r.span_text for r in c["records"] if r.role == "schedule" and r.span_text), None) or majority([r.span_text for r in c["records"]])
        vc_ref = next((round(r.vertical_clearance_m, 2) for r in c["records"] if r.role == "schedule" and r.vertical_clearance_m is not None), None) \
            or majority([round(r.vertical_clearance_m, 2) if r.vertical_clearance_m is not None else None for r in c["records"]])
        for role, cell in cells.items():
            if cell["status"] != "ok":
                continue
            r = recs[role]
            if cell["dev_m"] > geo_rules()["structure_matching"]["chainage_tolerance_m"] or \
                    (r.span_text and span_ref and r.span_text != span_ref) or \
                    (r.vertical_clearance_m is not None and vc_ref is not None and abs(r.vertical_clearance_m - vc_ref) > 0.05):
                cell["status"] = "differs"
        rows.append({"key": c["key"], "type": TYPE_LABEL.get(c["stype"], c["stype"]), "stype": c["stype"],
                     "chainage": fch(c["anchor"]), "chainage_m": c["anchor"], "cells": cells, "findings": issue_by_key.get(c["key"], [])})
    return {"roles": [{"key": r, "label": ROLE_LABEL[r]} for r in roles], "rows": rows,
            "summary": {"structures": len(rows), "consistent": sum(1 for r in rows if not r["findings"]),
                        "with_observations": sum(1 for r in rows if r["findings"])}}


class StructureRegisterCheck:
    name = "Structure register"

    def __init__(self, overrides: dict | None = None):
        self.cfg = {**geo_rules()["structure_matching"], **{k: v for k, v in (overrides or {}).items() if k.startswith("struct_")}}

    def run(self, project: Project) -> list[Finding]:
        out: list[Finding] = []
        clusters = build_register(project, self.cfg.get("struct_window_m"))
        roles = active_roles(project)
        req_cl = declared_clearances(project)
        code_cl = geo_rules()["vertical_clearance_m"]
        tol, major = self.cfg["chainage_tolerance_m"], self.cfg["chainage_major_m"]
        for c in clusters:
            st, key, recs = c["stype"], c["key"], c["records"]
            tname = TYPE_LABEL.get(st, st)
            ev = sorted((r.source for r in recs), key=lambda s: 0 if "schedule" in s.document.lower() else 1)[:4]
            present = {r.role for r in recs}
            # 1. omissions
            for role in ROLE_ORDER:
                if role not in roles or role in present or (role == "gad" and st not in GAD_TYPES):
                    continue
                where = ", ".join(sorted({ROLE_LABEL[r] for r in present}))
                sev = "CRITICAL" if role == "schedule" else "MAJOR"
                out.append(make_finding(
                    "TS-STRUCT-MISSING", severity=sev,
                    title=f"{tname} at {fch(c['anchor'])} not found in the {ROLE_LABEL[role]}",
                    explanation=(f"The {tname.lower()} at {fch(c['anchor'])} appears in: {where}. No {tname.lower()} within "
                                 f"±{self.cfg['window_m']:g} m of this chainage was found in the {ROLE_LABEL[role]}."
                                 + (" Schedule B defines the contractual scope; a structure outside it is not part of the bid scope."
                                    if role == "schedule" else "")),
                    formula=f"match({tname}, {fch(c['anchor'])} ± {self.cfg['window_m']:g} m) in {ROLE_LABEL[role]} = none",
                    evidence=ev, location=f"{key}:{role}", line_key=f"{key}:{role}",
                    data={"structure_key": key, "role_missing": role, **_obs(
                        f"Structure to be shown consistently in Schedule B, DPR, drawings{', GAD' if st in GAD_TYPES else ''} and estimate",
                        f"Present in {where}; absent from {ROLE_LABEL[role]}",
                        "Completeness / consistency of DPR deliverables (Manual of Specifications & Standards, Schedule B)",
                        f"Consultant to add the {tname.lower()} to the {ROLE_LABEL[role]} or confirm it is deleted from all documents.")}))
            # 2. chainage
            devs = [(abs(r.chainage_m - c["anchor"]), r) for r in recs]
            worst, wr = max(devs, key=lambda x: x[0])
            if worst > tol:
                anchor_src = next((r for r in recs if r.role == "schedule"), recs[0])
                out.append(make_finding(
                    "TS-STRUCT-CHAINAGE", severity="MAJOR" if worst > major else "MINOR",
                    title=f"{tname} chainage differs by {worst:.0f} m ({fch(anchor_src.chainage_m)} vs {fch(wr.chainage_m)})",
                    explanation=(f"{ROLE_LABEL[anchor_src.role]} places the {tname.lower()} at {fch(anchor_src.chainage_m)}; "
                                 f"the {ROLE_LABEL[wr.role]} places it at {fch(wr.chainage_m)}."),
                    formula=f"|{wr.chainage_m:.0f} − {anchor_src.chainage_m:.0f}| = {worst:.0f} m > tolerance {tol:g} m",
                    evidence=[anchor_src.source, wr.source], location=key, line_key=f"{key}:ch",
                    data={"structure_key": key, **_obs(f"Same design chainage in all documents (tolerance {tol:g} m)",
                                                      f"{fch(anchor_src.chainage_m)} vs {fch(wr.chainage_m)}",
                                                      "Cross-document consistency", "Confirm the design chainage and correct the inconsistent document(s).")}))
            # 3. span arrangement
            spans = defaultdict(list)
            for r in recs:
                if r.span_text:
                    spans[r.span_text].append(r)
            if len(spans) > 1:
                (s1, r1), (s2, r2) = sorted(spans.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:2]
                out.append(make_finding(
                    "TS-STRUCT-SPAN",
                    title=f"{tname} at {fch(c['anchor'])}: span arrangement {_span_disp(s1)} m vs {_span_disp(s2)} m",
                    explanation=(f"{', '.join(sorted({ROLE_LABEL[x.role] for x in r1}))} give {_span_disp(s1)} m "
                                 f"(total {span_total(s1) or 0:g} m); {', '.join(sorted({ROLE_LABEL[x.role] for x in r2}))} give "
                                 f"{_span_disp(s2)} m (total {span_total(s2) or 0:g} m)."),
                    formula=f"{s1} ≠ {s2}", evidence=[r1[0].source, r2[0].source], location=key, line_key=f"{key}:span",
                    data={"structure_key": key, **_obs("One span arrangement for the structure across Schedule B, DPR, GAD and estimate",
                                                      f"{_span_disp(s1)} m vs {_span_disp(s2)} m", "Cross-document consistency",
                                                      "Confirm the hydraulic / functional design basis and correct the GAD, schedule and estimate quantities.")}))
            # 4. clearance: agreement and requirement
            vcs = [(r.vertical_clearance_m, r) for r in recs if r.vertical_clearance_m is not None]
            if vcs:
                vals = sorted({round(v, 2) for v, _ in vcs})
                if len(vals) > 1 and vals[-1] - vals[0] > self.cfg["clearance_tolerance_m"]:
                    lo = next(r for v, r in vcs if round(v, 2) == vals[0])
                    hi = next(r for v, r in vcs if round(v, 2) == vals[-1])
                    out.append(make_finding(
                        "TS-STRUCT-CLEARANCE", title=f"{tname} at {fch(c['anchor'])}: vertical clearance {vals[0]:.2f} m vs {vals[-1]:.2f} m",
                        explanation=f"{ROLE_LABEL[lo.role]} states {vals[0]:.2f} m; {ROLE_LABEL[hi.role]} states {vals[-1]:.2f} m.",
                        formula=f"{vals[-1]:.2f} − {vals[0]:.2f} = {vals[-1] - vals[0]:.2f} m", evidence=[lo.source, hi.source],
                        location=key, line_key=f"{key}:vc",
                        data={"structure_key": key, **_obs("Single vertical clearance across documents", f"{vals[0]:.2f} m vs {vals[-1]:.2f} m",
                                                          "Cross-document consistency", "Correct the GAD / schedule to the adopted clearance.")}))
                req, req_src, ref = None, None, None
                if st in req_cl:
                    req, req_src = req_cl[st]
                    ref = f"Schedule B ({req_src.document} p.{req_src.page})"
                elif st in code_cl["values"]:
                    req, ref = code_cl["values"][st], f"{code_cl['standard']} – {code_cl['clause']} [{code_cl['status']}]"
                if req is not None and vals[0] < req - 1e-6:
                    low = next(r for v, r in vcs if round(v, 2) == vals[0])
                    out.append(make_finding(
                        "TS-CLEARANCE-MIN", title=f"{tname} at {fch(c['anchor'])}: vertical clearance {vals[0]:.2f} m below the {req:.2f} m minimum",
                        explanation=f"Clearance read from the {ROLE_LABEL[low.role]} is {vals[0]:.2f} m; the minimum for a {tname} is {req:.2f} m ({ref}).",
                        formula=f"{vals[0]:.2f} m < {req:.2f} m", evidence=[low.source] + ([req_src] if req_src else []),
                        location=key, line_key=f"{key}:vcmin",
                        data={"structure_key": key, **_obs(f"Vertical clearance ≥ {req:.2f} m", f"{vals[0]:.2f} m", ref or "",
                                                          "Revise the vertical profile / structure depth to provide the minimum clearance, or record an approved relaxation.")}))
        out += self._counts(project)
        return out

    def _counts(self, project: Project) -> list[Finding]:
        """Summary statements such as 'Box Culverts = 24 Nos' against the number of listed structures."""
        out = []
        listed_role = "schedule" if "schedule" in active_roles(project) else "report"
        listed: dict[str, int] = defaultdict(int)
        for c in build_register(project):
            if any(r.role == listed_role for r in c["records"]):
                listed[c["stype"]] += 1
        rx = re.compile(r"([A-Za-z ]{3,40}?)\s*(?:=|:)\s*(\d{1,3})\s*Nos\b", re.I)
        seen = set()
        for doc in project.documents:
            if project.doc_roles.get(doc.name) != "report":
                continue
            for page in doc.pages:
                for row in page.rows or page.text.splitlines():
                    for m in rx.finditer(row):
                        st = structure_type(m.group(1))
                        if not st or st in seen or st not in listed:
                            continue
                        seen.add(st)
                        n = int(m.group(2))
                        if n != listed[st]:
                            tname = TYPE_LABEL.get(st, st)
                            src = SourceRef(document=doc.name, page=page.number, quote=row[:200], provenance=doc.provenance)
                            out.append(make_finding(
                                "TS-STRUCT-COUNT", title=f"{tname}s: summary says {n} Nos, {ROLE_LABEL[listed_role]} lists {listed[st]}",
                                explanation=f"The summary in {doc.name} p.{page.number} states {n}; the structure list in the {ROLE_LABEL[listed_role]} has {listed[st]}.",
                                formula=f"{n} ≠ {listed[st]}", evidence=[src], location=st, line_key=f"count:{st}",
                                data={**_obs("Summary counts equal the listed structures", f"{n} stated vs {listed[st]} listed",
                                             "Internal consistency of the DPR", "Correct the summary table or the structure list.")}))
        return out


# ------------------------------------------------------------------------------------------ geometry
def min_radius(v_kmph: float) -> float:
    g = geo_rules()["min_radius"]
    r = v_kmph ** 2 / (127 * (g["e_max"] + g["f"]))
    step = g["round_to_m"]
    return math.ceil(r / step) * step


class GeometryCheck:
    name = "Geometric design"

    def __init__(self, overrides: dict | None = None):
        self.ov = overrides or {}

    def run(self, project: Project) -> list[Finding]:
        out: list[Finding] = []
        g = geo_rules()
        ds = declared_design_speed(project)
        proj_v, v_src = (ds if ds else (None, None))
        by_id: dict[str, list] = defaultdict(list)
        for c in project.curves:
            by_id[c.curve_id].append(c)
        for cid, cs in sorted(by_id.items()):
            rep = next((c for c in cs if c.role == "report"), cs[0])
            v = rep.design_speed_kmph or proj_v
            ev = [c.source for c in cs][:3]
            if v:
                rmin = min_radius(v)
                worst = min(cs, key=lambda c: c.radius_m)
                if worst.radius_m < rmin:
                    mr = g["min_radius"]
                    out.append(make_finding(
                        "TS-CURVE-RADIUS", title=f"{cid} at {fch(rep.chainage_m)}: radius {worst.radius_m:g} m below {rmin:g} m for {v:g} km/h",
                        explanation=(f"Minimum radius for {v:g} km/h from {mr['formula']} with e = {mr['e_max'] * 100:g} %, f = {mr['f']} "
                                     f"is {rmin:g} m ({mr['standard']}; {mr['status']})."),
                        formula=f"{v:g}² / (127 × ({mr['e_max']} + {mr['f']})) = {v ** 2 / (127 * (mr['e_max'] + mr['f'])):.1f} → {rmin:g} m > {worst.radius_m:g} m",
                        evidence=ev, location=cid, line_key=f"curve:{cid}:r",
                        data=_obs(f"Radius ≥ {rmin:g} m for {v:g} km/h", f"R = {worst.radius_m:g} m", f"{mr['standard']} – {mr['clause']} [{mr['status']}]",
                                  "Improve the curve geometry or reduce the design speed with an approved speed-restriction / relaxation.")))
            if proj_v and rep.design_speed_kmph and rep.design_speed_kmph < proj_v:
                out.append(make_finding(
                    "TS-CURVE-SPEED", title=f"{cid} at {fch(rep.chainage_m)}: designed for {rep.design_speed_kmph:g} km/h against {proj_v:g} km/h",
                    explanation=f"The project design speed is {proj_v:g} km/h ({v_src.document}); this curve is designed for {rep.design_speed_kmph:g} km/h.",
                    formula=f"{rep.design_speed_kmph:g} < {proj_v:g}", evidence=[rep.source, v_src], location=cid, line_key=f"curve:{cid}:v",
                    data=_obs(f"Design speed {proj_v:g} km/h", f"{rep.design_speed_kmph:g} km/h", f"Project design speed ({v_src.document})",
                              "Justify the lower design speed (constraint, approval) or redesign the curve.")))
            radii = sorted({c.radius_m for c in cs})
            if len(radii) > 1 and radii[-1] - radii[0] > 1:
                a = next(c for c in cs if c.radius_m == radii[0])
                b = next(c for c in cs if c.radius_m == radii[-1])
                out.append(make_finding(
                    "TS-CURVE-MISMATCH", title=f"{cid}: radius {radii[0]:g} m ({a.source.document}) vs {radii[-1]:g} m ({b.source.document})",
                    explanation="The same horizontal curve has different radii in the design report and the drawings.",
                    formula=f"{radii[-1]:g} − {radii[0]:g} = {radii[-1] - radii[0]:g} m", evidence=[a.source, b.source],
                    location=cid, line_key=f"curve:{cid}:mm",
                    data=_obs("Same curve radius in the report and drawings", f"{radii[0]:g} m vs {radii[-1]:g} m", "Cross-document consistency",
                              "Confirm the adopted radius and correct the curve table or plan & profile.")))
            sup = [c for c in cs if c.superelevation_pct is not None]
            emax = g["max_superelevation_pct"]
            if sup and max(c.superelevation_pct for c in sup) > emax["value"] + 1e-6:
                c = max(sup, key=lambda c: c.superelevation_pct)
                out.append(make_finding(
                    "TS-SUPERELEVATION", title=f"{cid}: superelevation {c.superelevation_pct:g} % exceeds {emax['value']:g} %",
                    explanation=f"{emax['standard']} – {emax['clause']} [{emax['status']}].", formula=f"{c.superelevation_pct:g} > {emax['value']:g}",
                    evidence=[c.source], location=cid, line_key=f"curve:{cid}:e",
                    data=_obs(f"e ≤ {emax['value']:g} %", f"{c.superelevation_pct:g} %", emax["standard"], "Revise the superelevation design.")))
        gr = g["gradient"]
        seen = set()
        for gd in project.gradients:
            k = (int(gd.from_m), int(gd.to_m))
            if k in seen:
                continue
            seen.add(k)
            a = abs(gd.gradient_pct)
            if a > gr["limiting_pct"]:
                sev, req = "MAJOR", f"|gradient| ≤ {gr['limiting_pct']} % (limiting)"
            elif a > gr["ruling_pct"]:
                sev, req = "ADVISORY", f"|gradient| ≤ {gr['ruling_pct']} % (ruling); up to {gr['limiting_pct']} % with justification"
            else:
                continue
            out.append(make_finding(
                "TS-GRADIENT", severity=sev, title=f"Gradient {gd.gradient_pct:+.2f} % from {fch(gd.from_m)} to {fch(gd.to_m)}",
                explanation=f"{gr['standard']} – {gr['clause']} [{gr['status']}]: ruling {gr['ruling_pct']} %, limiting {gr['limiting_pct']} %.",
                formula=f"|{gd.gradient_pct:+.2f}| > {gr['limiting_pct'] if sev == 'MAJOR' else gr['ruling_pct']} %",
                evidence=[gd.source], location=f"{k[0]}-{k[1]}", line_key=f"grad:{k[0]}",
                data=_obs(req, f"{gd.gradient_pct:+.2f} %", f"{gr['standard']} – {gr['clause']} [{gr['status']}]",
                          "Flatten the vertical profile or record the justification and approval for the steeper grade.")))
        return out


# ------------------------------------------------------------------------------------------ TCS coverage
class TcsCheck:
    name = "TCS coverage"

    def __init__(self, overrides: dict | None = None):
        pass

    def run(self, project: Project) -> list[Finding]:
        out: list[Finding] = []
        length = None
        for f in project.facts:
            if f.attribute == "length" and project.doc_roles.get(f.source.document) == "report":
                length = f.value * (1000 if f.unit == "km" else 1)
                break
        by_doc: dict[str, list] = defaultdict(list)
        for s in project.tcs_segments:
            by_doc[s.source.document].append(s)
        for doc, segs in sorted(by_doc.items()):
            segs.sort(key=lambda s: s.from_m)
            for a, b in zip(segs, segs[1:]):
                if b.from_m - a.to_m > 1:
                    out.append(self._f(f"gap:{int(round(a.to_m))}", f"No typical cross-section specified from {fch(a.to_m)} to {fch(b.from_m)} ({doc})",
                                       f"{b.from_m - a.to_m:.0f} m between {a.tcs_type} and {b.tcs_type} is not covered by any TCS.",
                                       f"{b.from_m:.0f} − {a.to_m:.0f} = {b.from_m - a.to_m:.0f} m", [a.source, b.source]))
                elif a.to_m - b.from_m > 1:
                    out.append(self._f(f"overlap:{int(round(b.from_m))}", f"{a.tcs_type} and {b.tcs_type} overlap from {fch(b.from_m)} to {fch(a.to_m)} ({doc})",
                                       f"Two cross-sections are specified for {a.to_m - b.from_m:.0f} m.",
                                       f"{a.to_m:.0f} − {b.from_m:.0f} = {a.to_m - b.from_m:.0f} m", [a.source, b.source]))
            if length and segs and abs(segs[-1].to_m - length) > 5 and segs[-1].to_m < length:
                out.append(self._f(f"end:{int(round(segs[-1].to_m))}", f"TCS schedule ends at {fch(segs[-1].to_m)}; project ends at {fch(length)} ({doc})",
                                   "The last stretch of the project has no typical cross-section.",
                                   f"{length:.0f} − {segs[-1].to_m:.0f} = {length - segs[-1].to_m:.0f} m", [segs[-1].source]))
        return out

    @staticmethod
    def _f(loc, title, expl, formula, ev):
        return make_finding("TS-TCS-COVERAGE", title=title, explanation=expl, formula=formula, evidence=ev, location=loc, line_key=f"tcs:{loc}",
                            data=_obs("TCS schedule continuous over the full project length", title.split(" (")[0],
                                      "Schedule B / TCS schedule completeness", "Assign a typical cross-section to every stretch and remove overlaps."))
