"""Which document is wrong? Truth discovery across DPR documents.

When Schedule B, the DPR, the drawings, the GAD and the estimate disagree on a structure's chainage, span or
clearance, a reviewer has to decide which value is right before writing the observation. Majority vote breaks
down when only two documents disagree, and "Schedule B is always right" is wrong whenever the schedule itself
carries the typo. Here every document (each workbook sheet separately) is treated as a source with an unknown
reliability, estimated from its track record over *all* structures it lists, not only the disputed ones.

Model (Dawid & Skene 1979, one-coin variant; Beta prior on each source's reliability):
    each item i (one attribute of one structure) has a true value z_i among the K_i values observed for it;
    source d reports the true value with probability π_d, otherwise one of the other K_i − 1 values uniformly;
    π_d ~ Beta(a, b).
EM:
    E-step  P(z_i = v) ∝ Π_d [π_d if x_di = v else (1 − π_d)/(K_i − 1)]
    M-step  π_d = (a − 1 + Σ_i P(z_i = x_di)) / (a + b − 2 + n_d)          (MAP estimate)
Items where every source agrees still count: they are how a source earns its reliability.

Output: per disputed item the posterior of each candidate value and the source(s) most likely in error;
per source its reliability with a 90 % credible interval. The posterior is advisory: it ranks which document
to correct first. It never replaces the reviewer's decision.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from scipy.stats import beta as beta_dist

PRIOR_A, PRIOR_B = 8.0, 2.0  # prior mean 0.8: documents are usually right
ATTRS = ("chainage", "span", "clearance")
RULE_ATTR = {"TS-STRUCT-CHAINAGE": "chainage", "TS-STRUCT-SPAN": "span", "TS-STRUCT-CLEARANCE": "clearance"}


def source_id(rec) -> str:
    s = rec.source
    return f"{s.document} › {s.sheet}" if s.sheet else s.document


def _group_numeric(vals: list[tuple[str, float]], tol: float) -> tuple[list[float], dict[str, int]]:
    """Single-linkage groups of values within tol; returns group centres and source -> group index."""
    order = sorted(vals, key=lambda x: x[1])
    groups: list[list[tuple[str, float]]] = []
    for sid, v in order:
        if groups and v - groups[-1][-1][1] <= tol:
            groups[-1].append((sid, v))
        else:
            groups.append([(sid, v)])
    centres, obs = [], {}
    for k, g in enumerate(groups):
        xs = sorted(v for _, v in g)
        centres.append(xs[len(xs) // 2])
        for sid, _ in g:
            obs[sid] = k
    return centres, obs


def build_items(clusters: list[dict[str, Any]], eff_ch, ch_tol: float, vc_tol: float, span_part_of) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for c in clusters:
        def per_source(has=lambda r: True):
            got: dict[str, Any] = {}
            for r in sorted(c["records"], key=lambda r: abs(eff_ch(r) - c["anchor"]), reverse=True):
                if has(r):
                    got[source_id(r)] = r  # one record per source: the closest one that states the attribute
            return got
        by_src = per_source()
        if len(by_src) < 2:
            continue
        role = {sid: r.role for sid, r in by_src.items()}
        # chainage
        centres, obs = _group_numeric([(sid, eff_ch(r)) for sid, r in by_src.items()], ch_tol)
        items.append({"key": c["key"], "attr": "chainage", "values": centres, "obs": obs, "role": role})
        # span: a partial label ('4x35' of '4x35+8x30') supports the full arrangement it is part of
        spans = {sid: r.span_text for sid, r in per_source(lambda r: bool(r.span_text)).items()}
        if len(spans) >= 2:
            distinct = sorted(set(spans.values()))
            canon = {}
            for v in distinct:
                sup = [w for w in distinct if w != v and span_part_of(v, w)]
                canon[v] = sup[0] if len(sup) == 1 else v
            vals = sorted(set(canon.values()))
            items.append({"key": c["key"], "attr": "span", "values": vals,
                          "obs": {sid: vals.index(canon[v]) for sid, v in spans.items()}, "role": role})
        vcs = [(sid, round(r.vertical_clearance_m, 2))
               for sid, r in per_source(lambda r: r.vertical_clearance_m is not None).items()]
        if len(vcs) >= 2:
            centres, obs = _group_numeric(vcs, vc_tol)
            items.append({"key": c["key"], "attr": "clearance", "values": centres, "obs": obs, "role": role})
    return items


def dawid_skene(items: list[dict[str, Any]], a: float = PRIOR_A, b: float = PRIOR_B, iters: int = 200,
                tol: float = 1e-9) -> tuple[dict[str, float], list[list[float]], int]:
    sources = sorted({s for it in items for s in it["obs"]})
    # initialise with (soft) majority vote
    post: list[list[float]] = []
    for it in items:
        k = len(it["values"])
        votes = [0.0] * k
        for v in it["obs"].values():
            votes[v] += 1
        tot = sum(votes)
        post.append([x / tot for x in votes])
    pi = {s: a / (a + b) for s in sources}
    n_iter = 0
    for n_iter in range(1, iters + 1):
        # M-step
        agree, n = defaultdict(float), defaultdict(int)
        for it, p in zip(items, post):
            for s, v in it["obs"].items():
                agree[s] += p[v]
                n[s] += 1
        new_pi = {s: min(0.999, max(0.001, (a - 1 + agree[s]) / (a + b - 2 + n[s]))) for s in sources}
        # E-step
        new_post = []
        for it in items:
            k = len(it["values"])
            if k == 1:
                new_post.append([1.0])
                continue
            lp = [0.0] * k
            for v in range(k):
                for s, x in it["obs"].items():
                    lp[v] += math.log(new_pi[s]) if x == v else math.log((1 - new_pi[s]) / (k - 1))
            m = max(lp)
            w = [math.exp(x - m) for x in lp]
            z = sum(w)
            new_post.append([x / z for x in w])
        delta = max(abs(new_pi[s] - pi[s]) for s in sources) if sources else 0.0
        pi, post = new_pi, new_post
        if delta < tol:
            break
    return pi, post, n_iter


def _fmt(attr: str, v) -> str:
    if attr == "chainage":
        km, rem = divmod(int(round(v)), 1000)
        return f"Km {km}+{rem:03d}"
    if attr == "clearance":
        return f"{v:.2f} m"
    return str(v).replace("x", " × ") + " m"


def discover(clusters: list[dict[str, Any]], eff_ch, ch_tol: float, vc_tol: float, span_part_of,
             role_label: dict[str, str]) -> dict[str, Any]:
    items = build_items(clusters, eff_ch, ch_tol, vc_tol, span_part_of)
    if not items:
        return {"items": [], "sources": [], "disputed": 0, "iterations": 0}
    pi, post, n_iter = dawid_skene(items)
    a_cnt, n_cnt, dis_cnt = defaultdict(float), defaultdict(int), defaultdict(int)
    for it, p in zip(items, post):
        for s, v in it["obs"].items():
            a_cnt[s] += p[v]
            n_cnt[s] += 1
            dis_cnt[s] += len(it["values"]) > 1
    roles = {}
    for it in items:
        roles.update(it["role"])
    sources = []
    for s in sorted(pi, key=lambda s: (pi[s], s)):
        aa, bb = PRIOR_A + a_cnt[s], PRIOR_B + n_cnt[s] - a_cnt[s]
        sources.append({"source": s, "role": roles.get(s), "role_label": role_label.get(roles.get(s), roles.get(s)),
                        "reliability": round(pi[s], 4), "ci90": [round(float(beta_dist.ppf(0.05, aa, bb)), 3), round(float(beta_dist.ppf(0.95, aa, bb)), 3)],
                        "items": n_cnt[s], "in_disputes": dis_cnt[s], "expected_errors": round(n_cnt[s] - a_cnt[s], 2)})
    out_items = []
    for it, p in zip(items, post):
        if len(it["values"]) < 2:
            continue
        best = max(range(len(p)), key=lambda k: p[k])
        cands = []
        for k, v in enumerate(it["values"]):
            sup = sorted(s for s, x in it["obs"].items() if x == k)
            cands.append({"value": v, "display": _fmt(it["attr"], v), "posterior": round(p[k], 4), "sources": sup,
                          "roles": sorted({it["role"][s] for s in sup})})
        cands.sort(key=lambda c: -c["posterior"])
        wrong = sorted((s for s, x in it["obs"].items() if x != best), key=lambda s: pi[s])
        # what the two simple rules would have said, for comparison
        votes = defaultdict(int)
        for x in it["obs"].values():
            votes[x] += 1
        top = max(votes.values())
        majority = [k for k, n in votes.items() if n == top]
        sched = next((x for s, x in it["obs"].items() if it["role"][s] == "schedule"), None)
        pb = p[best]
        out_items.append({
            "key": it["key"], "attr": it["attr"], "candidates": cands,
            "map": _fmt(it["attr"], it["values"][best]), "posterior": round(pb, 4),
            "verdict": "clear" if pb >= 0.95 else "probable" if pb >= 0.75 else "balanced",
            "likely_wrong": [{"source": s, "role": it["role"][s], "role_label": role_label.get(it["role"][s], it["role"][s]),
                              "reliability": round(pi[s], 3)} for s in wrong],
            "majority_tie": len(majority) > 1, "majority_agrees": majority == [best],
            "schedule_agrees": sched == best if sched is not None else None})
    return {"items": out_items, "sources": sources, "disputed": len(out_items), "iterations": n_iter,
            "items_total": len(items), "model": "Dawid–Skene (one-coin), Beta(8,2) prior, EM"}


def annotate(findings, truth: dict[str, Any]) -> int:
    """Attach the posterior to the matching chainage / span / clearance observations."""
    idx = {(it["key"], it["attr"]): it for it in truth.get("items", [])}
    n = 0
    for f in findings:
        attr = RULE_ATTR.get(f.rule_id)
        it = idx.get((f.data.get("structure_key"), attr)) if attr else None
        if it is None:
            continue
        wrong = it["likely_wrong"]
        f.data["truth"] = {"attr": attr, "map": it["map"], "posterior": it["posterior"], "verdict": it["verdict"],
                           "candidates": it["candidates"], "likely_wrong": wrong}
        if it["verdict"] == "balanced":
            line = (f" The documents are evenly balanced (best supported value {it['map']}, posterior {it['posterior']:.2f}): "
                    "confirm against the design basis before correcting.")
        else:
            who = ", ".join(f"{w['role_label']} ({w['source']})" for w in wrong[:2])
            line = (f" Most probable value {it['map']} (posterior {it['posterior']:.2f}); "
                    f"document most likely in error: {who}.")
        f.data["action"] = (f.data.get("action") or "").rstrip() + line
        n += 1
    return n
