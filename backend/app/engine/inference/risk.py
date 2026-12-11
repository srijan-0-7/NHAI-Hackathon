"""Residual risk: what the review may have missed, stated as numbers a reviewer can act on.

1. Unread structures – capture–recapture (Lincoln–Petersen with Chapman's correction, stratified by type).
   Schedule B's lists and the labels on the plan & profile are two independent "captures" of the project's
   structures by the reader. With n_A read from one, n_B from the other and m in both:
       N̂ = (n_A + 1)(n_B + 1)/(m + 1) − 1
       Var(N̂) = (n_A + 1)(n_B + 1)(n_A − m)(n_B − m) / ((m + 1)²(m + 2))
   N̂ − |A ∪ B| estimates the structures that neither read found. Its upper bound does not rely on the Chapman
   variance (which is zero when one list contains the other): each read's capture rate is bounded below by a
   one-sided Clopper–Pearson bound (p_A ≥ L(m; n_B), p_B ≥ L(m; n_A), each at 97.5 % so that both hold at 95 %),
   and the share missed by both is at most q = (1 − p_A)(1 − p_B), so unseen ≤ |A ∪ B| · q / (1 − q).
   Assumes the two captures are independent
   and every structure of a type is equally likely to be captured; positive dependence (a structure missing
   from both because it was dropped from the design) makes N̂ an underestimate, which is stated.
2. Precision bound per rule from the officer's decisions (Clopper–Pearson exact interval):
       k confirmed of n reviewed  →  lower 95 % bound  B(0.05; k, n − k + 1)
   (0 errors in n: lower bound 0.05^(1/n)).
3. Sampling plan for the structures the tool found consistent. The officer checks a seeded random sample;
   a Wald sequential probability ratio test (H0: miss rate ≤ p0, H1: miss rate ≥ p1, errors α, β) says when to
   stop:
       after s errors in n checks,  Λ = s·ln(p1/p0) + (n − s)·ln((1 − p1)/(1 − p0))
       accept H0 when Λ ≤ ln(β/(1 − α));  reject when Λ ≥ ln((1 − β)/α)
   and the equivalent fixed zero-failure sample (hypergeometric, finite population) is given too.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

from scipy.stats import beta as beta_dist
from scipy.stats import hypergeom


def chapman(n_a: int, n_b: int, m: int) -> tuple[float, float]:
    n = (n_a + 1) * (n_b + 1) / (m + 1) - 1
    var = (n_a + 1) * (n_b + 1) * (n_a - m) * (n_b - m) / ((m + 1) ** 2 * (m + 2))
    return n, var


def capture_recapture(clusters: list[dict[str, Any]], a: str = "schedule", b: str = "plan_profile",
                      type_label: dict[str, str] | None = None) -> dict[str, Any] | None:
    strata: dict[str, list[int]] = {}
    for c in clusters:
        roles = {r.role for r in c["records"]}
        s = strata.setdefault(c["stype"], [0, 0, 0])
        s[0] += a in roles
        s[1] += b in roles
        s[2] += a in roles and b in roles
    rows, n_hat, var, seen = [], 0.0, 0.0, 0
    unestimable = []
    for st, (na, nb, m) in sorted(strata.items()):
        if na == 0 or nb == 0:
            continue  # this type is not recorded by one of the two reads: no estimate for it
        if m == 0:
            unestimable.append(st)
            continue
        nh, v = chapman(na, nb, m)
        u = na + nb - m
        n_hat += max(nh, u)
        var += v
        seen += u
        rows.append({"stype": st, "label": (type_label or {}).get(st, st), "n_a": na, "n_b": nb, "m": m, "seen": u,
                     "n_hat": round(nh, 1), "unseen": round(max(0.0, nh - u), 1)})
    if not rows:
        return None
    sd = math.sqrt(var)
    unseen = max(0.0, n_hat - seen)
    na_t, nb_t, m_t = (sum(r[k] for r in rows) for k in ("n_a", "n_b", "m"))
    pa_lo, pb_lo = precision_lower_bound(m_t, nb_t, 0.975), precision_lower_bound(m_t, na_t, 0.975)
    q = (1 - pa_lo) * (1 - pb_lo)
    upper = max(n_hat + 1.96 * sd - seen, seen * q / (1 - q) if q < 1 else float("inf"))
    return {"channels": [a, b], "strata": rows, "seen": seen, "n_hat": round(n_hat, 1),
            "ci95": [round(max(seen, n_hat - 1.96 * sd), 1), round(seen + upper, 1)],
            "capture_rate_lower": {a: round(pa_lo, 4), b: round(pb_lo, 4)}, "missed_by_both_upper": round(q, 6),
            "unseen": round(unseen, 1), "unseen_ci95_upper": round(upper, 2),
            "completeness": round(seen / n_hat, 4) if n_hat else None, "unestimable_types": unestimable,
            "method": "Chapman-corrected Lincoln–Petersen, stratified by structure type",
            "assumption": "The two reads miss structures independently; a structure missing from both documents is not counted."}


def clopper_pearson(k: int, n: int, conf: float = 0.95) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    a = 1 - conf
    lo = 0.0 if k == 0 else float(beta_dist.ppf(a / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(beta_dist.ppf(1 - a / 2, k + 1, n - k))
    return lo, hi


def precision_lower_bound(k: int, n: int, conf: float = 0.95) -> float:
    """One-sided lower confidence bound on precision after k confirmed of n reviewed."""
    if n == 0:
        return 0.0
    if k == n:
        return (1 - conf) ** (1 / n)
    return float(beta_dist.ppf(1 - conf, k, n - k + 1)) if k > 0 else 0.0


def sprt_plan(p0: float = 0.02, p1: float = 0.10, alpha: float = 0.05, beta: float = 0.05) -> dict[str, Any]:
    step_ok = math.log((1 - p1) / (1 - p0))
    step_err = math.log(p1 / p0)
    acc, rej = math.log(beta / (1 - alpha)), math.log((1 - beta) / alpha)
    return {"p0": p0, "p1": p1, "alpha": alpha, "beta": beta, "step_ok": step_ok, "step_err": step_err,
            "accept_at": acc, "reject_at": rej, "clean_checks_to_accept": math.ceil(acc / step_ok),
            "errors_to_reject_immediately": math.ceil(rej / step_err)}


def zero_failure_n(population: int, p1: float = 0.10, alpha: float = 0.05) -> int | None:
    """Smallest sample with P(no error found | ≥ p1·N errors present) ≤ α (hypergeometric)."""
    d = max(1, math.ceil(p1 * population))
    for n in range(1, population + 1):
        if hypergeom.pmf(0, population, d, n) <= alpha:
            return n
    return None


def sampling_plan(register_rows: list[dict[str, Any]], seed: str, **kw) -> dict[str, Any]:
    clean = [r for r in register_rows if not r.get("findings")]
    order = sorted(clean, key=lambda r: hashlib.sha256(f"{seed}|{r['key']}".encode()).hexdigest())
    plan = sprt_plan(**kw)
    return {"population": len(clean), **plan, "fixed_zero_failure_n": zero_failure_n(len(clean), plan["p1"], plan["alpha"]) if clean else None,
            "sample": [{"key": r["key"], "type": r["type"], "chainage": r["chainage"]} for r in order[:80]],
            "seed": seed[:12],
            "how": ("Check the structures in this order against the drawings. After each one, mark it right or wrong; the test "
                    "stops as soon as the evidence is enough either way.")}


def precision_table(decisions: dict | None, rules: list[str]) -> list[dict[str, Any]]:
    out = []
    for rid in sorted(set(rules)):
        d = (decisions or {}).get(rid) or {}
        k, n = int(d.get("confirmed", 0)), int(d.get("reviewed", 0))
        if n:
            lo, hi = clopper_pearson(k, n)
            out.append({"rule_id": rid, "confirmed": k, "reviewed": n, "precision": round(k / n, 3),
                        "lower95": round(precision_lower_bound(k, n), 3), "ci95": [round(lo, 3), round(hi, 3)]})
    return out


def residual_risk(clusters, register_rows, findings, decisions, seed: str, type_label: dict[str, str]) -> dict[str, Any]:
    return {"capture_recapture": capture_recapture(clusters, type_label=type_label),
            "sampling": sampling_plan(register_rows, seed),
            "precision": precision_table(decisions, [f.rule_id for f in findings])}
