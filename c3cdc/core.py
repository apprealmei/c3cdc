import json
import math
import os
import time
from dataclasses import dataclass, asdict
from typing import List, Tuple, Optional


# -----------------------------
# Utility: 64-bit "gear-like" rolling hash (prototype)
# -----------------------------
def rolling_hash_update(h: int, b, gear_table: List[int]) -> int:
    # b can be int (0..255) OR a 1-byte bytes object
    if isinstance(b, (bytes, bytearray)):
        b = b[0]
    return ((h << 1) + gear_table[b]) & 0xFFFFFFFFFFFFFFFF


def make_gear_table(seed: int = 1337) -> List[int]:
    # deterministic pseudo-random table (256 x 64-bit)
    x = seed & 0xFFFFFFFFFFFFFFFF
    table = []
    for _ in range(256):
        # xorshift64*
        x ^= (x >> 12) & 0xFFFFFFFFFFFFFFFF
        x ^= (x << 25) & 0xFFFFFFFFFFFFFFFF
        x ^= (x >> 27) & 0xFFFFFFFFFFFFFFFF
        val = (x * 2685821657736338717) & 0xFFFFFFFFFFFFFFFF
        table.append(val)
    return table


# -----------------------------
# Compact Anchor Sketch structures
# -----------------------------
@dataclass
class Anchor:
    offset: int               # boundary position in bytes
    context: List[float]      # compact context vector (normalized)
    confidence: float         # C(p) in [0,1]


@dataclass
class Sketch:
    file_id: str
    params: dict
    anchors: List[Anchor]


# -----------------------------
# Context vector (S_context)
# Prototype: normalized 16-bin byte histogram over window before boundary
# Works with bytes, bytearray, memoryview, mmap
# -----------------------------
def context_vector(data, pos: int, ctx_window: int = 64) -> List[float]:
    start = max(0, pos - ctx_window)
    chunk = data[start:pos]
    if not chunk:
        return [0.0] * 16

    bins = [0] * 16
    for bb in chunk:
        # mmap/bytes iteration yields int already, but keep safe
        if isinstance(bb, (bytes, bytearray)):
            bb = bb[0]
        bins[bb // 16] += 1

    norm = math.sqrt(sum(v * v for v in bins))
    if norm == 0:
        return [0.0] * 16
    return [v / norm for v in bins]


def cosine_sim(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


# -----------------------------
# Signals
# -----------------------------
def s_hash(h: int, mask_primary: int, mask_secondary: int, target: int = 0) -> float:
    # Strong match / weak match / no match
    if (h & mask_primary) == target:
        return 1.0
    if (h & mask_secondary) == target:
        return 0.5
    return 0.0


def s_extrema(data, pos: int, w: int = 8) -> float:
    # compare average absolute gradient left vs right near pos
    # returns [0,1]
    if pos <= w or pos + w >= len(data):
        return 0.0

    left = data[pos - w:pos]
    right = data[pos:pos + w]

    def avg_abs_grad(seg) -> float:
        if len(seg) < 2:
            return 0.0
        # seg[i] may be int already; if bytes, convert
        total = 0
        for i in range(1, len(seg)):
            a = seg[i - 1]
            b = seg[i]
            if isinstance(a, (bytes, bytearray)):
                a = a[0]
            if isinstance(b, (bytes, bytearray)):
                b = b[0]
            total += abs(b - a)
        return total / (len(seg) - 1)

    gl = avg_abs_grad(left)
    gr = avg_abs_grad(right)

    raw = abs(gr - gl) + 0.5 * (gr + gl)
    return max(0.0, min(1.0, raw / 255.0))


def s_size(dist: int, target: int, lmin: int, lmax: int, lam: float = 0.00025) -> float:
    if dist < lmin or dist > lmax:
        return 0.0
    return math.exp(-lam * abs(dist - target))


def s_context(current_ctx: List[float], anchor_ctx: Optional[List[float]]) -> float:
    if anchor_ctx is None:
        return 0.5
    return max(0.0, min(1.0, cosine_sim(current_ctx, anchor_ctx)))


# -----------------------------
# Confidence calibration
# -----------------------------
def confidence_score(sh: float, se: float, ss: float, sc: float,
                     w1: float, w2: float, w3: float, w4: float) -> float:
    c = (w1 * sh) + (w2 * se) + (w3 * ss) + (w4 * sc)
    return max(0.0, min(1.0, c))


# -----------------------------
# Chunking core
# -----------------------------
@dataclass
class ChunkingResult:
    boundaries: List[int]
    anchors: List[Anchor]
    sketch_path: Optional[str]
    bytes_processed: int
    seconds: float
    anchor_hits: int
    anchors_total: int


def chunk_v0(
    data,
    file_id: str,
    out_sketch_path: str,
    avg_size: int = 8192,
    min_size: int = 2048,
    max_size: int = 65536,
    # Linux-friendly: stricter masks -> fewer boundaries/anchors on huge files
    mask_bits_primary: int = 15,
    mask_bits_secondary: int = 14,
    theta: float = 0.60,
    drift: int = 512,
    ctx_window: int = 64,
    weights: Tuple[float, float, float, float] = (0.30, 0.25, 0.25, 0.20),
) -> ChunkingResult:
    w1, w2, w3, w4 = weights
    gear = make_gear_table()

    mask_primary = (1 << mask_bits_primary) - 1
    mask_secondary = (1 << mask_bits_secondary) - 1

    boundaries: List[int] = []
    anchors: List[Anchor] = []

    h = 0
    last_cut = 0

    t0 = time.perf_counter()

    for i, bb in enumerate(data):
        h = rolling_hash_update(h, bb, gear)
        dist = (i + 1) - last_cut

        if dist < min_size:
            continue

        # force cut at max size
        if dist >= max_size:
            pos = i + 1
            boundaries.append(pos)

            ctx = context_vector(data, pos, ctx_window)
            sh = s_hash(h, mask_primary, mask_secondary)
            se = s_extrema(data, pos)
            ss = s_size(dist, avg_size, min_size, max_size)
            sc = 0.5
            c = confidence_score(sh, se, ss, sc, w1, w2, w3, w4)

            if c >= theta:
                anchors.append(Anchor(offset=pos, context=ctx, confidence=c))

            last_cut = pos
            continue

        sh = s_hash(h, mask_primary, mask_secondary)
        if sh == 0.0:
            continue

        pos = i + 1
        ctx = context_vector(data, pos, ctx_window)
        se = s_extrema(data, pos)
        ss = s_size(dist, avg_size, min_size, max_size)
        sc = 0.5
        c = confidence_score(sh, se, ss, sc, w1, w2, w3, w4)

        # boundary accept rule
        if c >= 0.50:
            boundaries.append(pos)
            if c >= theta:
                anchors.append(Anchor(offset=pos, context=ctx, confidence=c))
            last_cut = pos

    if not boundaries or boundaries[-1] != len(data):
        boundaries.append(len(data))

    t1 = time.perf_counter()

    sketch = Sketch(
        file_id=file_id,
        params={
            "avg_size": avg_size,
            "min_size": min_size,
            "max_size": max_size,
            "mask_bits_primary": mask_bits_primary,
            "mask_bits_secondary": mask_bits_secondary,
            "theta": theta,
            "drift": drift,
            "ctx_window": ctx_window,
            "weights": {"w1": w1, "w2": w2, "w3": w3, "w4": w4},
        },
        anchors=anchors,
    )

    os.makedirs(os.path.dirname(out_sketch_path), exist_ok=True)
    with open(out_sketch_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "file_id": sketch.file_id,
                "params": sketch.params,
                "anchors": [asdict(a) for a in sketch.anchors],
            },
            f,
        )

    return ChunkingResult(
        boundaries=boundaries,
        anchors=anchors,
        sketch_path=out_sketch_path,
        bytes_processed=len(data),
        seconds=(t1 - t0),
        anchor_hits=0,
        anchors_total=0,
    )


def load_sketch(path: str) -> Sketch:
    with open(path, "r", encoding="utf-8") as f:
        obj = json.load(f)
    anchors = [Anchor(**a) for a in obj["anchors"]]
    return Sketch(file_id=obj["file_id"], params=obj["params"], anchors=anchors)


def chunk_v1plus(
    data,
    sketch_path: str,
    avg_size: int = 8192,
    min_size: int = 2048,
    max_size: int = 65536,
    mask_bits_primary: int = 15,
    mask_bits_secondary: int = 14,
    theta: float = 0.60,
    drift: int = 2048,
    ctx_window: int = 64,
    scontext_threshold: float = 0.70,
    weights: Tuple[float, float, float, float] = (0.30, 0.25, 0.25, 0.20),
) -> ChunkingResult:
    w1, w2, w3, w4 = weights
    gear = make_gear_table()
    mask_primary = (1 << mask_bits_primary) - 1
    mask_secondary = (1 << mask_bits_secondary) - 1

    sketch = load_sketch(sketch_path)
    anchors0 = sketch.anchors

    # ---- Anchor replay ----
    realigned: List[int] = []
    hits = 0

    t0 = time.perf_counter()

    for a in anchors0:
        start = max(0, a.offset - drift)
        end = min(len(data), a.offset + drift)

        best_pos = None
        best_score = -1.0

        # step scan to keep Linux tractable
        step = 16
        for pos in range(start, end + 1, step):
            if pos < min_size:
                continue

            current_ctx = context_vector(data, pos, ctx_window)
            sc = s_context(current_ctx, a.context)
            if sc < scontext_threshold:
                continue

            # local rolling hash estimate near pos (256B window)
            h = 0
            local_start = max(0, pos - 256)
            for bb in data[local_start:pos]:
                h = rolling_hash_update(h, bb, gear)

            sh = s_hash(h, mask_primary, mask_secondary)
            se = s_extrema(data, pos)
            ss = 1.0  # neutral during replay scoring
            c = confidence_score(sh, se, ss, sc, w1, w2, w3, w4)

            if c > best_score:
                best_score = c
                best_pos = pos

        if best_pos is not None:
            realigned.append(best_pos)
            hits += 1

    realigned = sorted(set(realigned))

    # ---- Final chunking pass ----
    boundaries: List[int] = []
    last_cut = 0
    h = 0
    replay_idx = 0

    for i, bb in enumerate(data):
        h = rolling_hash_update(h, bb, gear)
        pos = i + 1
        dist = pos - last_cut

        # enforce replay anchor boundary
        if replay_idx < len(realigned) and pos == realigned[replay_idx]:
            boundaries.append(pos)
            last_cut = pos
            replay_idx += 1
            continue

        if dist < min_size:
            continue

        if dist >= max_size:
            boundaries.append(pos)
            last_cut = pos
            continue

        sh = s_hash(h, mask_primary, mask_secondary)
        if sh == 0.0:
            continue

        ctx = context_vector(data, pos, ctx_window)
        se = s_extrema(data, pos)
        ss = s_size(dist, avg_size, min_size, max_size)
        sc = 0.5
        c = confidence_score(sh, se, ss, sc, w1, w2, w3, w4)

        if c >= 0.50:
            boundaries.append(pos)
            last_cut = pos

    if not boundaries or boundaries[-1] != len(data):
        boundaries.append(len(data))

    t1 = time.perf_counter()

    return ChunkingResult(
        boundaries=boundaries,
        anchors=[],
        sketch_path=sketch_path,
        bytes_processed=len(data),
        seconds=(t1 - t0),
        anchor_hits=hits,
        anchors_total=len(anchors0),
    )
