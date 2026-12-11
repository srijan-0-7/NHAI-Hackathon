"""Simulation study for truth discovery (inference/truth.py): which value is right when DPR documents disagree?

Fully synthetic. Five "documents" with different reliabilities report a value (span / chainage / clearance) for
each structure; a document lists a structure with probability `coverage`, so some disputes involve only two
documents. A wrong value is one of three plausible alternatives. For every disputed item three rules pick the
value they believe:

  schedule-authority   Schedule B's value whenever Schedule B lists the structure, else majority vote
  majority vote        the most frequent value; ties broken at random
  Dawid–Skene (EM)     the posterior mode, with each document's reliability learnt from all items

Reported: accuracy on disputed items, accuracy on 2-document ties, and calibration of the Dawid–Skene posterior
(expected calibration error over 10 bins).

Usage: python evaluation/truth_sim.py [--runs 200] [--seed 7]
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.engine.inference.truth import dawid_skene  # noqa: E402

SCENARIOS = {
    # reliability of each document: schedule, report, plan & profile, GAD, estimate
    "one sloppy document": {"schedule": 0.97, "report": 0.95, "plan_profile": 0.97, "gad": 0.93, "estimate": 0.75},
    "schedule carries typos": {"schedule": 0.85, "report": 0.96, "plan_profile": 0.97, "gad": 0.95, "estimate": 0.85},
    "uniformly good": {"schedule": 0.97, "report": 0.97, "plan_profile": 0.97, "gad": 0.97, "estimate": 0.97},
}


def simulate(rel: dict[str, float], rng: random.Random, n_items: int = 200, coverage: float = 0.75, k_alt: int = 3):
    items, truth = [], []
    for _ in range(n_items):
        srcs = [s for s in rel if s == "schedule" or rng.random() < coverage]
        if len(srcs) < 2:
            srcs = ["schedule", rng.choice([s for s in rel if s != "schedule"])]
        obs = {s: (0 if rng.random() < rel[s] else rng.randint(1, k_alt)) for s in srcs}
        vals = sorted(set(obs.values()))
        items.append({"values": vals, "obs": {s: vals.index(v) for s, v in obs.items()}})
        truth.append(vals.index(0) if 0 in vals else None)
    return items, truth


def run(runs: int, seed: int) -> dict[str, dict[str, float]]:
    rng = random.Random(seed)
    out = {}
    for name, rel in SCENARIOS.items():
        c = Counter()
        bins = [[0, 0.0, 0.0] for _ in range(10)]  # n, sum posterior, n correct
        for _ in range(runs):
            items, truth = simulate(rel, rng)
            _, post, _ = dawid_skene(items)
            for it, p, t in zip(items, post, truth):
                if len(it["values"]) < 2 or t is None:
                    continue
                votes = Counter(it["obs"].values())
                top = max(votes.values())
                tied = [v for v, n in votes.items() if n == top]
                maj = rng.choice(tied)
                sch = it["obs"].get("schedule", maj)
                ds = max(range(len(p)), key=lambda k: p[k])
                c["n"] += 1
                c["ds"] += ds == t
                c["maj"] += maj == t
                c["sch"] += sch == t
                if len(tied) > 1:
                    c["ties"] += 1
                    c["ds_t"] += ds == t
                    c["maj_t"] += maj == t
                b = min(9, int(p[ds] * 10))
                bins[b][0] += 1
                bins[b][1] += p[ds]
                bins[b][2] += ds == t
        ece = sum(abs(s / n - k / n) * n for n, s, k in bins if n) / max(1, c["n"])
        out[name] = {"disputed": c["n"], "dawid_skene": c["ds"] / c["n"], "majority": c["maj"] / c["n"],
                     "schedule_authority": c["sch"] / c["n"], "ties": c["ties"],
                     "dawid_skene_on_ties": c["ds_t"] / c["ties"] if c["ties"] else None,
                     "majority_on_ties": c["maj_t"] / c["ties"] if c["ties"] else None, "ece": ece}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    res = run(a.runs, a.seed)
    print(f"Truth-discovery simulation: {a.runs} runs × 200 structures per scenario, seed {a.seed}\n")
    print(f"{'scenario':26s} {'disputed':>8s} {'schedule':>9s} {'majority':>9s} {'D–S':>7s} | {'ties':>6s} {'maj@tie':>8s} {'D–S@tie':>8s} | {'ECE':>6s}")
    for name, r in res.items():
        print(f"{name:26s} {r['disputed']:8d} {r['schedule_authority']:9.3f} {r['majority']:9.3f} {r['dawid_skene']:7.3f} | "
              f"{r['ties']:6d} {r['majority_on_ties'] or 0:8.3f} {r['dawid_skene_on_ties'] or 0:8.3f} | {r['ece']:6.3f}")


if __name__ == "__main__":
    main()
