"""End-to-end audit: Ingest → Extract → Ground → Check → Score (+ provenance and knowledge graph)."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any

from app.engine.checks.arithmetic import ArithmeticCheck
from app.engine.checks.benford import BenfordCheck
from app.engine.checks.completeness import CompletenessCheck
from app.engine.checks.contradictions import ContradictionCheck
from app.engine.checks.duplicates import DuplicateCheck
from app.engine.checks.escalation import EscalationCheck
from app.engine.checks.quantity import QuantityCheck
from app.engine.checks.rates import RateCheck
from app.engine.checks.scope import ScopeCheck
from app.engine.checks.spec import SpecCheck
from app.engine.checks.standards import StandardsCheck
from app.engine.checks.tables import TableCheck
from app.engine.checks.geometry_math import GeometryMathCheck
from app.engine.checks.technical import (GeometryCheck, StructureRegisterCheck, TcsCheck, _span_part_of, build_register, geo_rules,
                                         register_matrix)
from app.engine.extract.technical import ROLE_LABEL, TYPE_LABEL
from app.engine.inference import risk as risk_mod
from app.engine.inference import truth as truth_mod
from app.engine.checks.tender import TenderCheck
from app.engine.extract.technical import extract_technical
from app.engine import ai
from app.engine.extract import grounding, llm_extractor
from app.engine.extract.rule_extractor import (ATTRS_UNITS, candidates_from_page, candidates_from_summary,
                                               extract_structured, money_to_inr, to_fact)
from app.engine.graph import build_graph
from app.engine.ingest.pack import load_pack
from app.engine.models import Finding, Project, SpecRule
from app.engine.provenance.merkle import MerkleTree, leaf_hash
from app.engine.scoring import ari as ari_mod
from app.engine.scoring.learning import calibrate, rule_precision

# Technical-schedule validation and cross-document consistency: the focus of the NHAI Hackathon 8.0 brief.
_NAMES = {"Dawid–Skene": "Dawid-Skene", "Needleman–Wunsch": "Needleman-Wunsch", "Clopper–Pearson": "Clopper-Pearson",
          "Lincoln–Petersen": "Lincoln-Petersen"}


def tidy_text(s: str) -> str:
    """House style for every sentence shown to the officer: no dashes as punctuation, ranges read 'to'."""
    if not isinstance(s, str) or ("–" not in s and "—" not in s):
        return s
    for a, b in _NAMES.items():
        s = s.replace(a, b)
    return s.replace(" – ", ": ").replace(" — ", ": ").replace("—", ", ").replace("–", " to ")


def _tidy_finding(d: dict) -> dict:
    for k in ("title", "explanation", "formula"):
        d[k] = tidy_text(d.get(k))
    data = d.get("data") or {}
    for k, v in list(data.items()):
        if isinstance(v, str):
            data[k] = tidy_text(v)
    for e in d.get("evidence") or []:
        if isinstance(e.get("quote"), str) and e["quote"].startswith("searched pages"):
            e["quote"] = tidy_text(e["quote"])
    return d


TECHNICAL_CHECKS = [StructureRegisterCheck, GeometryCheck, GeometryMathCheck, TcsCheck, TableCheck]
# DPR-stage quality checks on the report and estimate.
CORE_CHECKS = [ArithmeticCheck, ContradictionCheck, DuplicateCheck, CompletenessCheck, StandardsCheck, SpecCheck, QuantityCheck]
# Optional post-sanction screening (rates, change orders, escalation, Benford, tender). Off by default: most of it
# needs records that do not exist at DPR stage. Enable with overrides={"modules": ["technical", "core", "financial"]}.
FINANCIAL_CHECKS = [RateCheck, ScopeCheck, EscalationCheck, BenfordCheck, TenderCheck]
MODULES = {"technical": TECHNICAL_CHECKS, "core": CORE_CHECKS, "financial": FINANCIAL_CHECKS}
DEFAULT_MODULES = ["technical", "core"]
ALL_CHECKS = TECHNICAL_CHECKS + CORE_CHECKS + FINANCIAL_CHECKS


def leaves_for(project: Project) -> dict[str, list[tuple[str, str]]]:
    """Per document: [(label, leaf_hash)] over pages and BOQ rows (rows replace the sheet page for BOQ workbooks)."""
    out: dict[str, list[tuple[str, str]]] = {}
    for d in project.documents:
        items = [(f"page {p.number}", leaf_hash(p.text)) for p in d.pages]
        out[d.name] = items
    for ln in project.boq + project.original_boq:
        row = f"{ln.source.sheet}!row {ln.source.row}"
        data = f"{ln.item_code}|{ln.description}|{ln.unit}|{ln.quantity}|{ln.rate}|{ln.amount}"
        out.setdefault(ln.source.document, []).append((row, leaf_hash(data)))
    return out


def merkle_roots(project: Project) -> dict[str, dict[str, Any]]:
    res = {}
    for doc, items in leaves_for(project).items():
        tree = MerkleTree.build([h for _, h in items])
        res[doc] = {"root": tree.root, "leaves": len(items), "sha256": next((d.sha256 for d in project.documents if d.name == doc), None)}
    return res


def _normalise_llm(c: dict) -> dict | None:
    attr = c.get("attribute")
    if attr not in ATTRS_UNITS:
        return None
    unit = ATTRS_UNITS[attr]
    try:
        raw = str(c.get("raw_number"))
        if unit == "INR":
            u = str(c.get("unit_raw") or "")
            m = re.search(r"(crore|cr|lakh|lac)", u + " " + str(c.get("quote") or ""), re.I)
            value = money_to_inr(raw, m.group(1) if m else None)
        else:
            value = float(raw.replace(",", ""))
    except (TypeError, ValueError):
        return None
    return {**c, "value": value, "unit": unit}


def extract_facts(project: Project, use_llm: bool = False, llm_client=None, cache_dir: Path | None = None) -> dict:
    """Rule extraction always runs; LLM extraction adds candidates when enabled. All candidates pass the gate."""
    extract_structured(project)
    pages_by_doc = {d.name: {p.number: p.text for p in d.pages} for d in project.documents}
    cands: list[dict] = []
    for d in project.documents:
        if d.kind in ("dpr_pdf", "dpr_text", "presentation"):
            for p in d.pages:
                cands += candidates_from_page(d.name, p.number, p.text, d.provenance)
    table_cands = candidates_from_summary(project)
    stats: dict[str, Any] = {"mode": "Offline rules", "llm": None}
    if use_llm:
        if project.provenance == "REAL":
            stats["llm"] = {"skipped": "REAL data is never sent to an external service"}
        elif llm_client is None and not llm_extractor.available():
            stats["llm"] = {"skipped": "no API key / provider not enabled – offline rules used"}
        else:
            try:
                client = llm_client or llm_extractor.AnthropicClient()
                pages = [(d.name, p.number, p.text) for d in project.documents if d.kind == "dpr_pdf" for p in d.pages]
                raw, st = llm_extractor.extract(pages, client, cache_dir or Path("var/cache/llm"), project.provenance)
                norm = []
                for c in raw:
                    n = _normalise_llm(c)
                    if n is None:
                        project.rejected_facts.append({**c, "grounding": "unknown attribute or non-numeric value"})
                    else:
                        norm.append(n)
                cands += norm
                stats.update({"mode": "LLM-assisted", "llm": st})
            except Exception as e:  # network / auth failure -> offline mode, never crash
                stats["llm"] = {"error": f"{type(e).__name__}: {str(e)[:120]} – offline rules used"}
    accepted, rejected = [], []
    for c in cands:
        ok, why = grounding.check(c, pages_by_doc.get(c["document"], {}))
        (accepted if ok else rejected).append({**c, "grounding": why})
    project.rejected_facts += rejected
    seen = set()
    for c in accepted + table_cands:  # table facts are cell-anchored (no page text to quote-match)
        key = (c["attribute"], round(c["value"], 6), c["document"], c.get("page"), c.get("row"))
        if key in seen:
            continue
        seen.add(key)
        project.facts.append(to_fact(c))
    total = len(cands)
    stats["grounding"] = {"candidates": total, "accepted": len(accepted), "rejected": len(rejected),
                          "acceptance_rate": (len(accepted) / total) if total else None,
                          "by_method": {m: sum(1 for c in accepted if c.get("method") == m) for m in ("rule", "llm")}}
    return stats


def apply_learning(findings: list[Finding], decisions: dict[str, dict[str, int]] | None) -> None:
    for f in findings:
        d = (decisions or {}).get(f.rule_id, {"confirmed": 0, "reviewed": 0})
        f.confidence = calibrate(f.base_confidence, d["confirmed"], d["reviewed"])
        f.data["rule_history"] = {"confirmed": d["confirmed"], "reviewed": d["reviewed"],
                                  "rule_precision": round(rule_precision(d["confirmed"], d["reviewed"]), 3)}
        f.priority = ari_mod.priority(f)


def run_project(project: Project, *, use_llm: bool = False, llm_client=None, overrides: dict | None = None,
                decisions: dict | None = None, custom_rules: list[SpecRule] | None = None, cache_dir: Path | None = None,
                timings: dict | None = None) -> dict[str, Any]:
    timings = timings if timings is not None else {}
    t = time.perf_counter()
    ext = extract_facts(project, use_llm, llm_client, cache_dir)
    tech = extract_technical(project)
    ai_client, ai_status = (ai.get_client(project.provenance) if use_llm else (None, "AI assist off for this run"))
    if llm_client is not None and use_llm and getattr(llm_client, "ai_assist", False) and \
            (project.provenance != "REAL" or getattr(llm_client, "local", False)):
        ai_client, ai_status = llm_client, getattr(llm_client, "label", "AI client")
    ai_rows = None
    if ai_client is not None:
        try:
            ai_rows = ai.recover_rows(project, ai_client, (cache_dir or Path("var/cache/llm")))
        except Exception as e:  # the deterministic reading already ran
            ai_rows = {"error": f"{type(e).__name__}: {str(e)[:120]}"}
    # labels on drawings are local to their sheet (e.g. the design speed of that stretch): not project-level facts
    project.facts = [f for f in project.facts if project.doc_roles.get(f.source.document) not in ("plan_profile", "gad")]
    timings["extract_ground_ms"] = round((time.perf_counter() - t) * 1000, 1)
    project.custom_rules = list(custom_rules or [])
    t = time.perf_counter()
    findings: list[Finding] = []
    errors = {}
    modules = list((overrides or {}).get("modules") or DEFAULT_MODULES)
    checks = [c for m in modules for c in MODULES.get(m, [])]
    overrides = {k: v for k, v in (overrides or {}).items() if k != "modules"} or None
    for cls in checks:
        try:
            chk = cls(overrides) if cls not in (CompletenessCheck, StandardsCheck, SpecCheck) else cls()
            findings += chk.run(project)
        except Exception as e:  # a failing check is reported, never hidden, and never stops the others
            errors[cls.__name__] = f"{type(e).__name__}: {e}"
    timings["checks_ms"] = round((time.perf_counter() - t) * 1000, 1)
    t = time.perf_counter()
    apply_learning(findings, decisions)
    sev_rank = {"CRITICAL": 0, "MAJOR": 1, "MINOR": 2, "ADVISORY": 3}
    findings.sort(key=lambda f: (sev_rank.get(f.severity, 9), -f.priority, -f.severity_weight, f.finding_id))
    ari = ari_mod.audit_risk_index(findings)
    exposure = ari_mod.exposure_at_risk(findings)
    stale = {tuple(x) for x in project.meta.get("superseded_sheets", [])}
    smap = project.meta.get("_shiftmap")
    clusters = build_register(project, exclude_sheets=stale, shifts=smap)
    sm = geo_rules()["structure_matching"]
    truth = truth_mod.discover(clusters, smap.of if smap is not None else (lambda r: r.chainage_m), sm["chainage_tolerance_m"],
                               sm["clearance_tolerance_m"], _span_part_of, ROLE_LABEL)
    truth["annotated"] = truth_mod.annotate(findings, truth)
    register = register_matrix(project, clusters, findings, shifts=smap)
    seed = "|".join(sorted(d.sha256 or d.name for d in project.documents))
    residual = risk_mod.residual_risk(clusters, register["rows"], findings, decisions, seed, TYPE_LABEL)
    align_raw = project.meta.get("_alignment") or {"shifts": [], "strips": []}
    alignment = {"strips": align_raw["strips"],
                 "shifts": [{**{k: v for k, v in s.items() if k != "members"},
                             "members": [{**{k: v for k, v in m.items() if k != "source"}, "source": m["source"].model_dump()} for m in s["members"]]}
                            for s in align_raw["shifts"]]}
    roots = merkle_roots(project)
    graph = build_graph(project, findings)
    timings["score_ms"] = round((time.perf_counter() - t) * 1000, 1)
    sev: dict[str, int] = {}
    cagm: dict[str, int] = {}
    for f in findings:
        sev[f.severity] = sev.get(f.severity, 0) + 1
        if f.cag_failure_mode:
            cagm[f.cag_failure_mode] = cagm.get(f.cag_failure_mode, 0) + 1
    res = {
        "project": {"id": project.project_id, "name": project.name, "dpr_id": project.dpr_id, "provenance": project.provenance,
                    "milestone_date": project.milestone_date.isoformat() if project.milestone_date else None,
                    "boq_lines": len(project.boq), "sanctioned_boq_lines": len(project.original_boq),
                    "change_orders": len(project.change_orders), "facts": len(project.facts), "citations": len(project.citations),
                    "tenders": len(project.tenders)},
        "documents": [{"name": d.name, "kind": d.kind, "pages": len(d.pages), "sha256": d.sha256, "provenance": d.provenance,
                       "parse_error": d.parse_error} for d in project.documents],
        "mode": ext["mode"], "llm": ext["llm"], "grounding": ext["grounding"],
        "rejected_extractions": project.rejected_facts[:200],
        "facts": [f.model_dump(mode="json") for f in project.facts],
        "ari": round(ari, 2), "ari_note": ari_mod.ARI_NOTE, "exposure_inr": round(exposure, 2),
        "contributors": ari_mod.contributors(findings), "by_severity": sev, "by_cag_mode": cagm,
        "findings": [_tidy_finding(f.model_dump(mode="json")) for f in findings], "check_errors": errors,
        "modules": modules, "ai": {"status": ai_status, "row_recovery": ai_rows,
                                   "ai_records": sum(1 for s in project.structures if s.method == "ai")},
        "technical": {**tech, "register": register,
                                          "curves": [c.model_dump(mode="json") for c in project.curves],
                                          "gradients": [g.model_dump(mode="json") for g in project.gradients],
                                          "tcs_segments": [s.model_dump(mode="json") for s in project.tcs_segments],
                                          "vertical_curves": [v.model_dump(mode="json") for v in project.vertical_curves],
                                          "k_table": [k.model_dump(mode="json") for k in project.k_table],
                                          "geometry_checked": project.meta.get("geometry_checked"),
                                          "truth": truth, "alignment": alignment, "risk": residual},
        "meta": {k: v for k, v in project.meta.items() if k not in ("summary_rows", "bidder_rows") and not k.startswith("_")},
        "merkle": roots, "graph": graph, "timings": timings,
        "synthetic_notice": None if project.provenance == "REAL" else "Sample DPR pack (demonstration)",
    }
    res["memo"] = ai.draft_memo(res, ai_client, cache_dir or Path("var/cache/llm"))
    if res["memo"].get("text"):
        res["memo"]["text"] = tidy_text(res["memo"]["text"])
    return res


def run_audit(pack_dir: Path, **kw) -> dict[str, Any]:
    timings: dict[str, float] = {}
    t = time.perf_counter()
    project = load_pack(pack_dir, kw.pop("provenance", None))
    timings["ingest_ms"] = round((time.perf_counter() - t) * 1000, 1)
    t0 = time.perf_counter()
    res = run_project(project, timings=timings, **kw)
    timings["total_ms"] = round(timings["ingest_ms"] + (time.perf_counter() - t0) * 1000, 1)
    res["_project"] = project
    return res


def llm_requested() -> bool:
    return os.environ.get("RAKSHAK_LLM_PROVIDER", "none").lower() in ("anthropic", "ollama")
