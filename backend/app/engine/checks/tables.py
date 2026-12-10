"""Linear-item tables in contract schedules and reports (drains, barriers, walls, service roads, TCS, speed stretches …).

TS-TABLE-ARITH  row arithmetic and table totals:
                * a side length (LHS / RHS) longer than the stretch it is given for (From–To);
                * a row total that is not LHS + RHS;
                * a 'Total' / 'Sub Total' row that is not the sum of a column of a complete table (serial numbers 1…n,
                  no gaps, so a table split by an unread page is never summed).
TS-TCS-REF      a TCS type quoted in another table (e.g. a drain or service-road row) that is not the TCS the TCS
                schedule assigns to that stretch.
"""
from __future__ import annotations

import re
from typing import Any

from app.engine.checks.base import make_finding
from app.engine.extract.technical import HEADING_RX, TCS_RX, _cells, _src, chainages, merged_rows
from app.engine.models import Finding, Project

NUM_RX = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*$")
SERIAL_RX = re.compile(r"^\s*0?(\d{1,3})\b")
ROLES = ("schedule", "schedule_d", "report")


def fch(m: float) -> str:
    km, rem = divmod(int(round(m)), 1000)
    return f"Km {km}+{rem:03d}"


def _obs(req: str, found: str, ref: str, action: str) -> dict[str, str]:
    return {"requirement": req, "value_found": found, "code_ref": ref, "action": action}


def norm_tcs(t: str) -> str:
    return re.sub(r"[\s\-–()]", "", t).upper().replace("TCS", "")


class TableCheck:
    name = "Schedule tables"

    def __init__(self, overrides: dict | None = None):
        pass

    def run(self, project: Project) -> list[Finding]:
        out: list[Finding] = []
        tcs = [s for s in project.tcs_segments if s.role == "tcs"] or [s for s in project.tcs_segments if s.role == "schedule"]
        for doc in project.documents:
            role = project.doc_roles.get(doc.name)
            if role not in ROLES:
                continue
            block: list[dict[str, Any]] = []
            ctx = ""
            for page in doc.pages:
                rows = merged_rows(page.rows)
                for idx, (rn, row) in enumerate(rows):
                    chs = chainages(row)
                    cells = _cells(row)
                    if len(chs) == 2 and chs[1] > chs[0]:
                        k = max(j for j, c in enumerate(cells) if chainages(c))
                        # numeric cells in column order; '-' is an empty side (0) so columns stay aligned
                        vals = [float(m.group(1)) if (m := NUM_RX.match(c)) else 0.0 for c in cells[k + 1:]
                                if NUM_RX.match(c) or c.strip() in ("-", "–", "Nil")]
                        rec = {"a": chs[0], "b": chs[1], "vals": vals, "row": row, "src": _src(doc, page, row, row=rn), "cells": cells[k + 1:]}
                        block.append(rec)
                        out += self._row_checks(rec, ctx)
                        if tcs and role != "tcs" and not re.search(r"typical\s+cross|tcs\s*no", ctx, re.I):
                            out += self._tcs_ref(rec, tcs)
                        continue
                    low = row.lower()
                    if re.search(r"\btotal\b", low) and block:
                        out += self._total(block, row, cells, _src(doc, page, row, row=rn))
                        if "sub" not in low:
                            block = []
                        continue
                    if HEADING_RX.match(row) and not chs and len(row) > 8:
                        block, ctx = [], row
                    elif not chs:
                        ctx = (ctx + " " + row)[-400:]
        return out

    # -- row level ----------------------------------------------------------------------------------------------
    @staticmethod
    def _row_checks(rec: dict, ctx: str) -> list[Finding]:
        out = []
        a, b, vals = rec["a"], rec["b"], rec["vals"]
        stretch = b - a
        sides = [v for v in vals[:2] if v >= 10]
        if not re.search(r"lhs|rhs|length", ctx, re.I) or not sides:
            return out
        over = [v for v in sides if v > stretch + max(2.0, 0.01 * stretch)]
        if over and not any(abs(v - stretch) <= 2 for v in vals):
            out.append(make_finding(
                "TS-TABLE-ARITH", title=f"{fch(a)}–{fch(b)}: length {over[0]:g} m stated for a {stretch:g} m stretch",
                explanation=(f"The row gives {over[0]:g} m on one side for the stretch {fch(a)}–{fch(b)}, which is only {stretch:g} m long. "
                             "A length on one side cannot exceed its stretch."),
                formula=f"{over[0]:g} > {b:.0f} − {a:.0f} = {stretch:g}", evidence=[rec["src"]],
                location=f"row:{int(a)}-{int(b)}:len", line_key=f"tab:{rec['src'].document}:{int(a)}:{int(b)}:len",
                data=_obs("Side length ≤ stretch length (To − From)", f"{over[0]:g} m for {stretch:g} m",
                          "Internal consistency of the schedule table", "Correct the chainages or the length.")))
        if len(vals) >= 3 and re.search(r"total", ctx, re.I):
            l, r, tot = vals[0], vals[1], vals[-1]
            if l >= 10 and r >= 10 and tot >= 10 and abs(tot - (l + r)) > 1 and abs(tot - l) > 1:
                out.append(make_finding(
                    "TS-TABLE-ARITH", title=f"{fch(a)}–{fch(b)}: total {tot:g} m is not LHS {l:g} + RHS {r:g}",
                    explanation=f"The row's total length should be the sum of the two sides: {l:g} + {r:g} = {l + r:g} m; the table states {tot:g} m.",
                    formula=f"{l:g} + {r:g} = {l + r:g} ≠ {tot:g}", evidence=[rec["src"]],
                    location=f"row:{int(a)}-{int(b)}:total", line_key=f"tab:{rec['src'].document}:{int(a)}:{int(b)}:tot",
                    data=_obs("Row total = LHS + RHS", f"{tot:g} m stated, {l + r:g} m computed", "Arithmetic of the schedule table",
                              "Correct the row total and the table total that depends on it.")))
        return out

    # -- table totals ------------------------------------------------------------------------------------------
    @staticmethod
    def _total(block: list[dict], row: str, cells: list[str], src) -> list[Finding]:
        serials = [int(m.group(1)) for r in block if (m := SERIAL_RX.match(r["row"]))]
        if not serials or serials[0] != 1 or serials != list(range(1, len(serials) + 1)) or len(serials) != len(block):
            return []  # not a complete, gap-free table: never summed
        label = row.lower()
        if not re.search(r"length|sub\s*-?\s*total", label):
            return []  # only length totals: other 'TOTAL' rows mix units and counts
        stated = [float(m.group(1)) for c in cells if (m := NUM_RX.match(c))]
        if not stated:
            return []
        if "sub" not in label:
            stated = stated[:1]
        first = sum(r["vals"][0] for r in block if r["vals"])
        second = sum(r["vals"][1] for r in block if len(r["vals"]) > 1)
        last = sum(r["vals"][-1] for r in block if r["vals"])
        stretches = sum(r["b"] - r["a"] for r in block)
        cands = [first, second, last, first + second, stretches]
        out = []
        for i, t in enumerate(stated):
            ok = any(abs(t - c) <= max(1.0, 0.0005 * c) or abs(t * 1000 - c) <= max(1.0, 0.0005 * c) for c in cands if c)
            if ok:
                continue
            # sub-total rows list one figure per side; compare the i-th figure with the i-th column
            col = [first, second][i] if "sub" in row.lower() and i < 2 else None
            best = col if col is not None else min((c for c in cands if c), key=lambda c: abs(c - t))
            out.append(make_finding(
                "TS-TABLE-ARITH", severity="MINOR" if abs(t - best) > 0.01 * best else "ADVISORY",
                title=f"Table total {t:g} m does not match its rows ({best:g} m)",
                explanation=(f"'{row.strip()[:80]}' states {t:g}. The {len(block)} rows of the table ({fch(block[0]['a'])} … {fch(block[-1]['b'])}) "
                             f"add up to {best:g} m (difference {t - best:+g} m)."),
                formula=f"Σ rows = {best:g} ≠ {t:g}", evidence=[src, block[0]["src"]],
                location=f"total:{int(block[0]['a'])}:{i}", line_key=f"tab:{src.document}:{src.page}:{int(block[0]['a'])}:{i}",
                data=_obs("Table total = sum of its rows", f"{t:g} stated, {best:g} computed", "Arithmetic of the schedule table",
                          "Correct the total (and any quantity derived from it).")))
        return out

    # -- TCS references -----------------------------------------------------------------------------------------
    @staticmethod
    def _tcs_ref(rec: dict, tcs: list) -> list[Finding]:
        m = TCS_RX.search(rec["row"])
        if not m or "TCS" not in m.group(1).upper():
            return []
        want = norm_tcs(m.group(1))
        a, b = rec["a"], rec["b"]
        have = [s for s in tcs if s.from_m < b - 1 and s.to_m > a + 1]
        types = {norm_tcs(s.tcs_type) for s in have}
        if not have or any(t == want or t.startswith(want) or want.startswith(t) for t in types):
            return []
        sched = ", ".join(f"{s.tcs_type} ({fch(s.from_m)}–{fch(s.to_m)})" for s in have[:4])
        return [make_finding(
            "TS-TCS-REF", title=f"{fch(a)}–{fch(b)}: table refers to {m.group(1)}, the TCS schedule has {', '.join(sorted({s.tcs_type for s in have}))}",
            explanation=f"The row assigns {m.group(1)} to {fch(a)}–{fch(b)}; the TCS schedule assigns {sched}.",
            formula=f"{m.group(1)} ∉ TCS({fch(a)}–{fch(b)})", evidence=[rec["src"], have[0].source],
            location=f"tcsref:{int(a)}-{int(b)}", line_key=f"tcsref:{rec['src'].document}:{int(a)}",
            data=_obs("Cross-section references agree with the TCS schedule", f"{m.group(1)} vs {', '.join(sorted({s.tcs_type for s in have}))}",
                      "Consistency of Schedule B tables with the TCS schedule", "Correct the TCS reference or the TCS schedule."))]
