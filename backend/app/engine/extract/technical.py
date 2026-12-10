"""Deterministic extraction of technical-schedule records from every document in a DPR pack.

Produces, each with a page/row-anchored SourceRef and the exact quote:
  * StructureRecord  – bridges, underpasses, culverts … (type, chainage, span arrangement, clearance, length)
  * CurveRecord      – horizontal curves (radius, design speed, superelevation)
  * GradientRecord   – vertical gradients between two chainages
  * TcsSegment       – typical cross-section applicability (from–to chainage, TCS type)

Documents are first given a *role* (schedule / report / plan_profile / gad / estimate / tcs / other) from the file
name and first-page text. Tables are read from visual rows (cells joined by " | "), drawings from text blocks,
general arrangement drawings page by page (one structure per sheet, attributes from the title block and notes).

Nothing is inferred that is not printed: a record carries only values found in its own row / block / sheet.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.engine.models import CurveRecord, Document, GradientRecord, Page, Project, SourceRef, StructureRecord, TcsSegment

# ------------------------------------------------------------------------------------------------ vocabulary
STRUCTURE_TYPES: list[tuple[str, str]] = [  # order matters: specific before generic
    ("lvup", r"\bLVUP\b|light\s+vehicular\s+under\s*-?\s*pass"),
    ("svup", r"\bSVUP\b|small(?:er)?\s+vehicular\s+under\s*-?\s*pass"),
    ("vup", r"\bVUP\b|vehicular\s+under\s*-?\s*pass"),
    ("pup", r"\bPUP\b|\bCUP\b|pedestrian\s+under\s*-?\s*pass|cattle\s+under\s*-?\s*pass"),
    ("rob", r"\bROB\b|(?:road|rail(?:way)?)\s+over\s*-?\s*bridge"),
    ("flyover", r"fly\s*-?\s*over"),
    ("major_bridge", r"major\s+bridge"),
    ("minor_bridge", r"minor\s+bridge"),
    ("box_culvert", r"box\s+culvert"),
    ("pipe_culvert", r"pipe\s+culvert|\bHPC\b"),
    ("slab_culvert", r"slab\s+culvert"),
]
_TYPE_RX = [(k, re.compile(rx, re.I)) for k, rx in STRUCTURE_TYPES]
TYPE_LABEL = {"lvup": "LVUP", "svup": "SVUP", "vup": "VUP", "pup": "PUP / CUP", "rob": "ROB", "flyover": "Flyover",
              "major_bridge": "Major bridge", "minor_bridge": "Minor bridge", "box_culvert": "Box culvert",
              "pipe_culvert": "Pipe culvert", "slab_culvert": "Slab culvert"}
# Types for which a general arrangement drawing is expected in a DPR drawing volume.
GAD_TYPES = {"lvup", "svup", "vup", "pup", "rob", "flyover", "major_bridge", "minor_bridge"}

CH = r"(?:km\.?\s*|ch\.?\s*|chainage\s*)?(\d{1,4})\s*\+\s*(\d{3}(?:\.\d+)?)"
CH_RX = re.compile(CH, re.I)
SPAN_RX = re.compile(r"(?<![\d.+])(\d{1,2})\s*[x×X]\s*(\d{1,3}(?:\.\d+)?)(?:\s*[x×X]\s*(\d{1,2}(?:\.\d+)?))?(?:\s*m\b)?")
CLEAR_RX = re.compile(r"(?:vertical\s+clearance|v\.?\s*c\.?|vcl)\s*(?:\(m\))?\s*[:=\-]?\s*(\d{1,2}(?:\.\d{1,3})?)\s*m?\b", re.I)
LEN_RX = re.compile(r"(?:overall|total)\s+length\s*(?:\(m\))?\s*[:=\-]?\s*(\d{1,4}(?:\.\d{1,3})?)\s*m?\b", re.I)
RADIUS_RX = re.compile(r"\bR\s*[=:]\s*(\d{2,5}(?:\.\d+)?)\s*m?\b")
SPEED_RX = re.compile(r"\bV\s*[=:]\s*(\d{2,3})\s*(?:km\s*/?\s*h|kmph)?", re.I)
CURVE_ID_RX = re.compile(r"\b((?:HIP|HP|IP|PI|HC)\s*[-#.]?\s*\d{1,4})\b", re.I)
TCS_RX = re.compile(r"\b(TCS\s*[-–]?\s*[A-Z0-9]{1,4}|Type\s*[-–]\s*[A-Z0-9]{1,3})\b", re.I)
EXISTING_RX = re.compile(r"\bexisting\b|inventory|condition survey", re.I)
HEADING_RX = re.compile(r"^\s*(?:table\s+[\w.]+|\d+(?:\.\d+)*\.?\s+[A-Za-z])", re.I)
PCT_RX = re.compile(r"(?<![\d.])([+-−]?\d{1,2}\.\d{1,3})\s*%?")

ROLE_RULES: list[tuple[str, str]] = [
    (r"tcs\s*schedule|typical\s+cross[- ]section\s+schedule", "tcs"),
    (r"plan\s*(?:&|and)?\s*profile|\bp\s*&\s*p\b", "plan_profile"),
    (r"\bgads?\b|general\s+arrangement", "gad"),
    (r"schedule\s*[-_ ]?b\b", "schedule"),
    (r"schedule\s*[-_ ]?[a-h]\b", "other"),  # Schedules A, C, D … describe the site / facilities / specifications
    (r"cost\s*estimate|\bboq\b|bill\s+of\s+quantit|abstract|estimate", "estimate"),
    (r"\bdpr\b|main\s+report|design\s+report|detailed\s+project\s+report|feasibility|report", "report"),
]
ROLE_LABEL = {"schedule": "Schedule B (contract schedule)", "report": "DPR report", "plan_profile": "Plan & profile drawings",
              "gad": "General arrangement drawings", "estimate": "Cost estimate / BOQ", "tcs": "TCS schedule", "other": "Other"}


def classify_role(doc: Document) -> str:
    name = doc.name.lower().replace("_", " ")
    for rx, role in ROLE_RULES:
        if re.search(rx, name):
            if role == "report" and doc.kind not in ("dpr_pdf", "presentation"):
                continue
            return role
    head = " ".join(p.text for p in doc.pages[:2])[:4000].lower()
    if re.search(r"general\s+arrangement", head):
        return "gad"
    if re.search(r"plan\s*(?:&|and)\s*profile", head):
        return "plan_profile"
    if re.search(r"schedule\s*[-–]\s*b\b", head):
        return "schedule"
    if doc.kind in ("boq_xlsx", "revised_xlsx", "csv", "sheet_text"):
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


def chainages(text: str) -> list[float]:
    return [int(m.group(1)) * 1000.0 + float(m.group(2)) for m in CH_RX.finditer(text)]


def norm_span(text: str) -> str | None:
    """'2 x 10.0 m' -> '2x10'; box culvert '1 x 3.0 x 3.0' -> '1x3x3'. Chainage digits are never read as spans."""
    clean = CH_RX.sub(" ", text)
    parts = []
    for m in SPAN_RX.finditer(clean):
        n, s, h = int(m.group(1)), float(m.group(2)), m.group(3)
        if n == 0 or s == 0:
            continue
        parts.append(f"{n}x{s:g}" + (f"x{float(h):g}" if h else ""))
    return " + ".join(parts) if parts else None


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
    n_cells: int = 0


def _header_of(cells: list[str]) -> _Header | None:
    if len(cells) < 2:
        return None
    h = _Header(n_cells=len(cells))
    for i, c in enumerate(cells):
        lc = c.lower()
        if re.search(r"\d", re.sub(r"\((?:m|km|%|km/h|mm)\)", "", lc)) or len(lc) > 40:
            continue  # header cells carry names, not values
        if "span" in lc:
            h.span = i
        elif "clearance" in lc:
            h.clearance = i
        elif "length" in lc:
            h.length = i
        elif "radius" in lc:
            h.radius = i
        elif "design speed" in lc or lc.strip() in ("speed", "v (km/h)"):
            h.speed = i
        elif "super" in lc:
            h.superelev = i
        elif "gradient" in lc or "grade" in lc:
            h.gradient = i
    if any(v is not None for v in (h.span, h.clearance, h.length, h.radius, h.gradient)):
        return h
    return None


def _num(s: str | None) -> float | None:
    if not s:
        return None
    m = re.search(r"[+-−]?\d+(?:\.\d+)?", s.replace(",", ""))
    return float(m.group(0).replace("−", "-")) if m else None


def _cell(cells: list[str], idx: int | None, hdr: _Header) -> str | None:
    if idx is None:
        return None
    # tolerate one missing (empty) cell between header and row: align from the right when lengths differ
    if len(cells) == hdr.n_cells:
        return cells[idx] if idx < len(cells) else None
    if len(cells) == hdr.n_cells - 1 and idx > 0:
        return cells[idx - 1]
    return cells[idx] if idx < len(cells) else None


def _src(doc: Document, page: Page, quote: str, row: int | None = None) -> SourceRef:
    if doc.kind in ("boq_xlsx", "revised_xlsx", "csv", "sheet_text"):
        return SourceRef(document=doc.name, page=None, sheet=page.sheet or f"sheet {page.number}", row=row, quote=quote[:220],
                         provenance=doc.provenance)
    return SourceRef(document=doc.name, page=page.number, quote=quote[:220], provenance=doc.provenance)


# ------------------------------------------------------------------------------------------------ extractors
def _structures_from_rows(doc: Document, role: str, page: Page, ctx: dict) -> list[StructureRecord]:
    out: list[StructureRecord] = []
    for i, row in enumerate(page.rows, start=1):
        cells = _cells(row)
        st = structure_type(row)
        chs = chainages(row)
        hdr = _header_of(cells) if not chs else None
        if hdr:
            if hdr.span is None and hdr.clearance is None and (hdr.radius is not None or hdr.gradient is not None):
                ctx["type"], ctx["hdr"] = None, None  # a curve / gradient table: not structures
                continue
            ctx["hdr"] = hdr
            if st:
                ctx["type"] = st
            continue
        if st and not chs:  # a table title such as "List of Box Culverts"
            ctx["type"] = st
            ctx["hdr"] = None
            ctx["existing"] = bool(EXISTING_RX.search(row))
            continue
        if not chs:
            if HEADING_RX.match(row):  # a new numbered section / table that names no structure type
                ctx["type"], ctx["hdr"] = None, None
                ctx["existing"] = bool(EXISTING_RX.search(row))
            continue
        if ctx.get("existing"):
            continue  # inventory of existing structures, not the proposal
        stype = st or ctx.get("type")
        if not stype:
            continue
        if not st and role in ("report", "other") and not ctx.get("hdr"):
            continue  # a bare chainage in running text is not a structure row
        if len(chs) >= 2 and (not st or re.search(r"\bto\b|from", row, re.I)):
            continue  # a stretch (from–to), not a point structure
        hdr = ctx.get("hdr") or _Header()
        span_cell = _cell(cells, hdr.span, hdr) if hdr.span is not None else None
        span = norm_span(span_cell) if span_cell else norm_span(row)
        vc = _num(_cell(cells, hdr.clearance, hdr)) if hdr.clearance is not None else None
        if vc is None and (m := CLEAR_RX.search(row)):
            vc = float(m.group(1))
        ln = _num(_cell(cells, hdr.length, hdr)) if hdr.length is not None else None
        if ln is None and (m := LEN_RX.search(row)):
            ln = float(m.group(1))
        out.append(StructureRecord(stype=stype, chainage_m=chs[-1], role=role, span_text=span, total_length_m=ln,
                                   vertical_clearance_m=vc, source=_src(doc, page, row, row=i)))
    return out


def _structures_from_blocks(doc: Document, role: str, page: Page) -> list[StructureRecord]:
    out = []
    for b in page.blocks:
        st = structure_type(b)
        chs = chainages(b)
        if not st or not chs or len(chs) > 1:
            continue
        vc = float(m.group(1)) if (m := CLEAR_RX.search(b)) else None
        out.append(StructureRecord(stype=st, chainage_m=chs[0], role=role, span_text=norm_span(b), vertical_clearance_m=vc,
                                   source=_src(doc, page, b)))
    return out


def _structure_from_gad_sheet(doc: Document, page: Page) -> list[StructureRecord]:
    """A GAD sheet describes one structure: the title gives type + chainage, the notes give span / clearance."""
    text = " ".join(page.blocks) if page.blocks else page.text
    title = next((b for b in (page.blocks or page.text.splitlines()) if structure_type(b) and chainages(b)), None)
    if not title:
        return []
    st, ch = structure_type(title), chainages(title)[0]
    span = None
    m = re.search(r"span\s+arrangement\s*[:=\-]?\s*([^|]{3,60})", text, re.I)
    if m:
        span = norm_span(m.group(1))
    vc = float(m.group(1)) if (m := CLEAR_RX.search(text)) else None
    ln = float(m.group(1)) if (m := LEN_RX.search(text)) else None
    return [StructureRecord(stype=st, chainage_m=ch, role="gad", span_text=span, total_length_m=ln, vertical_clearance_m=vc,
                            source=_src(doc, page, title))]


def _curves(doc: Document, role: str, page: Page, ctx: dict) -> list[CurveRecord]:
    out = []
    texts = page.blocks if role == "plan_profile" else page.rows
    for i, row in enumerate(texts, start=1):
        cells = _cells(row)
        if role != "plan_profile" and (h := _header_of(cells)) and h.radius is not None:
            ctx["curve_hdr"] = h
            continue
        cid = CURVE_ID_RX.search(row)
        if not cid:
            continue
        h = ctx.get("curve_hdr") if role != "plan_profile" else None
        radius = speed = sup = None
        if h and h.radius is not None:
            radius = _num(_cell(cells, h.radius, h))
            speed = _num(_cell(cells, h.speed, h)) if h.speed is not None else None
            sup = _num(_cell(cells, h.superelev, h)) if h.superelev is not None else None
        if radius is None and (m := RADIUS_RX.search(row)):
            radius = float(m.group(1))
        if speed is None and (m := SPEED_RX.search(row)):
            speed = float(m.group(1))
        if not radius or radius < 30:
            continue
        chs = chainages(row)
        out.append(CurveRecord(curve_id=re.sub(r"\s+", "", cid.group(1)).upper().replace("#", "-"), chainage_m=chs[0] if chs else None,
                               radius_m=radius, design_speed_kmph=speed, superelevation_pct=sup, role=role,
                               source=_src(doc, page, row, row=i)))
    return out


def _gradients(doc: Document, role: str, page: Page, ctx: dict) -> list[GradientRecord]:
    out = []
    for i, row in enumerate(page.rows, start=1):
        cells = _cells(row)
        if (h := _header_of(cells)) and h.gradient is not None:
            ctx["grad_hdr"] = h
            continue
        h = ctx.get("grad_hdr")
        if not h:
            continue
        chs = chainages(row)
        if len(chs) != 2:
            continue
        g = _num(_cell(cells, h.gradient, h))
        if g is None or abs(g) > 15:
            continue
        out.append(GradientRecord(from_m=chs[0], to_m=chs[1], gradient_pct=g, role=role, source=_src(doc, page, row, row=i)))
    return out


def _tcs(doc: Document, role: str, page: Page) -> list[TcsSegment]:
    out = []
    for i, row in enumerate(page.rows, start=1):
        chs = chainages(row)
        m = TCS_RX.search(row)
        if len(chs) != 2 or not m or chs[1] <= chs[0]:
            continue
        out.append(TcsSegment(from_m=chs[0], to_m=chs[1], tcs_type=re.sub(r"[\s–]", "", m.group(1)).upper().replace("TYPE-", "TYPE-"),
                              role=role, source=_src(doc, page, row, row=i)))
    return out


def extract_technical(project: Project) -> dict:
    """Populate project.structures / curves / gradients / tcs_segments / doc_roles. Returns a small summary."""
    project.structures, project.curves, project.gradients, project.tcs_segments = [], [], [], []
    for doc in project.documents:
        if doc.parse_error and not doc.pages:
            continue
        role = classify_role(doc)
        project.doc_roles[doc.name] = role
        ctx: dict = {}
        for page in doc.pages:
            if role == "gad":
                project.structures += _structure_from_gad_sheet(doc, page)
                continue
            if role == "plan_profile":
                project.structures += _structures_from_blocks(doc, role, page)
                project.curves += _curves(doc, role, page, ctx)
                continue
            ctx_s = ctx.setdefault("s", {})
            if page.number != ctx.get("page_seen"):
                ctx["page_seen"] = page.number
            project.structures += _structures_from_rows(doc, role, page, ctx_s)
            project.curves += _curves(doc, role, page, ctx.setdefault("c", {}))
            project.gradients += _gradients(doc, role, page, ctx.setdefault("g", {}))
            project.tcs_segments += _tcs(doc, role, page)
    # de-duplicate identical mentions (running headers, repeated summary lines) per document
    seen, uniq = set(), []
    for s in project.structures:
        k = (s.source.document, s.stype, round(s.chainage_m))
        if k not in seen:
            seen.add(k)
            uniq.append(s)
    project.structures = uniq
    return {"structures": len(project.structures), "curves": len(project.curves), "gradients": len(project.gradients),
            "tcs_segments": len(project.tcs_segments), "roles": dict(project.doc_roles)}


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
                elif HEADING_RX.match(row):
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
                for row in page.rows or page.text.splitlines():
                    if (m := rx.search(row)):
                        return float(m.group(1)), _src(doc, page, row)
    return None
