"""Deterministic extraction of technical-schedule records from every document in a DPR pack.

Produces, each with a page/row-anchored SourceRef and the exact quote:
  * StructureRecord  – bridges, underpasses, culverts … (type, chainage, span arrangement, clearance, length)
  * CurveRecord      – horizontal curves (radius, design speed, superelevation, start/end chainage)
  * GradientRecord   – vertical gradients between two chainages
  * TcsSegment       – typical cross-section applicability (from–to chainage, TCS type)
  * SpeedStretch     – stretches where the design speed is restricted (e.g. 80 km/h)
  * CountStatement   – summary counts such as "Box Culverts | 94 Nos."

Documents are first given a *role* (schedule / report / plan_profile / gad / estimate / tcs / other) from the file
name and first-page text. Tables are read from visual rows (cells joined by " | "), drawings from text blocks,
general arrangement drawings page by page, workbooks row by row with their header row giving column meaning.

Layouts handled (all seen in practice): spans split over cells ("1 | x | 3.0"), "1@20", "1 NO. x 20", spans
followed by widths ("3 x 30 | 90 | 2 x 12.775" -> 3x30), multi-part spans ("4x30 + 4x35 + 4x30"), table rows whose
chainage sits on its own line, numeric chainages in workbooks (117020), several chainage columns (existing /
design / reverse -> design), drawing labels "TYPE: HPC CHAINAGE: 117+335 SPAN: 1X1.2Øm", several labels in one
block, alignment reports (radius / stations / hand of arc / design speed / superelevation) and PVI tables.

Nothing is inferred that is not printed: a record carries only values found in its own row / block / sheet.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.engine.models import (CountStatement, CurveRecord, Document, GradientRecord, KValueRow, Page, Project, SourceRef,
                               SpeedStretch, StructureRecord, TcsSegment, VerticalCurveRecord)

# ------------------------------------------------------------------------------------------------ vocabulary
STRUCTURE_TYPES: list[tuple[str, str]] = [  # order matters: specific before generic
    ("lvup", r"\bLVUP\b|light\s+vehicular?\s+under\s*-?\s*pass"),
    ("svup", r"\bSVUP\b|small(?:er)?\s+vehicular?\s+under\s*-?\s*pass"),
    ("vup", r"\bVUP\b|vehicular?\s+under\s*-?\s*pass"),
    ("pup", r"\bPUP\b|\bCUP\b|pedestrian\s+under\s*-?\s*pass|cattle\s*/?\s*(?:pedestrian\s+)?under\s*-?\s*pass"),
    ("vop", r"\bVOP\b|vehicle\s+over\s*-?\s*pass"),
    ("fob", r"\bFOB\b|foot\s*-?\s*over\s*-?\s*bridge"),
    ("rob", r"\bROB\b|(?:road|rail(?:way)?)\s+over\s*-?\s*bridge"),
    ("flyover", r"fly\s*-?\s*over"),
    ("major_bridge", r"major\s+bridge|\bMJB\b"),
    ("minor_bridge", r"minor\s+bridge|\bMNB\b"),
    ("canal_syphon", r"s[hy]{1,3}ph?one?\b|s[iy]phon"),
    ("box_culvert", r"box\s+culvert"),
    ("pipe_culvert", r"pipe\s+culvert|\bHPC\b|hume\s+pipe"),
    ("slab_culvert", r"slab\s+culvert"),
    ("culvert", r"\bculverts?\b"),  # generic: resolved per row from the span (pipe ≤ 1.5 m, box otherwise)
]
_TYPE_RX = [(k, re.compile(rx, re.I)) for k, rx in STRUCTURE_TYPES]
TYPE_LABEL = {"lvup": "LVUP", "svup": "SVUP", "vup": "VUP", "pup": "PUP / CUP", "vop": "VOP", "fob": "FOB", "rob": "ROB",
              "flyover": "Flyover", "major_bridge": "Major bridge", "minor_bridge": "Minor bridge",
              "canal_syphon": "Canal syphon", "box_culvert": "Box culvert", "pipe_culvert": "Pipe culvert",
              "slab_culvert": "Slab culvert"}
# Types for which a general arrangement drawing is expected in a DPR drawing volume.
GAD_TYPES = {"lvup", "svup", "vup", "pup", "vop", "rob", "flyover", "major_bridge", "minor_bridge"}
CULVERT_TYPES = {"box_culvert", "pipe_culvert", "slab_culvert", "canal_syphon", "culvert"}
UNDERPASS_TYPES = {"vup", "lvup", "svup", "pup", "vop"}

CH = r"(?:km\.?\s*|ch\.?\s*|chainage\s*:?\s*)?(\d{1,4})\s*\+\s*(\d{3}(?:\.\d+)?)"
CH_RX = re.compile(CH, re.I)
SPAN_RX = re.compile(r"(?<![\d.+])(\d{1,2})\s*[x×X]\s*(\d{1,3}(?:\.\d+)?)(?:\s*[x×X]\s*(\d{1,2}(?:\.\d+)?))?(?:\s*m\b)?")
CLEAR_RX = re.compile(r"(?:vertical\s+clearance|v\.\s*c\.|\bvc\b|vcl)\s*(?:\(m\))?\s*[:=\-]?\s*(\d{1,2}(?:\.\d{1,3})?)\s*m?\b", re.I)
LEN_RX = re.compile(r"(?:overall|total)\s+length\s*(?:\(m\))?\s*[:=\-]?\s*(\d{1,4}(?:\.\d{1,3})?)\s*m?\b", re.I)
RADIUS_RX = re.compile(r"\bR\s*[=:]\s*(\d{2,6}(?:\.\d+)?)\s*m?\b")
SPEED_RX = re.compile(r"\bV\)?\s*[=:]\s*(\d{2,3})\s*(?:km\s*/?\s*h|kmph)?", re.I)
KMPH_RX = re.compile(r"(\d{2,3})\s*(?:km\s*/\s*h(?:r)?|kmph|km/hr)", re.I)
CURVE_ID_RX = re.compile(r"\b((?:HIP|HP|IP|PI|HC)\s*[-#.]?\s*\d{1,4})\b", re.I)
HIP_RX = re.compile(r"\bHIP\s*(?:CH\.?|chainage)?\s*:?\s*(\d{1,4}\s*\+\s*\d{3}(?:\.\d+)?)", re.I)
TCS_RX = re.compile(r"\b(TCS\s*[-–]?\s*\d{1,2}\s*[A-Z]?|TCS\s*[-–]?\s*[A-Z]\b|Type\s*[-–]\s*[A-Z0-9]{1,3})\b", re.I)
EXISTING_RX = re.compile(r"inventory|condition\s+survey|details\s+of\s+existing|existing\s+(?:structures?|bridges?|culverts?)"
                         r"\s*(?:details|inventory|list)", re.I)
SCOPE_RX = re.compile(r"\bnew\b|propos|reconstruct|widen|retain|replace", re.I)
HEADING_RX = re.compile(r"^\s*(?:table\s+[\w.]+|\d+(?:\.\d+)*\.?\s*\|?\s*[A-Za-z]|\(?[ivx]{1,4}\)\s*\|?\s*[A-Za-z]|[A-H]\.\s+[A-Za-z])", re.I)
ORPHAN_CH_RX = re.compile(r"^\s*(?:km\.?\s*|ch\.?\s*)?\d{1,4}\s*\+\s*\d{3}(?:\.\d+)?\s*(?:\(?[LR]HS\)?)?\s*$", re.I)

ROLE_RULES: list[tuple[str, str]] = [
    (r"tcs\s*schedule|typical\s+cross[- ]section\s+schedule", "tcs"),
    (r"plan\s*(?:&|and|_)*\s*profile|\bp\s*&\s*p\b", "plan_profile"),
    (r"\bgads?\b|general\s+arrangement", "gad"),
    (r"schedule\s*[-_ ]?b\b", "schedule"),
    (r"schedule\s*[-_ ]?d\b", "schedule_d"),
    (r"schedule\s*[-_ ]?[a-h]\b", "other"),  # Schedules A, C … describe the site / facilities
    (r"curve\s*report|alignment\s*report|horizontal\s+alignment", "alignment"),
    # supporting volumes: traffic, pavement, survey, road furniture, TCS drawings – read, but not structure lists
    (r"traffic|pavement|survey|furniture|signage|geotech|hydrolog|environment|\btcs\b|cross[- ]sections?\b", "other"),
    (r"cost\s*estimate|\bboq\b|bill\s+of\s+quantit|abstract|estimate", "estimate"),
    (r"\bdpr\b|main\s+report|design\s+report|detailed\s+project\s+report|feasibility", "report"),
]
ROLE_LABEL = {"schedule": "Schedule B (contract schedule)", "schedule_d": "Schedule D", "report": "DPR report",
              "plan_profile": "Plan & profile drawings", "gad": "General arrangement drawings",
              "estimate": "Cost estimate / BOQ", "tcs": "TCS schedule", "alignment": "Alignment (curve) report",
              "other": "Other"}
WORKBOOK_KINDS = ("boq_xlsx", "revised_xlsx", "csv", "sheet_text")
LIST_SHEET_RX = re.compile(r"culvert|bridge|grade\s*sep|struct|cd\s*works|underpass|\bvup|flyover|\brob\b", re.I)
NON_LIST_SHEET_RX = re.compile(r"\bvol\b|vol\.?$|\bmes\b|meas|qty|quantity|lighting|furniture|sign|junction|toll|drain|wall|tcs", re.I)


def classify_role(doc: Document) -> str:
    name = doc.name.lower().replace("_", " ")
    for rx, role in ROLE_RULES:
        if re.search(rx, name):
            if role == "report" and doc.kind not in ("dpr_pdf", "presentation"):
                continue
            return role
    if re.search(r"\breport\b", name) and doc.kind == "dpr_pdf":
        return "report"
    head = " ".join(p.text for p in doc.pages[:2])[:4000].lower()
    if re.search(r"general\s+arrangement", head):
        return "gad"
    if re.search(r"plan\s*(?:&|and)\s*profile", head):
        return "plan_profile"
    if re.search(r"schedule\s*[-–]\s*b\b", head):
        return "schedule"
    if doc.kind in ("boq_xlsx", "revised_xlsx", "csv"):
        return "estimate"
    if doc.kind == "dpr_pdf":
        return "report"
    return "other"


# ------------------------------------------------------------------------------------------------ helpers
def structure_type(text: str) -> str | None:
    for key, rx in _TYPE_RX:
        if rx.search(text):
            return key
    return None


def structure_types(text: str) -> set[str]:
    found, rest = set(), text
    for key, rx in _TYPE_RX:
        if rx.search(rest):
            found.add(key)
            rest = rx.sub(" ", rest)
    return found


def chainages(text: str) -> list[float]:
    return [int(m.group(1)) * 1000.0 + float(m.group(2)) for m in CH_RX.finditer(text)]


def prenormalise(text: str) -> str:
    """Join spans split across cells and unify span notations: '1 | x | 3.0' / '2 | x 10' / '1@20' / '1 NO. x 20'."""
    t = re.sub(r"(?<![\w.])(\d{1,2})\s*NOS?\.?\s*[xX×]", r"\1 x", text)
    t = re.sub(r"(?<![\w.])(\d{1,2})\s*@\s*(\d{1,3}(?:\.\d+)?)", r"\1x\2", t)
    t = re.sub(r"(?<![\w.+])(\d{1,2})\s*\|\s*[xX×]\s*\|?\s*(\d{1,3}(?:\.\d+)?)", r"\1x\2", t)
    t = re.sub(r"(?<![\w.+])(\d{1,2})\s*[xX×]\s*\|\s*(\d{1,3}(?:\.\d+)?)", r"\1x\2", t)
    return t


def norm_span(text: str, stype: str | None = None) -> str | None:
    """Canonical span arrangement. '2 x 10.0 m' -> '2x10'; '4x30 + 4x35 + 4x30' -> '4x35 + 8x30' (spans aggregated);
    '1 x 3.0 x 3.0' -> '1x3x3' (culverts: '1x3', the height is not a span). Only the first span group is read, so
    widths that follow ('… | 2 x 12.775') are ignored. Chainage digits are never read as spans."""
    clean = CH_RX.sub(" ", prenormalise(text))
    ms = [m for m in SPAN_RX.finditer(clean) if int(m.group(1)) and float(m.group(2))]
    if not ms:
        return None
    group = [ms[0]]
    for prev, m in zip(ms, ms[1:]):
        if re.fullmatch(r"\s*m?\s*[+&,]\s*", clean[prev.end():m.start()]):
            group.append(m)
        else:
            break
    culvert = stype in CULVERT_TYPES
    if len(group) == 1:
        m = group[0]
        n, s, h = int(m.group(1)), float(m.group(2)), m.group(3)
        return f"{n}x{s:g}" + (f"x{float(h):g}" if h and not culvert else "")
    agg: dict[float, int] = {}
    for m in group:
        agg[float(m.group(2))] = agg.get(float(m.group(2)), 0) + int(m.group(1))
    return " + ".join(f"{n}x{s:g}" for s, n in sorted(agg.items(), key=lambda kv: -kv[0]))


def span_total(span: str | None) -> float | None:
    if not span:
        return None
    tot = 0.0
    for part in span.split(" + "):
        bits = part.split("x")
        tot += int(bits[0]) * float(bits[1])
    return tot


def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.split(" | ")]


@dataclass
class _Header:
    span: int | None = None
    clearance: int | None = None
    length: int | None = None
    radius: int | None = None
    speed: int | None = None
    superelev: int | None = None
    gradient: int | None = None
    chainage: int | None = None
    transition: int | None = None
    n_cells: int = 0


def _header_of(cells: list[str]) -> _Header | None:
    if len(cells) < 2:
        return None
    h = _Header(n_cells=len(cells))
    design_ch = None
    for i, c in enumerate(cells):
        lc = c.lower()
        if re.search(r"\d", re.sub(r"\((?:m|km|%|km/h|mm|r\d)\)", "", lc)) or len(lc) > 60:
            continue  # header cells carry names, not values
        if "chainage" in lc or re.search(r"\bch\b\.?", lc) or (("location" in lc) and "km" in lc):
            if "design" in lc and "reverse" not in lc:
                design_ch = i
            elif h.chainage is None and "existing" not in lc and "reverse" not in lc:
                h.chainage = i
        elif "span" in lc:
            h.span = i if h.span is None else h.span
        elif "clearance" in lc:
            h.clearance = i
        elif "transition" in lc:
            h.transition = i
        elif "length" in lc:
            h.length = i
        elif "radius" in lc:
            h.radius = i
        elif "design speed" in lc or lc.strip() in ("speed", "v (km/h)"):
            h.speed = i
        elif "super" in lc:
            h.superelev = i
        elif "gradient" in lc or "grade out" in lc or (lc.strip() == "grade"):
            h.gradient = i
    if design_ch is not None:
        h.chainage = design_ch
    if any(v is not None for v in (h.span, h.clearance, h.length, h.radius, h.gradient, h.chainage)):
        return h
    return None


def _num(s: str | None) -> float | None:
    if not s:
        return None
    m = re.search(r"[-+−]?\d+(?:\.\d+)?", s.replace(",", ""))
    return float(m.group(0).replace("−", "-")) if m else None


def _cell(cells: list[str], idx: int | None, hdr: _Header) -> str | None:
    if idx is None:
        return None
    if len(cells) == hdr.n_cells:
        return cells[idx] if idx < len(cells) else None
    if len(cells) == hdr.n_cells - 1 and idx > 0:
        return cells[idx - 1]
    return cells[idx] if idx < len(cells) else None


def _src(doc: Document, page: Page, quote: str, row: int | None = None) -> SourceRef:
    if doc.kind in WORKBOOK_KINDS:
        q = " | ".join(c for c in _cells(quote) if c)  # drop empty workbook cells from the quote
        return SourceRef(document=doc.name, page=None, sheet=page.sheet or f"sheet {page.number}", row=row, quote=q[:220],
                         provenance=doc.provenance)
    return SourceRef(document=doc.name, page=page.number, quote=quote[:220], provenance=doc.provenance)


def merged_rows(rows: list[str]) -> list[tuple[int, str]]:
    """(original row number, text). A row that is only a chainage (wrapped cell) is appended to the row above when
    that row is a numbered table row without a chainage of its own."""
    out: list[tuple[int, str]] = []
    for i, r in enumerate(rows, start=1):
        if out and ORPHAN_CH_RX.match(r):
            j, prev = out[-1]
            if not chainages(prev) and re.match(r"^\s*\d{1,3}\b", prev):
                label = " (existing ch)" if len(out) >= 2 and re.search(r"existing\s+ch", out[-2][1], re.I) else ""
                out[-1] = (j, prev + " | " + r.strip() + label)
                continue
        out.append((i, r))
    return out


def _workbook_chainage(cells: list[str], idx: int | None) -> float | None:
    if idx is None or idx >= len(cells):
        return None
    v = _num(cells[idx])
    if v is None:
        return None
    if 1000 <= v <= 999999:
        return float(v)
    if 1 <= v < 1000 and "." in cells[idx]:  # 117.020 km
        return round(v * 1000, 1)
    return None


# ------------------------------------------------------------------------------------------------ structures
def _structures_from_rows(doc: Document, role: str, page: Page, ctx: dict) -> list[StructureRecord]:
    out: list[StructureRecord] = []
    workbook = doc.kind in WORKBOOK_KINDS
    for i, raw in merged_rows(page.rows):
        row = prenormalise(raw)
        cells = _cells(row)
        types = structure_types(row)
        st = structure_type(row) if len(types) <= 1 else None
        chs = chainages(row)
        if not chs and ctx.get("hdr") is not None and ctx["hdr"].chainage is not None:
            idx = ctx["hdr"].chainage
            if workbook:
                wc = _workbook_chainage(cells, idx)
            else:  # a PDF table whose chainage column is in km: '12.350'
                cell = _cell(cells, idx, ctx["hdr"]) or ""
                wc = float(cell) * 1000 if re.fullmatch(r"\s*\d{1,3}\.\d{3}\s*", cell) else None
            if wc is not None:
                chs = [wc]
        if not chs:
            hdr = _header_of(cells)
            if hdr:
                if hdr.span is None and hdr.clearance is None and hdr.chainage is None and \
                        (hdr.radius is not None or hdr.gradient is not None):
                    ctx["type"], ctx["hdr"] = None, None  # a curve / gradient table: not structures
                    continue
                if hdr.chainage is not None or ctx.get("hdr") is None or not workbook:
                    ctx["hdr"] = hdr
                if "clearance" in row.lower():
                    ctx["clear"] = True
                low = row.lower()
                ctx["two_ch"] = "existing" in low and "design" in low and bool(re.search(r"chainage|\bch\b", low))
                if st:
                    ctx["type"] = st
                continue
            if "clearance" in row.lower() and len(row) < 120:
                ctx["clear"] = True
            if st and len(row) < 160:  # a table title such as "List of Box Culverts" / "B. Minor Bridges"
                ctx.update(type=st, hdr=None if not workbook else ctx.get("hdr"), clear=False)
                ctx["existing"] = bool(EXISTING_RX.search(row)) and not SCOPE_RX.search(row)
                continue
            if HEADING_RX.match(row) or (len(types) == 0 and len(row) > 40 and not workbook):
                if HEADING_RX.match(row):
                    ctx.update(type=None, hdr=None, clear=False)
                    ctx["existing"] = bool(EXISTING_RX.search(row)) and not SCOPE_RX.search(row)
            continue
        if ctx.get("existing"):
            continue  # inventory of existing structures, not the proposal
        if not workbook and len(cells) < 3 and not re.match(r"^\s*\d{1,3}\.?\s", raw) and len(raw) > 60:
            continue  # a sentence in running text, not a table row
        stype = st or (ctx.get("type") if not types else None)
        if not stype:
            continue
        if not st and role in ("report", "other") and not ctx.get("hdr"):
            continue  # a bare chainage in running text is not a structure row
        if len(chs) >= 2 and not ctx.get("two_ch"):
            continue  # a stretch (from–to), not a point structure
        hdr = ctx.get("hdr") or _Header()
        ch = chs[-1] if not workbook else chs[0]
        if not workbook and hdr.chainage is not None and len(chs) >= 2:
            cell = _cell(cells, hdr.chainage, hdr)
            in_cell = chainages(cell or "")
            ch = in_cell[0] if in_cell else chs[-1]
        span_cell = _cell(cells, hdr.span, hdr) if hdr.span is not None else None
        span = (norm_span(span_cell, stype) if span_cell else None) or norm_span(row, stype)
        if stype == "culvert":  # a table titled just "Culverts": the opening decides
            s = span_total(span.split(" + ")[0]) / int(span.split("x")[0]) if span else None
            if s is None:
                continue
            stype = "pipe_culvert" if s <= 1.5 else "box_culvert"
            span = norm_span(span, stype)
        vc = None
        if stype in UNDERPASS_TYPES:
            if hdr.clearance is not None and len(cells) == hdr.n_cells:  # header and row align cell for cell
                vc = _num(cells[hdr.clearance])
            if (m := CLEAR_RX.search(row)):
                vc = float(m.group(1))
            elif vc is None and ctx.get("clear") and span:
                k = next((j for j, c in enumerate(cells) if norm_span(c, stype) == span), None)
                nxt = _num(cells[k + 1]) if k is not None and k + 1 < len(cells) else None
                if nxt is not None and 2.0 <= nxt <= 9.0:
                    vc = nxt
            if vc is not None and not 2.0 <= vc <= 9.0:
                vc = None
        ln = None
        if (m := LEN_RX.search(row)):
            ln = float(m.group(1))
        out.append(StructureRecord(stype=stype, chainage_m=ch, role=role, span_text=span, total_length_m=ln,
                                   vertical_clearance_m=vc, source=_src(doc, page, raw, row=i)))
    return out


LABEL_SPLIT_RX = re.compile(r"(?=\bTYPE\s*:)", re.I)


def _structures_from_blocks(doc: Document, role: str, page: Page) -> list[StructureRecord]:
    out = []
    blocks = [part for b in page.blocks for part in LABEL_SPLIT_RX.split(b) if part.strip()]  # one label per entry
    for k, b in enumerate(blocks):
        for part in (b,):
            st = structure_type(part)
            chs = chainages(part)
            if (m := re.search(r"CHAINAGE\s*:\s*(\d{1,4}\s*\+\s*\d{3}(?:\.\d+)?)", part, re.I)):
                chs = chainages(m.group(1))  # the labelled chainage; stray station numbers nearby are ignored
                part = part[:m.end()] + re.split(r"\d{1,4}\s*\+\s*\d{3}", part[m.end():])[0]
            if not st and len(chs) == 1 and re.search(r"chainage\s*:", part, re.I) and re.search(r"span\s*:", part, re.I):
                # a label drawn in two pieces: 'CHAINAGE: 131+300 SPAN: 1X20m' next to 'TYPE: VUP'
                for j in (k - 1, k + 1, k - 2, k + 2):
                    if 0 <= j < len(blocks) and re.match(r"^\s*TYPE\s*:", blocks[j], re.I) and not chainages(blocks[j]):
                        st = structure_type(blocks[j])
                        if st:
                            part = blocks[j].strip() + " " + part.strip()
                            break
            if not st or len(chs) != 1:
                continue
            vc = float(m.group(1)) if (m := CLEAR_RX.search(part)) and st in UNDERPASS_TYPES else None
            out.append(StructureRecord(stype=st, chainage_m=chs[0], role=role, span_text=norm_span(part, st),
                                       vertical_clearance_m=vc, source=_src(doc, page, part.strip())))
    return out


def _structure_from_gad_sheet(doc: Document, page: Page) -> list[StructureRecord]:
    """A GAD sheet describes one structure: the title gives type + chainage, the notes give span / clearance."""
    text = " ".join(page.blocks) if page.blocks else page.text
    title = next((b for b in (page.blocks or page.text.splitlines()) if structure_type(b) and chainages(b)), None)
    if not title:
        return []
    st, ch = structure_type(title), chainages(title)[0]
    span = None
    m = re.search(r"span(?:\s+arrangement)?\s*[:=\-]\s*([^|]{3,60})", prenormalise(text), re.I)
    if m:
        span = norm_span(m.group(1), st)
    vc = float(m.group(1)) if (m := CLEAR_RX.search(text)) else None
    ln = float(m.group(1)) if (m := LEN_RX.search(text)) else None
    return [StructureRecord(stype=st, chainage_m=ch, role="gad", span_text=span, total_length_m=ln, vertical_clearance_m=vc,
                            source=_src(doc, page, title))]


# ------------------------------------------------------------------------------------------------ curves
def _curves_from_table(doc: Document, role: str, page: Page, ctx: dict) -> list[CurveRecord]:
    out = []
    for i, row in enumerate(page.rows, start=1):
        cells = _cells(row)
        if (h := _header_of(cells)) and h.radius is not None:
            ctx["curve_hdr"] = h
            continue
        cid = CURVE_ID_RX.search(row)
        if not cid:
            continue
        h = ctx.get("curve_hdr")
        radius = speed = sup = ls = None
        if h and h.radius is not None:
            radius = _num(_cell(cells, h.radius, h))
            speed = _num(_cell(cells, h.speed, h)) if h.speed is not None else None
            sup = _num(_cell(cells, h.superelev, h)) if h.superelev is not None else None
            ls = _num(_cell(cells, h.transition, h)) if h.transition is not None else None
        if radius is None and (m := RADIUS_RX.search(row)):
            radius = float(m.group(1))
        if speed is None and (m := SPEED_RX.search(row)):
            speed = float(m.group(1))
        if not radius or radius < 30:
            continue
        chs = chainages(row)
        out.append(CurveRecord(curve_id=re.sub(r"\s+", "", cid.group(1)).upper().replace("#", "-"), chainage_m=chs[0] if chs else None,
                               radius_m=radius, design_speed_kmph=speed, superelevation_pct=sup, role=role,
                               transition_m=ls if ls and ls > 0 else None, source=_src(doc, page, row, row=i)))
    return out


def _curves_from_drawing(doc: Document, role: str, page: Page) -> list[CurveRecord]:
    """Plan & profile: 'HIP-7 R=450m V=100km/h' in one label, or 'HIP CH. 117+445.17 KM' followed by 'R = …' and
    'Design Speed (V) = … km/h' labels."""
    out, blocks = [], page.blocks
    for k, b in enumerate(blocks):
        if (m := HIP_RX.search(b)):
            ch = chainages(m.group(1))[0]
            nxt = next((j for j in range(k + 1, min(len(blocks), k + 12)) if HIP_RX.search(blocks[j])), min(len(blocks), k + 12))
            look = " ".join(blocks[k:nxt])
            rm, vm = RADIUS_RX.search(look), SPEED_RX.search(look) or KMPH_RX.search(look)
            if not rm:
                continue
            out.append(CurveRecord(curve_id=f"HIP {m.group(1).replace(' ', '')}", chainage_m=ch, radius_m=float(rm.group(1)),
                                   design_speed_kmph=float(vm.group(1)) if vm else None, role=role,
                                   source=_src(doc, page, " · ".join(x for x in blocks[k:k + 3]))))
            continue
        cid = CURVE_ID_RX.search(b)
        rm = RADIUS_RX.search(b)
        if cid and rm and float(rm.group(1)) >= 30:
            vm = SPEED_RX.search(b)
            em = re.search(r"\be\s*=\s*(\d{1,2}(?:\.\d+)?)\s*%", b)
            chs = chainages(b)
            out.append(CurveRecord(curve_id=re.sub(r"\s+", "", cid.group(1)).upper(), chainage_m=chs[0] if chs else None,
                                   radius_m=float(rm.group(1)), design_speed_kmph=float(vm.group(1)) if vm else None,
                                   superelevation_pct=float(em.group(1)) if em else None, role=role, source=_src(doc, page, b)))
    return out


STATION_RX = re.compile(r"^\s*(\d{1,4})\s*\+\s*(\d{3}(?:\.\d+)?)\s*m?\s*$")
MVAL_RX = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*m\s*$")


def _curves_from_alignment_report(doc: Document, page: Page, spirals: list | None = None) -> list[CurveRecord]:
    """Horizontal alignment report rows: … radius, start station, end station, hand of arc, design speed, e …
    Only rows with a hand of arc (Left/Right) are circular arcs. Spiral rows (no hand, 'spiral' in the type) give
    the transition length (the value before the start station) and are collected into `spirals`."""
    out = []
    for i, row in enumerate(page.rows, start=1):
        cells = _cells(row)
        hand = next((c for c in cells if c.lower() in ("left", "right")), None)
        st_idx = [j for j, c in enumerate(cells) if STATION_RX.match(c)]
        if not hand and len(st_idx) >= 2 and spirals is not None and "spiral" in row.lower():
            before = next((c for c in reversed(cells[:st_idx[0]]) if c), "")
            if (lm := MVAL_RX.match(before)) and 5 <= float(lm.group(1)) <= 500:
                spirals.append((chainages(cells[st_idx[0]])[0], chainages(cells[st_idx[1]])[0], float(lm.group(1)),
                                _src(doc, page, row, row=i)))
            continue
        if not hand or len(st_idx) < 2:
            continue
        k = st_idx[0]
        before = next((c for c in reversed(cells[:k]) if c), "")  # radius: the last value before the start station
        rm = MVAL_RX.match(before)
        if not rm or float(rm.group(1)) < 30:
            continue
        sp = next((j for j, c in enumerate(cells) if KMPH_RX.search(c)), None)
        speed = float(KMPH_RX.search(cells[sp]).group(1)) if sp is not None else None
        e = None
        if sp is not None and sp + 1 < len(cells):
            v = _num(cells[sp + 1]) if re.fullmatch(r"\s*\d{1,2}(?:\.\d+)?\s*", cells[sp + 1] or "") else None
            e = v if v is not None and 0 < v <= 12 else None
        a, b = (chainages(cells[st_idx[0]])[0], chainages(cells[st_idx[1]])[0])
        out.append(CurveRecord(curve_id=f"C {cells[st_idx[0]].rstrip('m')}", chainage_m=(a + b) / 2, from_m=a, to_m=b,
                               radius_m=float(rm.group(1)), design_speed_kmph=speed, superelevation_pct=e, role="alignment",
                               source=_src(doc, page, row, row=i)))
    return out


# ------------------------------------------------------------------------------------------------ gradients
def _gradients(doc: Document, role: str, page: Page, ctx: dict) -> list[GradientRecord]:
    out = []
    for i, row in enumerate(page.rows, start=1):
        cells = _cells(row)
        if (h := _header_of(cells)) and h.gradient is not None and not chainages(row):
            if role != "alignment" and any(K_HDR_RX.match(c.lower()) for c in cells):
                ctx["grad_hdr"] = None  # a vertical-curve table in a report: the gradient table is read separately
                continue
            ctx["grad_hdr"] = h
            ctx["pvi"] = "pvi" in row.lower()
            ctx["prev"] = None
            continue
        h = ctx.get("grad_hdr")
        if not h:
            continue
        chs = chainages(row)
        g = _num(_cell(cells, h.gradient, h))
        if g is None:
            continue
        if ctx.get("pvi") and len(chs) == 1:  # PVI table: grade out of this PVI holds until the next PVI
            if abs(g) < 0.2 and "%" not in (_cell(cells, h.gradient, h) or ""):
                g *= 100
            prev = ctx.get("prev")
            if prev is not None:
                pch, pg, psrc = prev
                if chs[0] > pch:
                    out.append(GradientRecord(from_m=pch, to_m=chs[0], gradient_pct=round(pg, 3), role=role, source=psrc))
            ctx["prev"] = (chs[0], g, _src(doc, page, row, row=i))
            continue
        if len(chs) != 2 or abs(g) > 15:
            continue
        out.append(GradientRecord(from_m=chs[0], to_m=chs[1], gradient_pct=g, role=role, source=_src(doc, page, row, row=i)))
    return out


# ------------------------------------------------------------------------------------------------ TCS, speed, counts
TCS_CTX_RX = re.compile(r"TCS\s*(?:No|Type)|typical\s+cross[- ]sections?\b", re.I)


def _tcs(doc: Document, role: str, page: Page, ctx: dict) -> list[TcsSegment]:
    out = []
    for i, row in merged_rows(page.rows):
        chs = chainages(row)
        if not chs:
            if TCS_CTX_RX.search(row):
                ctx["on"] = True
            elif HEADING_RX.match(row) and not re.search(r"tcs|cross", row, re.I):
                ctx["on"] = False
            continue
        if not (ctx.get("on") or role == "tcs"):
            continue
        m = TCS_RX.search(row)
        if len(chs) != 2 or not m or chs[1] <= chs[0]:
            continue
        out.append(TcsSegment(from_m=chs[0], to_m=chs[1], tcs_type=re.sub(r"[\s–-]", "", m.group(1)).upper().replace("TCS", "TCS-"),
                              role=role, source=_src(doc, page, row, row=i)))
    return out


def _speed_stretches(doc: Document, role: str, page: Page) -> list[SpeedStretch]:
    if not re.search(r"design\s*speed|kmph|km/h", page.text, re.I):
        return []
    out, rows = [], page.rows
    for i, row in enumerate(rows):
        chs = chainages(row)
        if len(chs) != 2 or chs[1] <= chs[0]:
            continue
        near = " ".join(rows[max(0, i - 1):i + 2])
        m = KMPH_RX.search(row) or KMPH_RX.search(near)
        if not m or not 20 <= float(m.group(1)) <= 120:
            continue
        out.append(SpeedStretch(from_m=chs[0], to_m=chs[1], speed_kmph=float(m.group(1)), role=role,
                                source=_src(doc, page, row, row=i + 1)))
    return out


COUNT_CELL_RX = re.compile(r"^\s*0*(\d{1,3})\s*(?:nos?\.?)?\s*$", re.I)


def _counts(doc: Document, role: str, page: Page, ctx: dict) -> list[CountStatement]:
    """'Box Culverts | 94 Nos.' / '11 | Box Culverts | 92 | -' / 'Box Culverts = 14 Nos' in summary tables."""
    out = []
    for i, row in enumerate(page.rows, start=1):
        low = row.lower()
        recent = " ".join(page.rows[max(0, i - 9):i - 1]).lower()
        if "existing" in recent and not re.search(r"propos|new\b", recent):
            continue  # counts of the existing road's structures, not of the proposal
        if re.search(r"summary|total\s+numbers|key\s+features|salient", low) and not chainages(row):
            ctx["on"] = True
        if re.search(r"current|existing", low) and "propos" in low and len(_cells(row)) >= 2:
            ctx["last"] = True  # an 'Existing | Proposed' comparison table
            continue
        if chainages(row) or len(row) > 160:
            ctx["on"] = False if chainages(row) else ctx.get("on")
            continue
        m = re.search(r"([A-Za-z /()]{3,40}?)\s*(?:=|:)\s*0*(\d{1,3})\s*Nos\b", row, re.I)
        if m and (st := structure_type(m.group(1))):
            out.append(CountStatement(stype=st, count=int(m.group(2)), role=role, source=_src(doc, page, row, row=i)))
            continue
        if not ctx.get("on"):
            continue
        cells = _cells(row)
        types = structure_types(row)
        if len(types) != 1:
            continue
        st = types.pop()
        t_idx = next((j for j, c in enumerate(cells) if structure_type(c)), None)
        nums = [(j, COUNT_CELL_RX.match(c)) for j, c in enumerate(cells) if t_idx is not None and j > t_idx]
        nums = [(j, m) for j, m in nums if m]
        if len(nums) >= 1 and not re.search(r"\b(new|retain|widen|reconstruct)", " ".join(cells[:t_idx or 0]), re.I):
            # an 'Existing | Proposed' table: the proposal is the last number
            pick = nums[-1] if ctx.get("last") else nums[0]
            out.append(CountStatement(stype=st, count=int(pick[1].group(1)), role=role, source=_src(doc, page, row, row=i)))
    return out


# ------------------------------------------------------------------------------------------------ entry point
def _strip_running_lines(doc: Document) -> None:
    """Running headers / footers (the project title with 'Design Ch. 116+670 to …' on every page) are not table
    rows. A line repeated – digits ignored – on at least 5 pages and 30 % of a document's pages is dropped."""
    pdf_pages = [p for p in doc.pages if p.sheet is None]
    if len(pdf_pages) < 5:
        return
    from collections import Counter
    norm = lambda s: re.sub(r"\d+", "#", s.strip().lower())  # noqa: E731
    seen = Counter()
    for p in pdf_pages:
        for r in {norm(r) for r in p.rows}:
            seen[r] += 1
    common = {r for r, n in seen.items() if n >= 5 and n >= 0.3 * len(pdf_pages) and len(r) > 25}
    if common:  # only at the top or bottom of a page – a repeated table row in the middle is content
        for p in pdf_pages:
            k = len(p.rows)
            p.rows = [r for i, r in enumerate(p.rows)
                      if not (norm(r) in common and (i < 4 or i >= k - 4) and len(_cells(r)) <= 2)]


# ------------------------------------------------------------------------------------------ vertical curves
K_HDR_RX = re.compile(r"^k(?:[\s\-]*value)?(?:\s*\(.*\))?$")
SIGHT_RX = re.compile(r"\b(SSD|ISD|OSD|HSD)\b", re.I)


def _vertical_curves(doc: Document, role: str, page: Page, ctx: dict) -> list[VerticalCurveRecord]:
    """Vertical profile tables: PVI station, grade in / out, A, crest / sag, K, design speed, sight distance,
    curve length. Header-driven; PVI stations must be written as km+m (summary sheets with bare numbers are
    working sheets and are skipped)."""
    out = []
    for i, row in enumerate(page.rows, start=1):
        cells = _cells(row)
        low = [c.lower() for c in cells]
        if any("pvi" in c for c in low) and any(K_HDR_RX.match(c) for c in low):
            hdr: dict[str, int] = {}
            for j, c in enumerate(low):
                if "pvi" in c and ("station" in c or "chainage" in c or c.strip() in ("pvi", "pvi ch", "pvi ch.")):
                    hdr.setdefault("pvi", j)
                elif "grade in" in c:
                    hdr.setdefault("gin", j)
                elif "grade out" in c:
                    hdr.setdefault("gout", j)
                elif "grade change" in c or "algebraic" in c or re.match(r"^a(\s|$|\s*\()", c):
                    hdr.setdefault("a", j)
                elif "type" in c and "sub" not in c:
                    hdr.setdefault("type", j)
                elif K_HDR_RX.match(c):
                    hdr.setdefault("k", j)
                elif "design speed" in c:
                    hdr.setdefault("v", j)
                elif "sight" in c:
                    hdr.setdefault("sight", j)
                elif "length" in c and "asym" not in c:
                    hdr.setdefault("len", j)
            ctx["vc_hdr"] = (hdr, "%" in row) if {"pvi", "k"} <= hdr.keys() else None
            continue
        h = ctx.get("vc_hdr")
        if not h:
            continue
        hdr, pct = h

        def cell(key):
            j = hdr.get(key)
            return cells[j] if j is not None and j < len(cells) else None
        st = cell("pvi") or ""
        if "+" not in st or not chainages(st):
            continue
        k = _num(cell("k"))
        if k is None or k <= 0:
            continue
        gin, gout, a = _num(cell("gin")), _num(cell("gout")), _num(cell("a"))
        frac = not pct and all(x is None or abs(x) < 0.2 for x in (gin, gout, a))
        sc = 100.0 if frac else 1.0
        gin, gout = (gin * sc if gin is not None else None), (gout * sc if gout is not None else None)
        a = abs(a * sc) if a is not None else (abs(gout - gin) if gin is not None and gout is not None else None)
        t = (cell("type") or "").lower()
        ctype = "crest" if ("crest" in t or "summit" in t) else "sag" if ("sag" in t or "valley" in t) else \
            ("crest" if gin is not None and gout is not None and gin > gout else "sag" if gin is not None and gout is not None else None)
        vm = KMPH_RX.search(cell("v") or "")
        v = float(vm.group(1)) if vm else _num(cell("v"))
        sm = SIGHT_RX.search(cell("sight") or "")
        out.append(VerticalCurveRecord(pvi_m=chainages(st)[0], grade_in_pct=gin, grade_out_pct=gout, a_pct=a, ctype=ctype, k=k,
                                       length_m=_num(cell("len")), design_speed_kmph=v if v and 20 <= v <= 140 else None,
                                       sight=sm.group(1).upper() if sm else None, role=role, source=_src(doc, page, row, row=i)))
    return out


def _k_table(doc: Document, page: Page, ctx: dict) -> list[KValueRow]:
    """The project's own table of minimum K values per design speed (summit SSD / ISD / OSD, valley HSD)."""
    out = []
    for i, row in enumerate(page.rows, start=1):
        cells = _cells(row)
        low = [c.lower() for c in cells]
        if any("design speed" in c for c in low) and any(("summit" in c or "crest" in c) for c in low) and \
                any(("valley" in c or "sag" in c or "headlight" in c) for c in low):
            cols = {}
            for j, c in enumerate(low):
                if "stopping" in c or "ssd" in c:
                    cols["ssd"] = j
                elif "intermediate" in c or "isd" in c:
                    cols["isd"] = j
                elif "overtaking" in c or "osd" in c:
                    cols["osd"] = j
                elif "headlight" in c or "hsd" in c or "valley" in c or "sag" in c:
                    cols.setdefault("hsd", j)
            ctx["k_hdr"] = cols if cols else None
            continue
        cols = ctx.get("k_hdr")
        if not cols:
            continue
        v = _num(cells[0]) if cells else None
        if v is None or not (20 <= v <= 140) or not re.fullmatch(r"\s*\d{2,3}(?:\.0+)?\s*(?:km/h)?\s*", cells[0], re.I):
            continue
        vals = {k: (_num(cells[j]) if j < len(cells) and re.search(r"\d", cells[j] or "") else None) for k, j in cols.items()}
        out.append(KValueRow(speed_kmph=v, **vals, source=_src(doc, page, row, row=i)))
    return out


def extract_technical(project: Project) -> dict:
    """Populate project.structures / curves / gradients / tcs_segments / speed_stretches / counts / doc_roles."""
    project.structures, project.curves, project.gradients, project.tcs_segments = [], [], [], []
    project.speed_stretches, project.counts = [], []
    project.vertical_curves, project.k_table = [], []
    for doc in project.documents:
        if doc.parse_error and not doc.pages:
            continue
        _strip_running_lines(doc)
        role = classify_role(doc)
        project.doc_roles[doc.name] = role
        ctx_s, ctx_c, ctx_g, ctx_t, ctx_n, ctx_v, ctx_k = {}, {}, {}, {}, {}, {}, {}
        last_sheet = None
        spirals: list = []
        for page in doc.pages:
            if doc.kind in WORKBOOK_KINDS and page.sheet != last_sheet:  # every sheet is its own table
                ctx_s, ctx_c, ctx_g, ctx_t, ctx_n, ctx_v, ctx_k = {}, {}, {}, {}, {}, {}, {}
                last_sheet = page.sheet
            if role in ("alignment", "report", "schedule"):
                project.vertical_curves += _vertical_curves(doc, role, page, ctx_v)
                project.k_table += _k_table(doc, page, ctx_k)
            if role == "estimate" and page.sheet and NON_LIST_SHEET_RX.search(page.sheet) and not LIST_SHEET_RX.search(page.sheet):
                continue  # volume / measurement sheets tag structures at every station: not a structure list
            if role == "gad":
                project.structures += _structure_from_gad_sheet(doc, page)
                continue
            if role == "plan_profile":
                project.structures += _structures_from_blocks(doc, role, page)
                project.curves += _curves_from_drawing(doc, role, page)
                continue
            if role == "alignment":
                project.curves += _curves_from_alignment_report(doc, page, spirals)
                project.gradients += _gradients(doc, role, page, ctx_g)
                continue
            project.structures += _structures_from_rows(doc, role, page, ctx_s)
            if role in ("report", "schedule"):
                project.curves += _curves_from_table(doc, role, page, ctx_c)
                project.gradients += _gradients(doc, role, page, ctx_g)
            project.tcs_segments += _tcs(doc, role, page, ctx_t)
            project.speed_stretches += _speed_stretches(doc, role, page)
            project.counts += _counts(doc, role, page, ctx_n)
        for c in (c for c in project.curves if c.source.document == doc.name and c.from_m is not None and spirals):
            ins = [ls for a, b, ls, _ in spirals if abs(b - c.from_m) < 0.5]  # entry spiral ends where the arc starts
            outs = [ls for a, b, ls, _ in spirals if abs(a - c.to_m) < 0.5]
            if ins or outs:
                c.transition_m = min(ins + outs)
    # de-duplicate identical mentions (running headers, repeated summary lines) per document
    kept: dict[tuple, StructureRecord] = {}
    for s in project.structures:
        k = (s.source.document, s.stype, round(s.chainage_m))
        if k not in kept:
            kept[k] = s
            continue
        first = kept[k]  # the same structure in two tables of one document: keep one record with all values read
        if first.span_text is None and s.span_text is not None:
            first.span_text, first.source = s.span_text, s.source
        if first.vertical_clearance_m is None and s.vertical_clearance_m is not None:
            first.vertical_clearance_m = s.vertical_clearance_m
        if first.total_length_m is None and s.total_length_m is not None:
            first.total_length_m = s.total_length_m
    project.structures = list(kept.values())
    seen_c, cur = set(), []
    for c in project.curves:
        k = (c.source.document, c.curve_id, round(c.radius_m, 1))
        if k not in seen_c:
            seen_c.add(k)
            cur.append(c)
    project.curves = cur
    seen_v, vcs = set(), []
    for v in project.vertical_curves:  # the same profile is often in two sheets of one workbook
        k = (v.source.document, round(v.pvi_m, 1))
        if k not in seen_v:
            seen_v.add(k)
            vcs.append(v)
    project.vertical_curves = vcs
    seen_k, ks = set(), []
    for r in project.k_table:
        if (r.source.document, r.speed_kmph) not in seen_k:
            seen_k.add((r.source.document, r.speed_kmph))
            ks.append(r)
    project.k_table = ks
    return {"vertical_curves": len(project.vertical_curves), "k_table_rows": len(project.k_table),
            "transitions": sum(1 for c in project.curves if c.transition_m), "structures": len(project.structures), "curves": len(project.curves), "gradients": len(project.gradients),
            "tcs_segments": len(project.tcs_segments), "speed_stretches": len(project.speed_stretches),
            "counts": len(project.counts), "roles": dict(project.doc_roles)}


def declared_clearances(project: Project) -> dict[str, tuple[float, SourceRef]]:
    """Minimum vertical clearances stated in the contract schedule (rows such as 'VUP | 5.50' under a
    'Minimum vertical clearance' header). Project-declared limits take precedence over the code defaults."""
    out: dict[str, tuple[float, SourceRef]] = {}
    for doc in project.documents:
        if project.doc_roles.get(doc.name) != "schedule":
            continue
        for page in doc.pages:
            active = False
            for i, row in enumerate(page.rows, start=1):
                low = row.lower()
                if "clearance" in low and "minimum" in low and not chainages(row):
                    active = True
                    continue
                if not active:
                    continue
                st = structure_type(row)
                nums = [float(x) for x in re.findall(r"(?<![\d.+])(\d{1,2}\.\d{1,2})(?![\d+])", row)]
                if st and nums and not chainages(row) and 2.0 <= nums[0] <= 9.0:
                    out.setdefault(st, (nums[0], _src(doc, page, row, row=i)))
                elif HEADING_RX.match(row) and not st:
                    active = False
    return out


def declared_design_speed(project: Project) -> tuple[float, SourceRef] | None:
    """Design speed stated in the contract schedule (preferred) or, failing that, in a DPR report."""
    rx = re.compile(r"design\s+speed[^\d|]{0,40}\|?\s*(\d{2,3})\s*(?:km\s*/?\s*h|kmph)", re.I)
    for role in ("schedule", "report"):
        for doc in project.documents:
            if project.doc_roles.get(doc.name) != role:
                continue
            for page in doc.pages:
                rows = page.rows or page.text.splitlines()
                for k, row in enumerate(rows):
                    joined = row + " " + (rows[k + 1] if k + 1 < len(rows) else "")
                    if re.search(r"design\s+speed", row, re.I) and (m := rx.search(joined)):
                        return float(m.group(1)), _src(doc, page, joined.strip())
    return None
