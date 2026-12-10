"""Adapter for the restricted hackathon sample DPR pack (REAL provenance).

The pack is read in place (never copied into the repository) and never sent to an external service.
Selected inputs (see DATA_INVENTORY.md for the full file list and the gap table):
  * DPR main report PDF            -> dpr_pdf (fact extraction, completeness, standards citations)
  * Summary presentation (PPTX)      -> presentation (fact extraction for cross-document checks)
  * Cost estimate workbook         -> current BOQ from the 'Abs*' abstract sheets; all other sheets as rows
  * every other PDF (contract schedules, TCS schedule, plan & profile, GADs, design reports) -> page text, visual rows
    and text blocks for the technical-schedule checks (structures, curves, gradients, TCS coverage)
  * every other workbook (e.g. a curve report) -> sheet rows as text (no BOQ parsing)
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from app.engine.ingest.pack import MAX_FILE_MB, _sheet_rows, parse_boq_rows, read_pdf, read_pptx, sha256_file
from app.engine.models import Document, Page, Project, SourceRef

import os

# File-name fragments used to locate inputs inside the supplied pack (override with env vars).
PATTERNS = {"dpr": os.environ.get("RAKSHAK_PACK_DPR", "Main Report"), "deck": os.environ.get("RAKSHAK_PACK_DECK", "PPT"),
            "estimate": os.environ.get("RAKSHAK_PACK_ESTIMATE", "Cost Estimate")}


def referenced_by_recap(path: Path) -> set[str]:
    """Sheets referenced (directly) from formulas on recap/summary sheets."""
    import re as _re

    wb = load_workbook(path, read_only=True)
    out: set[str] = set()
    for ws in wb.worksheets:
        if "recap" not in ws.title.lower():
            continue
        for row in ws.iter_rows(values_only=True):
            for c in row:
                if isinstance(c, str) and c.startswith("="):
                    out |= {m.strip("'") for m in _re.findall(r"('[^']+'|[A-Za-z][\w.\- ]*)!", c)}
    return out


def _re_mode(title: str) -> str | None:
    import re as _re

    m = _re.search(r"\(([A-Za-z]+)\)", title)  # 'RECAP (HAM)' / 'RECAP (EPC)': procurement modes have different cost build-ups
    return m.group(1).upper() if m else None


def find(root: Path, needle: str, suffix: str) -> Path | None:
    return next((p for p in sorted(root.rglob(f"*{suffix}")) if needle.lower() in p.name.lower()), None)


def load_real_pack(root: Path) -> Project:
    root = Path(root)
    project = Project(project_id="supplied", name="Supplied hackathon DPR pack (restricted)",
                      provenance="REAL")
    found: dict[str, Path] = {}
    for key, suffix in (("dpr", ".pdf"), ("deck", ".pptx"), ("estimate", ".xlsx")):
        if (hit := find(root, PATTERNS[key], suffix)):
            found[hit.name] = hit
    if (p := find(root, PATTERNS["dpr"], ".pdf")):
        project.documents.append(read_pdf(p, "REAL"))
    if (p := find(root, PATTERNS["deck"], ".pptx")):
        project.documents.append(read_pptx(p, "REAL"))
    if (p := find(root, PATTERNS["estimate"], ".xlsx")):
        doc = Document(name=p.name, kind="boq_xlsx", sha256=sha256_file(p), provenance="REAL")
        try:
            wb = load_workbook(p, data_only=True)
            for n, ws in enumerate(wb.worksheets, start=1):
                if not ws.title.lower().startswith("abs"):
                    # other sheets (structure lists, TCS, measurements) are read as rows for the technical checks
                    raw = [" | ".join("" if c is None else str(c) for c in r) for r in ws.iter_rows(values_only=True)]
                    while raw and not raw[-1].replace("|", "").strip():
                        raw.pop()
                    if raw:
                        doc.pages.append(Page(document=p.name, number=n, text="\n".join(raw), rows=raw, sheet=ws.title))
                    continue
                rows = _sheet_rows(ws)
                row_strs = [" | ".join("" if c is None else str(c) for c in r) for r in rows]
                doc.pages.append(Page(document=p.name, number=n, text="\n".join(row_strs), rows=row_strs, sheet=ws.title))
                lines, totals, _ = parse_boq_rows(_sheet_rows(ws, propagate=False), p.name, ws.title, "REAL", "REAL", header_rows=rows)
                project.boq += lines
                project.totals += totals
            project.meta["summary_referenced_sheets"] = sorted(referenced_by_recap(p))
            for ws in wb.worksheets:  # recap rows become cell-anchored facts (e.g. Total Project Cost)
                if "recap" not in ws.title.lower():
                    continue
                for i, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    label = next((c for c in row if isinstance(c, str) and c.strip()), None)
                    val = next((c for c in row if isinstance(c, (int, float)) and not isinstance(c, bool)), None)
                    if label and val is not None and label.lower().startswith("total project cost"):
                        mode = _re_mode(ws.title)
                        project.meta.setdefault("summary_rows", []).append({"label": label, "value": val, "entity": f"project ({mode})" if mode else "project", "source": SourceRef(
                            document=p.name, sheet=ws.title, row=i, cell=f"C{i}", quote=f"{label} | {val:,.2f}", provenance="REAL").model_dump()})
        except Exception as e:
            doc.parse_error = f"could not read workbook: {type(e).__name__}: {e}"
        project.documents.append(doc)
    used = {p.resolve() for p in found.values()}
    for f in sorted(root.rglob("*")):
        # drawing volumes can be several hundred MB of raster; only their text layer is read, so allow them
        limit = 1024 if f.suffix.lower() == ".pdf" else MAX_FILE_MB
        if not f.is_file() or f.resolve() in used or f.stat().st_size > limit * 1024 * 1024:
            continue
        ext = f.suffix.lower()
        if ext == ".pdf":
            project.documents.append(read_pdf(f, "REAL"))
        elif ext in (".xlsx", ".xlsm"):
            project.documents.append(read_workbook_text(f))
        else:
            continue
        found[f.name] = f
    project.meta["real_pack_root"] = "restricted (path not recorded in outputs)"
    project.meta["_doc_paths"] = {name: str(path) for name, path in found.items()}
    return project


def read_workbook_text(path: Path) -> Document:
    """Sheets as text rows only (no BOQ parsing), for workbooks such as curve reports."""
    doc = Document(name=path.name, kind="sheet_text", sha256=sha256_file(path), provenance="REAL")
    try:
        wb = load_workbook(path, data_only=True, read_only=True)
        for n, ws in enumerate(wb.worksheets, start=1):
            rows, blank = [], 0
            for r in ws.iter_rows(values_only=True):  # some sheets declare a million rows; stop after a long blank run
                if all(c is None or str(c).strip() == "" for c in r):
                    blank += 1
                    if blank > 300:
                        break
                else:
                    blank = 0
                rows.append(" | ".join("" if c is None else str(c) for c in r))
            doc.pages.append(Page(document=path.name, number=n, text="\n".join(rows), rows=rows, sheet=ws.title))
    except Exception as e:
        doc.parse_error = f"could not read workbook: {type(e).__name__}: {e}"
    return doc


def load_real_pack_cached(root: Path, cache_dir: Path) -> Project:
    """Reading a full DPR pack (hundreds of drawing pages, large workbooks) takes about a minute; the parsed pack is
    cached locally (var/, git-ignored) and re-read only when a file in the folder changes."""
    import hashlib
    import pickle

    root = Path(root)
    sig = hashlib.sha256()
    for f in sorted(root.rglob("*")):
        if f.is_file():
            st = f.stat()
            sig.update(f"{f.relative_to(root)}|{st.st_size}|{int(st.st_mtime)}".encode())
    sig.update(b"v2")  # bump when the reader changes
    cache_dir = Path(cache_dir)
    path = cache_dir / f"pack-{sig.hexdigest()[:20]}.pkl"
    if path.exists():
        try:
            return pickle.loads(path.read_bytes())
        except Exception:
            path.unlink(missing_ok=True)
    project = load_real_pack(root)
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pickle.dumps(project))
    return project
