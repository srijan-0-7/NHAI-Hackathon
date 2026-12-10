"""RAKSHAK Assist – the AI layer, built so that it can never introduce an unsupported fact.

Providers (env RAKSHAK_LLM_PROVIDER):
  * "ollama"    – a model running on the reviewer's own machine (http://localhost:11434, model env RAKSHAK_OLLAMA_MODEL,
                  default "qwen2.5:7b-instruct"). The only provider allowed for REAL / uploaded (restricted) data.
  * "anthropic" – the Anthropic API (ANTHROPIC_API_KEY); synthetic / public data only.
  * "none"      – default. Everything below still works with deterministic fall-backs.

1. Grounded row recovery. Table rows that look like structure rows (one chainage, a table of structures on the
   page) but that the rules could not read are sent to the model with their table context. The model returns
   {type, chainage, span} copied from the row. A value is accepted only if it is printed in that row (chainage and
   span digits verbatim; the type word in the row or the table title). Accepted records are marked method="ai" and
   carry the same page/row evidence as rule-read records. Everything else is rejected and listed.
2. Review memo. A covering memo for the DPR consultant is drafted from the verified observations only (never from
   the documents). Every number and observation ID in the draft must exist in the observation list; otherwise the
   deterministic memo is used. Without a provider the deterministic memo is produced.

All model responses are cached on disk by SHA-256 of (provider, model, prompt): reviews are reproducible offline.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from app.engine.extract.technical import (CULVERT_TYPES, TYPE_LABEL, _cells, _src, chainages, norm_span, prenormalise,
                                          structure_type, structure_types)
from app.engine.models import Project, StructureRecord

log = logging.getLogger("rakshak.engine.ai")
TYPES = [k for k in TYPE_LABEL if k != "culvert"]
DEC_KM_RX = re.compile(r"(?<![\d.+])(\d{1,3}\.\d{3})(?![\d+])")


def _ai_chainage(raw: str) -> float | None:
    """'12+345', 'Km 12+345' or '12.345' (km) -> metres."""
    chs = chainages(raw)
    if len(chs) == 1:
        return chs[0]
    m = DEC_KM_RX.search(raw)
    return round(float(m.group(1)) * 1000, 1) if m else None


class Client(Protocol):
    model: str
    local: bool

    def complete(self, system: str, user: str) -> str: ...


class OllamaClient:
    """A model served by Ollama on this machine: nothing leaves the computer."""
    local = True

    def __init__(self, model: str | None = None, host: str | None = None, timeout: float = 120.0):
        self.model = model or os.environ.get("RAKSHAK_OLLAMA_MODEL", "qwen2.5:7b-instruct")
        self.host = (host or os.environ.get("RAKSHAK_OLLAMA_HOST", "http://127.0.0.1:11434")).rstrip("/")
        if not re.match(r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$", self.host):
            raise PermissionError("Ollama host must be on this machine (localhost) so restricted data stays local")
        self.timeout = timeout

    def complete(self, system: str, user: str) -> str:
        body = json.dumps({"model": self.model, "stream": False, "format": "json", "options": {"temperature": 0},
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}).encode()
        req = urllib.request.Request(f"{self.host}/api/chat", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 – localhost only (checked above)
            return json.loads(r.read())["message"]["content"]


class AnthropicClient:
    local = False

    def __init__(self, model: str | None = None):
        import anthropic

        self.model = model or os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5")
        self.client = anthropic.Anthropic(timeout=60, max_retries=1)

    def complete(self, system: str, user: str) -> str:
        resp = self.client.messages.create(model=self.model, max_tokens=4000, system=system,
                                           messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in resp.content if b.type == "text")


def provider() -> str:
    return os.environ.get("RAKSHAK_LLM_PROVIDER", "none").strip().lower()


def get_client(provenance: str) -> tuple[Client | None, str]:
    """The configured client, or None with the reason. Restricted data only ever goes to a local model."""
    p = provider()
    try:
        if p == "ollama":
            return OllamaClient(), "local model (Ollama)"
        if p == "anthropic":
            if provenance == "REAL":
                return None, "restricted data is never sent to an external service – use a local model (RAKSHAK_LLM_PROVIDER=ollama)"
            if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
                return None, "no API key"
            return AnthropicClient(), "Anthropic API"
    except Exception as e:  # pragma: no cover – missing SDK etc.
        return None, f"{type(e).__name__}: {e}"
    return None, "AI assist not enabled (RAKSHAK_LLM_PROVIDER=none) – deterministic reading only"


def _cached(client: Client, system: str, user: str, cache_dir: Path) -> str:
    key = hashlib.sha256(f"{type(client).__name__}|{client.model}|{system}|{user}".encode()).hexdigest()
    path = Path(cache_dir) / f"ai-{key}.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    out = client.complete(system, user)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(out, encoding="utf-8")
    return out


def _json(text: str) -> Any:
    m = re.search(r"(\[.*\]|\{.*\})", text, re.S)
    return json.loads(m.group(1) if m else text)


# ------------------------------------------------------------------------------------------------ 1. row recovery
ROW_SYSTEM = ("You read rows of tables from an Indian highway Detailed Project Report (contract schedules, design reports, "
              "cost estimates). For each numbered row, say which structure it describes. Return ONLY JSON: "
              "{\"rows\": [{\"i\": <row number>, \"type\": one of " + json.dumps(TYPES) + " or null, "
              "\"chainage\": the design chainage exactly as printed (e.g. \"12+345\") or null, "
              "\"span\": the span arrangement exactly as printed (e.g. \"2 x 10.0\") or null}]}. "
              "Copy values from the row; never compute, convert or guess. Use null when the row does not state it.")


def _candidate_rows(project: Project) -> list[dict]:
    """Rows that look like structure rows but produced no record: one chainage, ≥ 3 cells, on a page that is about
    structures, not a stretch (TCS / from–to) row."""
    read = {(s.source.document, s.source.page, s.source.sheet, s.source.row) for s in project.structures}
    read_q = {(s.source.document, (s.source.quote or "")[:60]) for s in project.structures}
    out = []
    for doc in project.documents:
        role = project.doc_roles.get(doc.name)
        if role not in ("schedule", "report", "estimate"):
            continue
        for page in doc.pages:
            if role == "estimate" and not (page.sheet and re.search(r"culvert|bridge|grade|struct|underpass|flyover", page.sheet, re.I)):
                continue
            page_types = structure_types(page.text)
            if not page_types:
                continue
            title = next((r for r in page.rows[:12] if structure_types(r) and not chainages(r)), "")
            for i, row in enumerate(page.rows, start=1):
                chs = chainages(row)
                km_tokens = DEC_KM_RX.findall(row)
                if not (len(chs) == 1 or (not chs and len(km_tokens) == 1)) or len(_cells(row)) < 3 or re.search(r"\bTCS\b|\bto\b", row, re.I):
                    continue
                if not chs and not (structure_types(row) or structure_types(title)):
                    continue
                if (doc.name, page.number if page.sheet is None else None, page.sheet, i) in read or (doc.name, row[:60]) in read_q:
                    continue
                out.append({"doc": doc, "page": page, "row_no": i, "row": row, "title": title, "role": role})
    return out


def _grounded(c: dict, item: dict) -> tuple[StructureRecord | None, str]:
    row, title = c["row"], c["title"]
    st = item.get("type")
    if st not in TYPES:
        return None, "type not in vocabulary"
    ch = _ai_chainage(str(item.get("chainage") or ""))
    flat = re.sub(r"\s", "", row)
    if ch is None:
        return None, "no chainage"
    km, m = divmod(int(round(ch)), 1000)
    if f"{km}+{m:03d}" not in flat and f"{km}.{m:03d}" not in flat and str(int(round(ch))) not in flat:
        return None, "chainage not printed in the row"
    chs = [ch]
    if st not in structure_types(row) and st not in structure_types(title):
        return None, "structure type not stated in the row or its table title"
    span = None
    if item.get("span"):
        span = norm_span(str(item["span"]), st)
        if not span or span != norm_span(prenormalise(row), st):
            return None, "span not printed in the row"
    rec = StructureRecord(stype=st, chainage_m=chs[0], role=c["role"], span_text=span, source=_src(c["doc"], c["page"], row, row=c["row_no"]))
    rec.method = "ai"
    return rec, "accepted"


def recover_rows(project: Project, client: Client, cache_dir: Path, batch: int = 25) -> dict:
    cands = _candidate_rows(project)
    accepted, rejected = [], []
    for k in range(0, len(cands), batch):
        part = cands[k:k + batch]
        user = "\n".join(f"Row {j}: [table: {c['title'][:80]}] {c['row'][:200]}" for j, c in enumerate(part, start=1))
        try:
            data = _json(_cached(client, ROW_SYSTEM, user, cache_dir))
            items = data.get("rows", data) if isinstance(data, dict) else data
        except Exception as e:
            rejected.append({"row": "(batch)", "reason": f"model error: {type(e).__name__}"})
            continue
        for it in items if isinstance(items, list) else []:
            j = it.get("i") if isinstance(it, dict) else None
            if not isinstance(j, int) or not 1 <= j <= len(part) or it.get("type") is None:
                continue
            rec, why = _grounded(part[j - 1], it)
            if rec:
                accepted.append(rec)
            else:
                rejected.append({"row": part[j - 1]["row"][:120], "document": part[j - 1]["doc"].name, "reason": why,
                                 "proposed": {kk: it.get(kk) for kk in ("type", "chainage", "span")}})
    project.structures += accepted
    return {"candidates": len(cands), "accepted": len(accepted), "rejected": len(rejected), "rejected_rows": rejected[:30],
            "accepted_rows": [{"document": r.source.document, "page": r.source.page, "sheet": r.source.sheet, "row": r.source.row,
                               "type": r.stype, "chainage_m": r.chainage_m, "span": r.span_text} for r in accepted[:50]]}


# ------------------------------------------------------------------------------------------------ 2. review memo
SEV_WORD = {"CRITICAL": "Critical", "MAJOR": "Major", "MINOR": "Minor", "ADVISORY": "Advisory"}


def deterministic_memo(res: dict) -> str:
    f = res["findings"]
    by = res.get("by_severity", {})
    reg = ((res.get("technical") or {}).get("register") or {}).get("summary") or {}
    lines = [f"Subject: Technical review of the DPR – {res['project']['name']}", "",
             f"The DPR submission ({len(res['documents'])} documents) has been reviewed for technical-schedule consistency and compliance. "
             f"{len(f)} observations are raised: " + ", ".join(f"{by[k]} {SEV_WORD[k]}" for k in SEV_WORD if by.get(k)) + "."]
    if reg:
        lines.append(f"{reg.get('structures', 0)} structures were traced across the contract schedule, reports, drawings and estimate; "
                     f"{reg.get('with_observations', 0)} show a discrepancy.")
    for sev in SEV_WORD:
        items = [x for x in f if x["severity"] == sev]
        if not items:
            continue
        lines += ["", f"{SEV_WORD[sev]} observations ({len(items)}):"]
        for x in items[:12]:
            lines.append(f"  [{x['finding_id']}] {x['title']}. Action: {(x.get('data') or {}).get('action') or 'verify and correct'}")
        if len(items) > 12:
            lines.append(f"  … and {len(items) - 12} more (see the observation sheet).")
    lines += ["", "The consultant is requested to reply to each observation in the attached sheet (column 'Consultant reply') "
                  "and to resubmit the corrected documents.", "",
              "Machine-generated draft – to be reviewed and signed by the NHAI officer."]
    return "\n".join(lines)


MEMO_SYSTEM = ("You draft a short, formal covering memo from an NHAI reviewing officer to a DPR consultant. Use ONLY the observations "
               "given (JSON). Group them by theme, most severe first, cite each observation by its id in square brackets, and ask for a "
               "point-by-point reply. Do not add any number, chainage, quantity or fact that is not in the observations. "
               "Return ONLY JSON {\"memo\": \"…\"}.")


def validate_memo(memo: str, res: dict) -> str | None:
    """None if the memo is grounded in the observations, else the reason it is rejected."""
    ids = {x["finding_id"] for x in res["findings"]}
    cited = set(re.findall(r"\[([A-Za-z0-9\-]+)\]", memo))
    if not cited:
        return "no observation cited"
    if cited - ids:
        return f"cites unknown observations: {sorted(cited - ids)[:3]}"
    corpus = json.dumps(res["findings"], ensure_ascii=False) + json.dumps(res["project"]) + json.dumps(res.get("by_severity", {}))
    known = set(re.findall(r"\d+(?:[.+]\d+)?", corpus))
    for num in re.findall(r"\d+(?:[.+]\d+)?", re.sub(r"\[[^\]]*\]", " ", memo)):
        if num not in known and not (len(num) <= 2 and int(float(num.replace('+', '.'))) <= len(res["findings"])):
            return f"number '{num}' is not in the observations"
    return None


def draft_memo(res: dict, client: Client | None, cache_dir: Path) -> dict:
    base = deterministic_memo(res)
    if client is None or not res["findings"]:
        return {"text": base, "by": "template", "note": None}
    obs = [{"id": x["finding_id"], "severity": x["severity"], "title": x["title"],
            "action": (x.get("data") or {}).get("action")} for x in res["findings"][:60]]
    try:
        out = _json(_cached(client, MEMO_SYSTEM, json.dumps({"project": res["project"]["name"], "observations": obs}, ensure_ascii=False), cache_dir))
        text = out.get("memo") if isinstance(out, dict) else None
        if not text:
            raise ValueError("empty memo")
        why = validate_memo(text, res)
        if why:
            return {"text": base, "by": "template", "note": f"AI draft rejected: {why}"}
        return {"text": text.strip() + "\n\nMachine-generated draft – to be reviewed and signed by the NHAI officer.",
                "by": f"AI ({client.model}), validated", "note": None}
    except Exception as e:
        return {"text": base, "by": "template", "note": f"AI draft unavailable: {type(e).__name__}"}
