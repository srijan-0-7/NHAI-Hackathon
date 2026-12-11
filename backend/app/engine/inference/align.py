"""Order-preserving alignment of each document's structure list to Schedule B, and systematic chainage shifts.

Why: a drawing set or report drawn on another chainage system (an un-applied chainage equation, a realigned
stretch, a sheet with a constant offset) does not produce one chainage error – it produces a wall of them, and
once the offset is larger than the matching window every structure on that stretch shows up twice, as
"missing from the drawings" and "only in the drawings". A reviewer sees dozens of observations for one cause.

Method:
1. Sequence alignment (Needleman–Wunsch, global, order-preserving along the road). The reference sequence is
   Schedule B's structures sorted by chainage; the query is one document's (or one workbook sheet's) structures.
   A match scores a log-likelihood ratio:
       s(i, j) = s_type(type_i, type_j) + log[ p_same(Δ_ij − o_j) / p_null ]
       p_same(x) = w · Laplace(x; 0, b) + (1 − w) · U(−M, M),    p_null = U(−M, M)
   with o_j the local offset of the document around record j (0 in the first pass, then the running median of
   the matched Δ of its neighbours – an EM-style align / re-estimate loop, three passes). Gaps cost g each.
   The type sequence along the road (culvert, culvert, VUP, bridge …) is what makes the alignment robust to
   offsets far larger than the matching window.
2. Change-point segmentation of the matched offsets Δ_k (ordered by chainage) by optimal partitioning:
       minimise Σ_segments [ Σ_k min(|Δ_k − median_seg|, c) ] + β · (#segments)
   (exact dynamic programme, robust L1 cost capped at c so that one wrong chainage does not open a segment).
3. A segment of ≥ n_min structures with a common offset |median| > τ is a systematic shift: one observation
   (TS-CHAINAGE-SHIFT) that names the stretch, the offset and every structure on it; those records are then
   compared at their corrected chainage, so the individual chainage / omission observations collapse.
"""
from __future__ import annotations

import bisect
import math
from collections import defaultdict
from typing import Any

W_SAME, LAPLACE_B, MAX_SHIFT = 0.7, 10.0, 1000.0
GAP = -1.0
SEG_CAP, SEG_BETA = 30.0, 40.0
N_MIN, SHIFT_MIN, MAD_MAX = 3, 10.0, 5.0


def _key(r) -> tuple:
    s = r.source
    return (s.document, s.sheet)


def _llr(x: float) -> float:
    if abs(x) > MAX_SHIFT:
        return -math.inf
    p_same = W_SAME * math.exp(-abs(x) / LAPLACE_B) / (2 * LAPLACE_B) + (1 - W_SAME) / (2 * MAX_SHIFT)
    return math.log(p_same * 2 * MAX_SHIFT)


def _type_score(a: str, b: str, related: list[set]) -> float:
    if a == b:
        return 2.0
    if any(a in g and b in g for g in related):
        return -1.0
    return -math.inf


def needleman_wunsch(ref: list, qry: list, offsets: list[float], related: list[set]) -> list[tuple[int, int]]:
    n, m = len(ref), len(qry)
    NEG = -1e18
    S = [[NEG] * (m + 1) for _ in range(n + 1)]
    T = [[0] * (m + 1) for _ in range(n + 1)]  # 0 diag, 1 up (gap in qry), 2 left (gap in ref)
    S[0][0] = 0.0
    for i in range(1, n + 1):
        S[i][0], T[i][0] = i * GAP, 1
    for j in range(1, m + 1):
        S[0][j], T[0][j] = j * GAP, 2
    for i in range(1, n + 1):
        ri = ref[i - 1]
        for j in range(1, m + 1):
            qj = qry[j - 1]
            d = qj.chainage_m - ri.chainage_m - offsets[j - 1]
            ms = NEG
            if abs(d) <= MAX_SHIFT:
                ts = _type_score(ri.stype, qj.stype, related)
                if ts > -math.inf:
                    ms = S[i - 1][j - 1] + ts + _llr(d)
            up, left = S[i - 1][j] + GAP, S[i][j - 1] + GAP
            best = max(ms, up, left)
            S[i][j] = best
            T[i][j] = 0 if best == ms else 1 if best == up else 2
    pairs, i, j = [], n, m
    while i > 0 or j > 0:
        t = T[i][j]
        if i > 0 and j > 0 and t == 0:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and (j == 0 or t == 1):
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    return pairs


def _median(xs: list[float]) -> float:
    s = sorted(xs)
    k = len(s)
    return s[k // 2] if k % 2 else (s[k // 2 - 1] + s[k // 2]) / 2


def local_offsets(pairs, ref, qry, k: int = 3) -> list[float]:
    """Running median of matched Δ around each query record (k matched neighbours each side)."""
    if not pairs:
        return [0.0] * len(qry)
    js = [j for _, j in pairs]
    ds = [qry[j].chainage_m - ref[i].chainage_m for i, j in pairs]
    out = []
    for j in range(len(qry)):
        pos = min(range(len(js)), key=lambda t: abs(js[t] - j))
        lo, hi = max(0, pos - k), min(len(ds), pos + k + 1)
        out.append(_median(ds[lo:hi]))
    return out


def segment(deltas: list[float], cap: float = SEG_CAP, beta: float = SEG_BETA) -> list[tuple[int, int, float]]:
    """Optimal partitioning of a series into constant-offset segments (robust capped-L1 cost). Returns
    (start, end_exclusive, median) per segment."""
    n = len(deltas)
    if n == 0:
        return []
    cost = [[0.0] * (n + 1) for _ in range(n + 1)]
    med = [[0.0] * (n + 1) for _ in range(n + 1)]
    for a in range(n):
        srt: list[float] = []
        for b in range(a + 1, n + 1):
            bisect.insort(srt, deltas[b - 1])
            k = len(srt)
            m = srt[k // 2] if k % 2 else (srt[k // 2 - 1] + srt[k // 2]) / 2
            med[a][b] = m
            cost[a][b] = sum(min(abs(x - m), cap) for x in srt)
    F = [0.0] + [math.inf] * n
    back = [0] * (n + 1)
    for b in range(1, n + 1):
        for a in range(b):
            v = F[a] + cost[a][b] + beta
            if v < F[b]:
                F[b], back[b] = v, a
    segs, b = [], n
    while b > 0:
        a = back[b]
        segs.append((a, b, med[a][b]))
        b = a
    return list(reversed(segs))


def align_source(ref: list, qry: list, related: list[set], passes: int = 3) -> list[tuple[int, int]]:
    offsets = [0.0] * len(qry)
    pairs: list[tuple[int, int]] = []
    for _ in range(passes):
        pairs = needleman_wunsch(ref, qry, offsets, related)
        new = local_offsets(pairs, ref, qry)
        if new == offsets:
            break
        offsets = new
    return pairs


class ShiftMap:
    """Effective (corrected) chainage of a record: raw chainage minus the systematic offset of its stretch."""

    def __init__(self, shifts: list[dict[str, Any]] | None = None):
        self.shifts = shifts or []
        self._by = defaultdict(list)
        for s in self.shifts:
            self._by[(s["document"], s["sheet"])].append(s)

    def of(self, r) -> float:
        for s in self._by.get(_key(r), ()):
            if s["doc_from_m"] - 1 <= r.chainage_m <= s["doc_to_m"] + 1:
                return r.chainage_m - s["offset_m"]
        return r.chainage_m

    def shift_of(self, r) -> dict | None:
        for s in self._by.get(_key(r), ()):
            if s["doc_from_m"] - 1 <= r.chainage_m <= s["doc_to_m"] + 1:
                return s
        return None


def detect_shifts(records: list, related: list[set], roles: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """records: structure records in the project range. Returns (shifts, strips) where strips holds the matched
    offsets of every document for the alignment-strip view."""
    ref = sorted((r for r in records if r.role == "schedule"), key=lambda r: r.chainage_m)
    if len(ref) < N_MIN + 1:
        return [], []
    by_src: dict[tuple, list] = defaultdict(list)
    for r in records:
        if r.role != "schedule" and r.role in roles:
            by_src[_key(r)].append(r)
    shifts, strips = [], []
    for (doc, sheet), qry in sorted(by_src.items(), key=lambda kv: (kv[0][0], kv[0][1] or "")):
        if len(qry) < N_MIN + 1:
            continue
        qry.sort(key=lambda r: r.chainage_m)
        pairs = align_source(ref, qry, related)
        if not pairs:
            continue
        deltas = [qry[j].chainage_m - ref[i].chainage_m for i, j in pairs]
        segs = segment(deltas)
        strips.append({"document": doc, "sheet": sheet, "role": qry[0].role, "n_records": len(qry), "matched": len(pairs),
                       "points": [[round(ref[i].chainage_m, 1), round(d, 1)] for (i, _), d in zip(pairs, deltas)],
                       "segments": [[round(ref[pairs[a][0]].chainage_m, 1), round(ref[pairs[b - 1][0]].chainage_m, 1), round(m, 1)]
                                    for a, b, m in segs]})
        for a, b, m in segs:
            members = [(pairs[k], deltas[k]) for k in range(a, b) if abs(deltas[k] - m) <= MAD_MAX]
            if len(members) < N_MIN or abs(m) <= SHIFT_MIN:
                continue
            mad = _median([abs(d - m) for _, d in members])
            ms = [qry[j] for (i, j), _ in members]
            shifts.append({
                "document": doc, "sheet": sheet, "role": qry[0].role, "offset_m": round(m, 1), "mad_m": round(mad, 1),
                "n": len(members), "n_segment": b - a,
                "from_m": ref[members[0][0][0]].chainage_m, "to_m": ref[members[-1][0][0]].chainage_m,
                "doc_from_m": min(r.chainage_m for r in ms), "doc_to_m": max(r.chainage_m for r in ms),
                "members": [{"stype": qry[j].stype, "ref_m": ref[i].chainage_m, "doc_m": qry[j].chainage_m, "source": qry[j].source}
                            for (i, j), _ in members]})
    return shifts, strips
