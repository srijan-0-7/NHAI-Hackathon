"""Normalised, database-free objects consumed by every audit check.

Every datum carries a provenance tag (REAL / PUBLIC / SYNTHETIC) and a SourceRef so a finding can always be
traced back to a document, page and cell/row.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

Provenance = Literal["REAL", "PUBLIC", "SYNTHETIC"]
Severity = Literal["CRITICAL", "MAJOR", "MINOR", "ADVISORY"]
# NHAI Hackathon 8.0 brief: Critical (affecting approval), Major, Minor, Advisory.
LEGACY_SEVERITY = {"HIGH": "MAJOR", "MEDIUM": "MINOR", "LOW": "ADVISORY", "INFO": "ADVISORY"}


class SourceRef(BaseModel):
    """Where a value came from. ``page`` is 1-based for PDFs; ``sheet``/``row``/``cell`` for workbooks."""
    document: str
    page: int | None = None
    sheet: str | None = None
    row: int | None = None
    cell: str | None = None
    quote: str | None = None
    provenance: Provenance = "SYNTHETIC"
    public_url: str | None = None

    def label(self) -> str:
        parts = [self.document]
        if self.page is not None:
            parts.append(f"p.{self.page}")
        if self.sheet:
            parts.append(f"sheet '{self.sheet}'")
        if self.row is not None:
            parts.append(f"row {self.row}")
        if self.cell:
            parts.append(f"cell {self.cell}")
        return ", ".join(parts)


class Page(BaseModel):
    document: str
    number: int
    text: str
    rows: list[str] = Field(default_factory=list)  # visual lines rebuilt from word positions; cells joined by " | "
    blocks: list[str] = Field(default_factory=list)  # text blocks (drawing labels, title-block entries)
    landscape: bool = False
    sheet: str | None = None  # workbook sheet name (XLSX pages)


class Document(BaseModel):
    name: str
    kind: str  # dpr_pdf | boq_xlsx | revised_xlsx | csv | other
    sha256: str
    pages: list[Page] = Field(default_factory=list)
    provenance: Provenance = "SYNTHETIC"
    parse_error: str | None = None


class BOQLine(BaseModel):
    line_id: str  # stable key, e.g. "BOQ:3.04"
    item_code: str
    description: str
    unit: str
    quantity: float | None
    rate: float | None
    amount: float | None
    section: str = ""
    work_type: str = ""
    chainage_from: float | None = None  # metres
    chainage_to: float | None = None
    sor_code: str | None = None
    source: SourceRef


class TotalRow(BaseModel):
    """A stated subtotal/total/percentage line in a BOQ or estimate."""
    label: str
    kind: Literal["section_total", "grand_total", "percentage", "formula_error"]
    stated: float
    section: str | None = None
    base_label: str | None = None  # for percentage lines: the label of the base amount
    percent: float | None = None
    source: SourceRef


class ChangeOrder(BaseModel):
    co_id: str
    item_code: str
    delta_quantity: float
    status: str  # Approved | Pending | Rejected
    funding_head: str = ""
    nature: str = ""  # e.g. "utility shifting"
    amount: float | None = None
    source: SourceRef


class Fact(BaseModel):
    entity: str
    attribute: str
    value: float
    unit: str
    source: SourceRef
    method: str = "rule"  # rule | llm | table
    text_value: str | None = None


class Citation(BaseModel):
    standard: str  # normalised code, e.g. "IRC:37"
    year: int
    raw: str
    source: SourceRef


class Bidder(BaseModel):
    name: str
    turnover_inr: float | None = None
    experience_inr: float | None = None
    bid_value_inr: float | None = None
    awarded: bool = False
    source: SourceRef


class Tender(BaseModel):
    tender_id: str
    dpr_id: str | None
    dates: dict[str, date] = Field(default_factory=dict)  # dpr_approval, sanction, tender_issue, bid_due, award
    date_sources: dict[str, SourceRef] = Field(default_factory=dict)
    estimate_inr: float | None = None
    award_inr: float | None = None
    turnover_multiple: float | None = None  # k in "turnover >= k x estimated cost" (from the document)
    criteria_source: SourceRef | None = None
    bidders: list[Bidder] = Field(default_factory=list)
    value_sources: dict[str, SourceRef] = Field(default_factory=dict)


class SpecRule(BaseModel):
    id: str
    attribute: str
    operator: Literal["<=", ">=", "between"]
    threshold: float
    threshold_high: float | None = None
    unit: str
    standard: str
    clause: str
    effective_from: date | None = None
    source_quote: str = ""
    status: str = "UNVERIFIED – confirm against the official code before use"
    origin: str = "config"  # config | custom | llm


DocRole = Literal["schedule", "schedule_d", "report", "plan_profile", "gad", "estimate", "tcs", "alignment", "other"]


class StructureRecord(BaseModel):
    """One mention of a structure (bridge, underpass, culvert …) in one document, at one chainage."""
    stype: str  # canonical type key, e.g. "vup", "box_culvert"
    chainage_m: float
    role: DocRole
    span_text: str | None = None  # normalised, e.g. "1x20" or "2x3x3" (box) / "1x1.2" (pipe)
    total_length_m: float | None = None
    vertical_clearance_m: float | None = None
    method: str = "rule"  # "rule" or "ai" (grounded AI row recovery)
    source: SourceRef


class CurveRecord(BaseModel):
    curve_id: str
    chainage_m: float | None = None
    radius_m: float
    design_speed_kmph: float | None = None
    superelevation_pct: float | None = None
    from_m: float | None = None
    to_m: float | None = None
    transition_m: float | None = None  # transition (spiral) length; the shorter of entry / exit when both are given
    role: DocRole = "report"
    source: SourceRef


class VerticalCurveRecord(BaseModel):
    """One vertical curve (PVI) from a vertical profile report or a design-report table."""
    pvi_m: float
    grade_in_pct: float | None = None
    grade_out_pct: float | None = None
    a_pct: float | None = None  # algebraic difference of grades, %
    ctype: str | None = None  # "crest" / "sag"
    k: float | None = None
    length_m: float | None = None
    design_speed_kmph: float | None = None
    sight: str | None = None  # SSD / ISD / OSD / HSD as stated
    role: DocRole = "report"
    source: SourceRef


class KValueRow(BaseModel):
    """A row of the project's own table of minimum K values (IRC:SP:23 style)."""
    speed_kmph: float
    ssd: float | None = None
    isd: float | None = None
    osd: float | None = None
    hsd: float | None = None
    source: SourceRef


class GradientRecord(BaseModel):
    from_m: float
    to_m: float
    gradient_pct: float
    role: DocRole = "report"
    source: SourceRef


class TcsSegment(BaseModel):
    from_m: float
    to_m: float
    tcs_type: str
    role: DocRole = "schedule"
    source: SourceRef


class SpeedStretch(BaseModel):
    """A stretch with a stated (usually restricted) design speed."""
    from_m: float
    to_m: float
    speed_kmph: float
    role: DocRole = "schedule"
    source: SourceRef


class CountStatement(BaseModel):
    """A summary count such as 'Box Culverts | 94 Nos.'."""
    stype: str
    count: int
    role: DocRole = "report"
    source: SourceRef


class Project(BaseModel):
    project_id: str
    name: str
    dpr_id: str | None = None
    provenance: Provenance = "SYNTHETIC"
    milestone_date: date | None = None
    documents: list[Document] = Field(default_factory=list)
    boq: list[BOQLine] = Field(default_factory=list)  # current / reported BOQ
    original_boq: list[BOQLine] = Field(default_factory=list)  # sanctioned BOQ (for change-order integrity)
    totals: list[TotalRow] = Field(default_factory=list)
    change_orders: list[ChangeOrder] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    rejected_facts: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    tenders: list[Tender] = Field(default_factory=list)
    custom_rules: list[SpecRule] = Field(default_factory=list)
    structures: list[StructureRecord] = Field(default_factory=list)
    curves: list[CurveRecord] = Field(default_factory=list)
    gradients: list[GradientRecord] = Field(default_factory=list)
    vertical_curves: list[VerticalCurveRecord] = Field(default_factory=list)
    k_table: list[KValueRow] = Field(default_factory=list)
    tcs_segments: list[TcsSegment] = Field(default_factory=list)
    speed_stretches: list[SpeedStretch] = Field(default_factory=list)
    counts: list[CountStatement] = Field(default_factory=list)
    doc_roles: dict[str, str] = Field(default_factory=dict)  # document name -> DocRole
    meta: dict[str, Any] = Field(default_factory=dict)

    def pages(self) -> list[Page]:
        return [p for d in self.documents for p in d.pages]

    def fact(self, attribute: str, entity: str | None = None) -> Fact | None:
        for f in self.facts:
            if f.attribute == attribute and (entity is None or f.entity == entity):
                return f
        return None


class Finding(BaseModel):
    finding_id: str
    rule_id: str
    check: str
    title: str
    explanation: str
    formula: str  # formula with actual numbers substituted
    severity: Severity
    severity_weight: float
    confidence: float  # calibrated c_i used by the ARI
    base_confidence: float
    exposure_inr: float | None = None
    line_key: str | None = None  # de-duplication key (line item) for ARI/exposure
    evidence: list[SourceRef] = Field(default_factory=list)
    cag_failure_mode: str | None = None
    provenance: list[Provenance] = Field(default_factory=list)
    uses_synthetic: bool = False
    data: dict[str, Any] = Field(default_factory=dict)
    priority: float = 0.0
    location: str = ""  # matching key for evaluation (item code / attribute / 'pack')
    review_note: str = "Machine-generated observation – for review by the NHAI officer. The tool flags; the reviewer decides."
