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
from app.engine.extract.technical import (GAD_TYPES, ROLE_LABEL, TYPE_LABEL, chainages, declared_clearances, declared_design_speed,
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


CLAUSE_RX = re.compile(r"\(?\s*clause\s*(?:no\.?)?\s*([\dA-Za-z.()\s]{1,18}?)\s*(?:of\s+)?(IRC\s*[:\-]?\s*(?:SP\s*[:\-]?\s*)?\d+(?:\s*[-–]\s*\d{4})?)", re.I)
SECTION_RX = re.compile(r"^\s*(\d+(?:\.\d+){1,3})\.?\s*\|?\s*([A-Za-z][^|]{3,60})")


def schedule_clause(project: Project, src: SourceRef) -> str | None:
    """The contract-schedule section a cited row belongs to and the IRC clause printed with that section, e.g.
    'Schedule B 7.3.2 Additional New Bridges – IRC: SP:84-2019 cl. 7.3 ii'. The clause is taken only from the
    section itself (its heading, the lines between the heading and the row, or a clause line closing the table)."""
    doc = next((d for d in project.documents if d.name == src.document), None)
    if doc is None or src.page is None:
        return None
    before: list[str] = []
    after: list[str] = []
    for pg in doc.pages:
        if src.page - 2 <= pg.number < src.page:
            before += pg.rows
        elif pg.number == src.page:
            q = (src.quote or "")[:40]
            k = src.row or next((i for i, r in enumerate(pg.rows) if q and r.startswith(q)), len(pg.rows))
            before += pg.rows[:k]
            after += pg.rows[k:]
        elif src.page < pg.number <= src.page + 1:
            after += pg.rows
    section, clause, span = None, None, []
    for r in reversed(before):
        span.append(r)
        if (m := SECTION_RX.match(r)) and not chainages(r):
            section = f"{m.group(1)} {m.group(2).strip().rstrip(':')}"
            break
    clause = CLAUSE_RX.search(" ".join(reversed(span)))  # reading order; a clause may wrap onto the next line
    if clause is None:
        for r in after[:60]:
            if SECTION_RX.match(r) and not chainages(r):
                break
            if (m := CLAUSE_RX.search(r)) and re.match(r"^\s*\(?\s*clause", r, re.I):
                clause = m
                break
    cl = f"{re.sub(r'\s+', ' ', clause.group(2)).strip()} cl. {clause.group(1).strip(' .')}" if clause else None
    if not (section or cl):
        return None
    return "Schedule B " + " – ".join(x for x in (section, cl) if x)


def _span_part_of(a: str, b: str) -> bool:
    """True when one span arrangement lists only some of the spans of the other (multi-part arrangements only)."""
    def parts(s):
        out = {}
        for p in s.split(" + "):
            n, sp = p.split("x")[:2]
            out[float(sp)] = out.get(float(sp), 0) + int(n)
        return out
    pa, pb = parts(a), parts(b)
    small, big = (pa, pb) if sum(pa.values()) <= sum(pb.values()) else (pb, pa)
    return len(big) > 1 and all(k in big and v <= big[k] for k, v in small.items())


def _obs(requirement: str, value_found: str, code_ref: str, action: str) -> dict[str, str]:
    return {"requirement": requirement, "value_found": value_found, "code_ref": code_ref, "action": action}


# ------------------------------------------------------------------------------------------ structure register
def build_register(project: Project, window_m: float | None = None, exclude_sheets: set | None = None,
                   shifts=None) -> list[dict[str, Any]]:
    """Group structure mentions into physical structures. Schedule B rows are anchors; every other mention joins
    the nearest same-type structure within the window that has no mention from that document yet. With `shifts`
    (a ShiftMap) a document stretch drawn on a systematically offset chainage is compared at its corrected chainage."""
    cfg = geo_rules()["structure_matching"]
    ech = shifts.of if shifts is not None else (lambda r: r.chainage_m)
    base = window_m or cfg["window_m"]
    by_type: dict[str, list[StructureRecord]] = defaultdict(list)
    lo, hi = project_range(project)
    for s in project.structures:
        if s.role not in ROLE_ORDER:  # 'other' documents (e.g. site schedules listing existing structures) are not compared
            continue
        if exclude_sheets and (s.source.document, s.source.sheet) in exclude_sheets:
            continue
        if lo is not None and not (lo - 1000 <= s.chainage_m <= hi + 1000):
            continue  # another chainage system (e.g. a superseded sheet) – cannot be matched to this project
        by_type[s.stype].append(s)
    clusters: list[dict[str, Any]] = []
    for stype, recs in sorted(by_type.items()):
        window = type_window(stype, base)
        recs.sort(key=lambda s: (ROLE_ORDER.index(s.role) if s.role in ROLE_ORDER else 9, ech(s), s.source.document))
        mine: list[dict[str, Any]] = []
        for r in recs:
            best, best_d = None, None
            for c in mine:
                d = abs(c["anchor"] - ech(r))
                if d <= window and (best_d is None or d < best_d):
                    best, best_d = c, d
            if best is None:
                best = {"stype": stype, "anchor": ech(r), "records": []}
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


def type_window(stype: str, base: float = 60.0) -> float:
    """Matching window: culverts are often a few hundred metres apart; large structures are longer and their
    reference chainage (centre / abutment) varies more between documents."""
    if stype in ("flyover", "rob", "major_bridge"):
        return base * 2.5
    if stype in ("vup", "lvup", "svup", "pup", "vop", "fob", "minor_bridge"):
        return base * 1.7
    return base


def project_range(project: Project) -> tuple[float | None, float | None]:
    """Chainage extent of the project: from the TCS schedule (start/end of the highway) or Schedule B structures."""
    segs = [s for s in project.tcs_segments if s.role in ("tcs", "schedule")]
    if segs:
        return min(s.from_m for s in segs), max(s.to_m for s in segs)
    sched = [s.chainage_m for s in project.structures if s.role == "schedule"]
    if len(sched) >= 3:
        return min(sched), max(sched)
    return None, None


def active_roles(project: Project) -> dict[str, int]:
    n: dict[str, int] = defaultdict(int)
    lo, hi = project_range(project)
    for s in project.structures:
        if lo is None or lo - 1000 <= s.chainage_m <= hi + 1000:
            n[s.role] += 1
    need = geo_rules()["structure_matching"]["min_records_for_role"]
    return {r: k for r, k in n.items() if k >= need}


def register_matrix(project: Project, clusters: list[dict[str, Any]], findings: list[Finding], shifts=None) -> dict[str, Any]:
    """Structures × document roles grid for the UI: per cell the value read and whether it agrees."""
    ech = shifts.of if shifts is not None else (lambda r: r.chainage_m)
    roles = [r for r in ROLE_ORDER if r in active_roles(project)]
    typed: dict[tuple, int] = defaultdict(int)
    for c in clusters:
        for role in {r.role for r in c["records"]}:
            typed[(role, c["stype"])] += 1
    issue_by_key: dict[str, list[str]] = defaultdict(list)
    for f in findings:
        for k in ([f.data["structure_key"]] if f.data.get("structure_key") else []) + list(f.data.get("structure_keys") or []):
            if f.finding_id not in issue_by_key[k]:
                issue_by_key[k].append(f.finding_id)
    rows = []
    for c in clusters:
        cells = {}
        recs: dict[str, StructureRecord] = {}
        for r in sorted(c["records"], key=lambda r: abs(ech(r) - c["anchor"]), reverse=True):
            recs[r.role] = r  # closest record of each role last, so it wins
        for role in roles:
            r = recs.get(role)
            expected = (role != "gad" or c["stype"] in GAD_TYPES) and typed.get((role, c["stype"]), 0) >= (2 if role == "report" else 1)
            if r is None:
                cells[role] = {"status": "missing" if expected else "n/a"}
                continue
            dev = abs(ech(r) - c["anchor"])
            cells[role] = {"status": "ok", "chainage": fch(r.chainage_m), "span": _span_disp(r.span_text), "method": r.method,
                           "clearance": r.vertical_clearance_m, "dev_m": round(dev, 1), "source": r.source.model_dump()}
            if ech(r) != r.chainage_m:
                cells[role]["shift_m"] = round(r.chainage_m - ech(r), 1)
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
                    (r.span_text and span_ref and r.span_text != span_ref and not _span_part_of(r.span_text, span_ref)) or \
                    (r.vertical_clearance_m is not None and vc_ref is not None and abs(r.vertical_clearance_m - vc_ref) > 0.05):
                cell["status"] = "differs"
        rows.append({"key": c["key"], "type": TYPE_LABEL.get(c["stype"], c["stype"]), "stype": c["stype"],
                     "chainage": fch(c["anchor"]), "chainage_m": c["anchor"], "cells": cells, "findings": issue_by_key.get(c["key"], [])})
    return {"roles": [{"key": r, "label": ROLE_LABEL[r]} for r in roles], "rows": rows,
            "summary": {"structures": len(rows), "consistent": sum(1 for r in rows if not r["findings"]),
                        "with_observations": sum(1 for r in rows if r["findings"])}}


RELATED_TYPES = [{"box_culvert", "pipe_culvert", "slab_culvert", "canal_syphon"}, {"vup", "lvup", "svup", "pup", "vop"},
                 {"minor_bridge", "major_bridge"}]


def _type_twin(c: dict, clusters: list[dict], window: float):
    """A structure of a related type at (about) the same chainage, read from other documents."""
    best = None
    for o in clusters:
        if o is c or o["stype"] == c["stype"] or not any(c["stype"] in g and o["stype"] in g for g in RELATED_TYPES):
            continue
        d = abs(o["anchor"] - c["anchor"])
        if d <= window / 2 and (best is None or d < best[0]):
            best = (d, o)
    if best is None:
        return None
    return best[1]["records"], best[1]["stype"]


class StructureRegisterCheck:
    name = "Structure register"

    def __init__(self, overrides: dict | None = None):
        self.cfg = {**geo_rules()["structure_matching"], **{k: v for k, v in (overrides or {}).items() if k.startswith("struct_")}}

    def run(self, project: Project) -> list[Finding]:
        from app.engine.inference.align import ShiftMap, detect_shifts
        lo_r, hi_r = project_range(project)
        in_range = [s for s in project.structures if s.role in ROLE_ORDER and (lo_r is None or lo_r - 1000 <= s.chainage_m <= hi_r + 1000)]
        shifts, strips = detect_shifts(in_range, RELATED_TYPES, ROLE_ORDER) if self.cfg.get("struct_align", True) else ([], [])
        smap = ShiftMap(shifts)
        project.meta["_shiftmap"] = smap
        project.meta["_alignment"] = {"shifts": shifts, "strips": strips}
        ech = smap.of
        clusters = build_register(project, self.cfg.get("struct_window_m"), shifts=smap)
        stale, out = self._stale_sheets(project, clusters)
        if stale:
            clusters = build_register(project, self.cfg.get("struct_window_m"), exclude_sheets=set(stale), shifts=smap)
        project.meta["superseded_sheets"] = [[d, s] for d, s in stale]
        out += self._shift_findings(shifts, clusters)
        roles = active_roles(project)
        typed: dict[tuple, int] = defaultdict(int)
        for c in clusters:
            for role in {r.role for r in c["records"]}:
                typed[(role, c["stype"])] += 1
        explained: set[tuple] = set()  # (twin cluster key, role) whose omission is a type difference, not a gap
        for c in clusters:
            present = {r.role for r in c["records"]}
            if len(present) == 1 and (tw := _type_twin(c, clusters, self.cfg["window_m"])) is not None:
                twin = next(o for o in clusters if o["records"] is tw[0])
                explained.add((twin["key"], next(iter(present))))
        req_cl = declared_clearances(project)
        code_cl = geo_rules()["vertical_clearance_m"]
        tol, major = self.cfg["chainage_tolerance_m"], self.cfg["chainage_major_m"]
        for c in clusters:
            st, key, recs = c["stype"], c["key"], c["records"]
            tname = TYPE_LABEL.get(st, st)
            ev = sorted((r.source for r in recs), key=lambda s: 0 if "schedule" in s.document.lower() else 1)[:4]
            present = {r.role for r in recs}
            if any(re.search(r"existing\s+ch", r.source.quote or "", re.I) for r in recs):
                present_existing = True  # listed by its existing chainage: the drawings show design chainages
            else:
                present_existing = False
            # 1. omissions. A structure read from one document only: one observation, or a type difference.
            if len(present) == 1:
                only = next(iter(present))
                others = [r for r in ROLE_ORDER if r in roles and r != only and typed.get((r, st), 0) >= (2 if r == "report" else 1)]
                if not others:
                    continue
                twin = _type_twin(c, clusters, self.cfg["window_m"])
                if twin is not None:
                    tw_recs, tw_type = twin
                    out.append(make_finding(
                        "TS-STRUCT-TYPE", title=f"{fch(c['anchor'])}: {tname} in the {ROLE_LABEL[only]}, {TYPE_LABEL.get(tw_type, tw_type)} elsewhere",
                        explanation=(f"The {ROLE_LABEL[only]} describes the structure at {fch(c['anchor'])} as a {tname.lower()}; "
                                     f"{', '.join(sorted({ROLE_LABEL[r.role] for r in tw_recs}))} describe a "
                                     f"{TYPE_LABEL.get(tw_type, tw_type).lower()} at {fch(tw_recs[0].chainage_m)}."),
                        formula=f"type({ROLE_LABEL[only]}) = {st} ≠ {tw_type}", evidence=[recs[0].source] + [r.source for r in tw_recs[:2]],
                        location=key, line_key=f"{key}:type",
                        data={"structure_key": key, **_obs("One structure type in all documents", f"{tname} vs {TYPE_LABEL.get(tw_type, tw_type)}",
                                                          "Cross-document consistency", "Confirm the structure type and correct the inconsistent document (design and cost differ by type).")}))
                    continue
                sev = "MINOR" if only == "estimate" else "MAJOR"
                srcs = "; ".join(sorted({f"sheet '{r.source.sheet}'" if r.source.sheet else f"p.{r.source.page}" for r in recs}))
                out.append(make_finding(
                    "TS-STRUCT-MISSING", severity=sev,
                    title=f"{tname} at {fch(c['anchor'])} appears only in the {ROLE_LABEL[only]}",
                    explanation=(f"Only the {ROLE_LABEL[only]} ({srcs}) lists a {tname.lower()} at {fch(c['anchor'])}; it is not in the "
                                 f"{', '.join(ROLE_LABEL[r] for r in others)}."
                                 + (" If the estimate sheet is superseded it should be removed; if the structure is intended, it is missing from the "
                                    "contract scope and drawings." if only == "estimate" else "")),
                    formula=f"match({tname}, {fch(c['anchor'])} ± {type_window(st, self.cfg['window_m']):g} m) found only in {ROLE_LABEL[only]}",
                    evidence=ev, location=f"{key}:only-{only}", line_key=f"{key}:only",
                    data={"structure_key": key, "role_missing": ",".join(others), **_obs(
                        "Each structure shown consistently in Schedule B, DPR, drawings and estimate",
                        f"Only in {ROLE_LABEL[only]}", "Completeness / consistency of DPR deliverables",
                        f"Confirm whether the {tname.lower()} at {fch(c['anchor'])} is part of the project and correct the documents.")}))
                continue
            for role in ROLE_ORDER:
                if role not in roles or role in present or (role == "gad" and st not in GAD_TYPES):
                    continue
                if present_existing and role in ("plan_profile", "gad"):
                    continue
                if (key, role) in explained:
                    continue
                if typed.get((role, st), 0) < (2 if role == "report" else 1):
                    continue  # this document does not list structures of this type (e.g. a report giving only counts)
                where = ", ".join(sorted({ROLE_LABEL[r] for r in present}))
                sev = "CRITICAL" if role == "schedule" else "MAJOR"
                if role == "schedule" and present <= {"estimate"}:
                    sev = "MINOR"  # only an estimate sheet lists it: possibly a superseded sheet – confirm, not a scope gap
                out.append(make_finding(
                    "TS-STRUCT-MISSING", severity=sev,
                    title=f"{tname} at {fch(c['anchor'])} not found in the {ROLE_LABEL[role]}",
                    explanation=(f"The {tname.lower()} at {fch(c['anchor'])} appears in: {where}. No {tname.lower()} within "
                                 f"±{type_window(st, self.cfg['window_m']):g} m of this chainage was found in the {ROLE_LABEL[role]}."
                                 + (" Schedule B defines the contractual scope; a structure outside it is not part of the bid scope."
                                    if role == "schedule" else "")),
                    formula=f"match({tname}, {fch(c['anchor'])} ± {type_window(st, self.cfg['window_m']):g} m) in {ROLE_LABEL[role]} = none",
                    evidence=ev, location=f"{key}:{role}", line_key=f"{key}:{role}",
                    data={"structure_key": key, "role_missing": role, **_obs(
                        f"Structure to be shown consistently in Schedule B, DPR, drawings{', GAD' if st in GAD_TYPES else ''} and estimate",
                        f"Present in {where}; absent from {ROLE_LABEL[role]}",
                        "Completeness / consistency of DPR deliverables (Manual of Specifications & Standards, Schedule B)",
                        f"Consultant to add the {tname.lower()} to the {ROLE_LABEL[role]} or confirm it is deleted from all documents.")}))
            # 2. chainage (a record on a systematically shifted stretch is compared at its corrected chainage)
            devs = [(abs(ech(r) - c["anchor"]), r) for r in recs]
            worst, wr = max(devs, key=lambda x: x[0])
            if worst > tol:
                anchor_src = next((r for r in recs if r.role == "schedule"), recs[0])
                shifted = ech(wr) != wr.chainage_m
                out.append(make_finding(
                    "TS-STRUCT-CHAINAGE", severity="MAJOR" if worst > major else "MINOR",
                    title=f"{tname} chainage differs by {worst:.0f} m ({fch(anchor_src.chainage_m)} vs {fch(ech(wr))})",
                    explanation=(f"{ROLE_LABEL[anchor_src.role]} places the {tname.lower()} at {fch(anchor_src.chainage_m)}; "
                                 f"the {ROLE_LABEL[wr.role]} places it at {fch(wr.chainage_m)}"
                                 + (f" ({fch(ech(wr))} after correcting the stretch's systematic {wr.chainage_m - ech(wr):+.0f} m offset)." if shifted else ".")),
                    formula=f"|{ech(wr):.0f} − {anchor_src.chainage_m:.0f}| = {worst:.0f} m > tolerance {tol:g} m",
                    evidence=[anchor_src.source, wr.source], location=key, line_key=f"{key}:ch",
                    data={"structure_key": key, **_obs(f"Same design chainage in all documents (tolerance {tol:g} m)",
                                                      f"{fch(anchor_src.chainage_m)} vs {fch(wr.chainage_m)}",
                                                      "Cross-document consistency", "Confirm the design chainage and correct the inconsistent document(s).")}))
            # 3. span arrangement
            spans = defaultdict(list)
            for r in recs:
                if r.span_text:
                    spans[r.span_text].append(r)
            if len(spans) == 2 and _span_part_of(*spans.keys()):
                spans = {}  # a drawing label showing only part of a multi-span arrangement ('4x35' of '4x35 + 8x30')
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
        for f in out:  # cite the schedule section and the IRC clause printed with the table
            src = next((e for e in f.evidence if project.doc_roles.get(e.document) == "schedule" and e.page), None)
            if src is not None and (ref := schedule_clause(project, src)):
                f.data["code_ref"] = ref + ("; " + f.data["code_ref"] if f.data.get("code_ref") and "Schedule B (" not in f.data["code_ref"] else "")
        return out

    @staticmethod
    def _shift_findings(shifts: list[dict], clusters: list[dict]) -> list[Finding]:
        """One observation per systematically offset stretch (see inference/align.py)."""
        out = []
        where = {id(r): c["key"] for c in clusters for r in c["records"]}
        for s in shifts:
            keys = []
            for m in s["members"]:
                k = next((where[id(r)] for c in clusters for r in c["records"]
                          if r.source == m["source"] and abs(r.chainage_m - m["doc_m"]) < 0.01), None)
                if k and k not in keys:
                    keys.append(k)
            doc = s["document"] + (f" › {s['sheet']}" if s["sheet"] else "")
            listed = "; ".join(f"{TYPE_LABEL.get(m['stype'], m['stype'])} {fch(m['ref_m'])} → {fch(m['doc_m'])}" for m in s["members"][:12])
            more = f" and {len(s['members']) - 12} more" if len(s["members"]) > 12 else ""
            out.append(make_finding(
                "TS-CHAINAGE-SHIFT",
                title=f"{ROLE_LABEL.get(s['role'], s['role'])}: {s['n']} structures from {fch(s['from_m'])} to {fch(s['to_m'])} are all offset by {s['offset_m']:+.0f} m",
                explanation=(f"Aligning the sequence of structures in {doc} with Schedule B along the road shows one constant chainage offset "
                             f"of {s['offset_m']:+.0f} m (median absolute deviation {s['mad_m']:.1f} m) over {s['n']} consecutive structures: "
                             f"{listed}{more}. A common offset points to one cause – a chainage equation not applied, or the stretch drawn on "
                             f"another chainage system – rather than {s['n']} separate errors. The structures are compared at their corrected "
                             f"chainage elsewhere in this review."),
                formula=(f"Needleman–Wunsch alignment to Schedule B; optimal partition of the offsets: median Δ = {s['offset_m']:+.1f} m, "
                         f"MAD = {s['mad_m']:.1f} m, n = {s['n']}"),
                evidence=[m["source"] for m in s["members"][:4]], location=f"shift:{s['role']}:{int(round(s['offset_m']))}",
                line_key=f"shift:{doc}:{int(round(s['from_m']))}",
                data={"structure_keys": keys, "shift": {k: v for k, v in s.items() if k != "members"},
                      **_obs("One chainage system across Schedule B, the report, the drawings and the estimate",
                             f"{s['offset_m']:+.0f} m offset on {s['n']} structures", "Cross-document consistency (chainage)",
                             f"Confirm the chainage system used in {doc} for {fch(s['from_m'])}–{fch(s['to_m'])} and correct the labels "
                             "(or record the chainage equation).")}))
        return out

    def _stale_sheets(self, project: Project, clusters: list[dict]) -> tuple[list[tuple], list[Finding]]:
        """A workbook sheet where three or more structures are found in no other document (or with another type) is
        probably a superseded working sheet. It becomes one observation and is left out of the comparisons."""
        per_sheet: dict[tuple, list] = defaultdict(list)
        for c in clusters:
            roles = {r.role for r in c["records"]}
            for r in c["records"]:
                if r.source.sheet and roles == {r.role}:
                    per_sheet[(r.source.document, r.source.sheet)].append((c, r))
        stale, out = [], []
        for (doc, sheet), items in sorted(per_sheet.items()):
            listed = sum(1 for s in project.structures if s.source.document == doc and s.source.sheet == sheet)
            if len(items) < 3 or len(items) < 0.5 * listed:
                continue  # a current sheet with a few differences: reported structure by structure
            stale.append((doc, sheet))
            lines = "; ".join(f"{TYPE_LABEL.get(c['stype'], c['stype'])} {fch(r.chainage_m)}" + (f" ({_span_disp(r.span_text)} m)" if r.span_text else "")
                              for c, r in sorted(items, key=lambda x: x[1].chainage_m))
            out.append(make_finding(
                "TS-STRUCT-MISSING", severity="MINOR",
                title=f"Estimate sheet '{sheet}': {len(items)} of {listed} structures are in no other document – sheet may be superseded",
                explanation=(f"{len(items)} structures listed on sheet '{sheet}' of {doc} are not in Schedule B, the DPR or the drawings "
                             f"at that chainage: {lines}. Either the sheet is superseded and should be removed from the estimate, or these "
                             "structures are missing from the contract scope and drawings."),
                formula=f"{len(items)} structures with no match in any other document", evidence=[r.source for _, r in items[:4]],
                location=f"sheet:{sheet}", line_key=f"sheet:{doc}:{sheet}",
                data=_obs("Estimate sheets consistent with Schedule B and the drawings", f"{len(items)} unmatched structures on '{sheet}'",
                          "Consistency of the cost estimate with the contract schedule",
                          f"Remove the superseded sheet '{sheet}' or reconcile it with Schedule B and the drawings; confirm it does not feed the abstract.")))
        return stale, out

    def _counts(self, project: Project) -> list[Finding]:
        """Summary counts ('Box Culverts | 94 Nos.') against each other and against the number of structures listed
        in Schedule B. One observation per structure type."""
        out = []
        listed: dict[str, int] = defaultdict(int)
        sched_active = "schedule" in active_roles(project)
        for c in build_register(project):
            if any(r.role == "schedule" for r in c["records"]):
                listed[c["stype"]] += 1  # (stale estimate sheets cannot affect Schedule B rows)
        by_type: dict[str, list] = defaultdict(list)
        for cs in project.counts:
            if cs.role in ("schedule", "report"):
                by_type[cs.stype].append(cs)
        for st, stmts in sorted(by_type.items()):
            vals = {s.count for s in stmts}
            tname = TYPE_LABEL.get(st, st)
            if len(vals) > 1:
                a = min(stmts, key=lambda s: s.count)
                b = max(stmts, key=lambda s: s.count)
                out.append(make_finding(
                    "TS-STRUCT-COUNT", title=f"{tname}s: {a.count} in {a.source.document} vs {b.count} in {b.source.document}",
                    explanation=f"Summary tables state different numbers of {tname.lower()}s: {a.count} ({a.source.document} p.{a.source.page}) and {b.count} ({b.source.document} p.{b.source.page}).",
                    formula=f"{a.count} ≠ {b.count}", evidence=[a.source, b.source], location=st, line_key=f"count:{st}",
                    data=_obs("One number of each structure type across the DPR and Schedule B", f"{a.count} vs {b.count}",
                              "Consistency of DPR and Schedule B", "Reconcile the structure counts and correct the summary that is wrong.")))
                continue
            n = stmts[0].count
            if sched_active and st in listed and listed[st] != n and abs(listed[st] - n) <= max(3, n):
                s0 = stmts[0]
                out.append(make_finding(
                    "TS-STRUCT-COUNT",
                    title=f"{tname}s: summary says {n}, {listed[st]} read from the Schedule B lists",
                    explanation=(f"{s0.source.document} p.{s0.source.page} states {n}; {listed[st]} {tname.lower()}s were read from the "
                                 "Schedule B structure lists. Either a list and the summary disagree, or a row could not be read – check the list."),
                    formula=f"{n} ≠ {listed[st]}", evidence=[s0.source], location=st, line_key=f"count:{st}",
                    data=_obs("Summary counts equal the listed structures", f"{n} stated vs {listed[st]} listed",
                              "Internal consistency of Schedule B", "Confirm against the structure list.")))
        return out


# ------------------------------------------------------------------------------------------ geometry
def min_radius(v_kmph: float) -> float:
    g = geo_rules()["min_radius"]
    r = v_kmph ** 2 / (127 * (g["e_max"] + g["f"]))
    step = g["round_to_m"]
    return math.ceil(r / step) * step


def _covered(a: float, b: float, stretches: list, tol: float = 20.0) -> bool:
    """True when [a, b] (a point when a == b) lies inside the union of the stretches (± tol m)."""
    pos = a
    for s in sorted(stretches, key=lambda s: s.from_m):
        if s.to_m < pos - tol:
            continue
        if s.from_m - tol > pos:
            break
        pos = max(pos, s.to_m)
        if pos + tol >= b:
            return True
    return False


class GeometryCheck:
    name = "Geometric design"

    def __init__(self, overrides: dict | None = None):
        self.ov = overrides or {}

    def run(self, project: Project) -> list[Finding]:
        out: list[Finding] = []
        g = geo_rules()
        ds = declared_design_speed(project)
        proj_v, v_src = (ds if ds else (None, None))
        refs = [c for c in project.curves if c.role in ("alignment", "report", "schedule", "estimate", "other")]
        drawn = [c for c in project.curves if c.role == "plan_profile"]
        if not refs:
            refs, drawn = drawn, []
        slow = [s for s in project.speed_stretches if proj_v and s.speed_kmph < proj_v]
        seen: set[str] = set()
        for c in sorted(refs, key=lambda c: (c.chainage_m or 0, c.curve_id)):
            cid = c.curve_id
            if cid in seen:
                continue
            seen.add(cid)
            a, b = (c.from_m, c.to_m) if c.from_m is not None else (c.chainage_m, c.chainage_m)
            where = f"{fch(a)}–{fch(b)}" if c.from_m is not None else fch(c.chainage_m)
            twins = [d for d in drawn if (d.curve_id == cid) or (d.chainage_m is not None and a is not None and
                                                               a - 50 <= d.chainage_m <= b + 50)]
            ev = [c.source] + [d.source for d in twins[:1]]
            v = c.design_speed_kmph or proj_v
            if v:
                rmin = min_radius(v)
                if c.radius_m < rmin:
                    mr = g["min_radius"]
                    out.append(make_finding(
                        "TS-CURVE-RADIUS", title=f"{cid} ({where}): radius {c.radius_m:g} m below {rmin:g} m for {v:g} km/h",
                        explanation=(f"Minimum radius for {v:g} km/h from {mr['formula']} with e = {mr['e_max'] * 100:g} %, f = {mr['f']} "
                                     f"is {rmin:g} m ({mr['standard']}; {mr['status']})."),
                        formula=f"{v:g}² / (127 × ({mr['e_max']} + {mr['f']})) = {v ** 2 / (127 * (mr['e_max'] + mr['f'])):.1f} → {rmin:g} m > {c.radius_m:g} m",
                        evidence=ev, location=cid, line_key=f"curve:{cid}:r",
                        data=_obs(f"Radius ≥ {rmin:g} m for {v:g} km/h", f"R = {c.radius_m:g} m", f"{mr['standard']} – {mr['clause']} [{mr['status']}]",
                                  "Improve the curve geometry or reduce the design speed with an approved speed-restriction / relaxation.")))
            if proj_v and c.design_speed_kmph and c.design_speed_kmph < proj_v:
                inside = bool(slow) and _covered(a, b, slow)
                if not inside:
                    docs = sorted({s.source.document for s in slow})
                    meets = c.radius_m >= min_radius(proj_v)
                    out.append(make_finding(
                        "TS-CURVE-SPEED", severity="ADVISORY" if meets else "MAJOR", title=f"{cid} ({where}): designed for {c.design_speed_kmph:g} km/h against {proj_v:g} km/h"
                                                + (" outside the listed restricted-speed stretches" if slow else ""),
                        explanation=(f"The project design speed is {proj_v:g} km/h ({v_src.document}). "
                                     + (f"Lower design speeds are permitted only in the stretches listed in {', '.join(docs)}; this curve is not inside any of them."
                                        if slow else f"This curve is designed for {c.design_speed_kmph:g} km/h and no restricted-speed stretch is listed.")
                                     + (f" Its radius ({c.radius_m:g} m) already meets the {min_radius(proj_v):g} m minimum for {proj_v:g} km/h, so this is a "
                                        "labelling inconsistency in the design-speed assignment rather than a geometric deficiency." if meets else "")),
                        formula=f"{c.design_speed_kmph:g} < {proj_v:g}; [{a:.0f}, {b:.0f}] ⊄ restricted stretches",
                        evidence=[c.source, v_src] + ([slow[0].source] if slow else []), location=cid, line_key=f"curve:{cid}:v",
                        data=_obs(f"Design speed {proj_v:g} km/h, or a listed restricted-speed stretch", f"{c.design_speed_kmph:g} km/h at {where}",
                                  f"Project design speed ({v_src.document})" + (f"; restricted stretches in {', '.join(docs)}" if slow else ""),
                                  "Add the stretch to the restricted-speed list (Schedule B / D) with justification, or redesign for the project design speed.")))
            for d in twins:
                if abs(d.radius_m - c.radius_m) > max(1.0, 0.005 * c.radius_m):
                    out.append(make_finding(
                        "TS-CURVE-MISMATCH", title=f"{cid}: radius {c.radius_m:g} m ({c.source.document}) vs {d.radius_m:g} m ({d.source.document})",
                        explanation="The same horizontal curve has different radii in the alignment/design report and the drawings.",
                        formula=f"|{d.radius_m:g} − {c.radius_m:g}| = {abs(d.radius_m - c.radius_m):g} m", evidence=[c.source, d.source],
                        location=cid, line_key=f"curve:{cid}:mm",
                        data=_obs("Same curve radius in the report and drawings", f"{c.radius_m:g} m vs {d.radius_m:g} m", "Cross-document consistency",
                                  "Confirm the adopted radius and correct the curve table or plan & profile.")))
                    break
            emax = g["max_superelevation_pct"]
            if c.superelevation_pct is not None and c.superelevation_pct > emax["value"] + 1e-6:
                out.append(make_finding(
                    "TS-SUPERELEVATION", title=f"{cid}: superelevation {c.superelevation_pct:g} % exceeds {emax['value']:g} %",
                    explanation=f"{emax['standard']} – {emax['clause']} [{emax['status']}].", formula=f"{c.superelevation_pct:g} > {emax['value']:g}",
                    evidence=[c.source], location=cid, line_key=f"curve:{cid}:e",
                    data=_obs(f"e ≤ {emax['value']:g} %", f"{c.superelevation_pct:g} %", emax["standard"], "Revise the superelevation design.")))
        out += self._speed_lists(project, proj_v)
        out += self._gradients(project)
        return out

    @staticmethod
    def _speed_lists(project: Project, proj_v: float | None) -> list[Finding]:
        """Restricted-speed stretches stated in one document must appear in the others that list such stretches."""
        out = []
        by_doc: dict[str, list] = defaultdict(list)
        for s in project.speed_stretches:
            if proj_v is None or s.speed_kmph < proj_v:
                by_doc[s.source.document].append(s)
        docs = [d for d, ss in by_doc.items() if len(ss) >= 3]
        # the authoritative list of restricted-speed sections is Schedule D when present (Schedule B refers to it)
        authority = [d for d in docs if project.doc_roles.get(d) == "schedule_d"]
        for da in docs:
            for db in (authority or docs):
                if da == db:
                    continue
                for s in by_doc[da]:
                    if not _covered(s.from_m, s.to_m, by_doc[db]):
                        out.append(make_finding(
                            "TS-SPEED-STRETCH", title=f"{s.speed_kmph:g} km/h stretch {fch(s.from_m)}–{fch(s.to_m)} in {da} is not listed in {db}",
                            explanation=(f"{da} restricts the design speed to {s.speed_kmph:g} km/h from {fch(s.from_m)} to {fch(s.to_m)}; "
                                         f"{db} lists the restricted-speed stretches but does not include this one."),
                            formula=f"[{s.from_m:.0f}, {s.to_m:.0f}] ⊄ stretches({db})",
                            evidence=[s.source, min(by_doc[db], key=lambda x: min(abs(x.from_m - s.from_m), abs(x.to_m - s.to_m))).source],
                            location=f"{int(s.from_m)}-{int(s.to_m)}", line_key=f"speed:{da}:{int(s.from_m)}",
                            data=_obs("Same restricted-speed stretches in all contract schedules", f"{s.speed_kmph:g} km/h stretch only in {da}",
                                      "Consistency of Schedules B and D", "Add the stretch to the other schedule or remove the restriction.")))
        return out

    @staticmethod
    def _gradients(project: Project) -> list[Finding]:
        out = []
        gr = geo_rules()["gradient"]
        seen = set()
        ruling: list = []
        for gd in project.gradients:
            k = (int(gd.from_m), int(gd.to_m))
            if k in seen:
                continue
            seen.add(k)
            a = round(abs(gd.gradient_pct), 2)  # 3.302 % is the designer's 3.30 %
            if a > gr["limiting_pct"] + 1e-9:
                sev, req = "MAJOR", f"|gradient| ≤ {gr['limiting_pct']} % (limiting)"
            elif a > gr["ruling_pct"] + 1e-9:
                ruling.append(gd)
                continue
            else:
                continue
            out.append(make_finding(
                "TS-GRADIENT", severity=sev, title=f"Gradient {gd.gradient_pct:+.2f} % from {fch(gd.from_m)} to {fch(gd.to_m)}",
                explanation=f"{gr['standard']} – {gr['clause']} [{gr['status']}]: ruling {gr['ruling_pct']} %, limiting {gr['limiting_pct']} %.",
                formula=f"|{gd.gradient_pct:+.2f}| > {gr['limiting_pct'] if sev == 'MAJOR' else gr['ruling_pct']} %",
                evidence=[gd.source], location=f"{k[0]}-{k[1]}", line_key=f"grad:{k[0]}",
                data=_obs(req, f"{gd.gradient_pct:+.2f} %", f"{gr['standard']} – {gr['clause']} [{gr['status']}]",
                          "Flatten the vertical profile or record the justification and approval for the steeper grade.")))
        if ruling:  # grades between ruling and limiting are permitted with justification: one advisory for all of them
            ruling.sort(key=lambda g: -abs(g.gradient_pct))
            steep = ruling[0]
            out.append(make_finding(
                "TS-GRADIENT", severity="ADVISORY",
                title=f"{len(ruling)} grade(s) steeper than the {gr['ruling_pct']} % ruling gradient (steepest {steep.gradient_pct:+.2f} % at {fch(steep.from_m)})",
                explanation=(f"{gr['standard']} – {gr['clause']} [{gr['status']}]: grades above the ruling {gr['ruling_pct']} % and up to the "
                             f"limiting {gr['limiting_pct']} % need justification. Stretches: "
                             + "; ".join(f"{fch(g.from_m)}–{fch(g.to_m)} {g.gradient_pct:+.2f} %" for g in sorted(ruling, key=lambda g: g.from_m))),
                formula=f"{gr['ruling_pct']} % < |g| ≤ {gr['limiting_pct']} % for {len(ruling)} grade(s)",
                evidence=[g.source for g in ruling[:3]], location="ruling", line_key="grad:ruling",
                data=_obs(f"|gradient| ≤ {gr['ruling_pct']} % (ruling), ≤ {gr['limiting_pct']} % with justification",
                          f"{len(ruling)} grades between {gr['ruling_pct']} % and {gr['limiting_pct']} %",
                          f"{gr['standard']} – {gr['clause']} [{gr['status']}]", "Record the justification for each steeper grade in the design report.")))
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
