import hashlib
from typing import List, Tuple, Set

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def file_id_from_bytes(b, sample_bytes: int = 2_000_000) -> str:
    """
    Fast file id for huge files: hash first + last sample_bytes.
    Good enough for labeling runs.
    """
    n = len(b)
    if n <= sample_bytes * 2:
        return sha256_bytes(bytes(b))
    head = bytes(b[:sample_bytes])
    tail = bytes(b[-sample_bytes:])
    return sha256_bytes(head + tail)


def boundaries_to_chunks(data: bytes, boundaries: List[int]) -> List[bytes]:
    chunks = []
    start = 0
    for end in boundaries:
        end = min(end, len(data))
        if end > start:
            chunks.append(data[start:end])
        start = end
    return chunks

def dedup_ratio(chunks: List[bytes]) -> float:
    # DR = total_input / unique_stored
    total = sum(len(c) for c in chunks)
    if total == 0:
        return 1.0
    unique_hashes: Set[str] = set()
    unique_bytes = 0
    for c in chunks:
        h = sha256_bytes(c)
        if h not in unique_hashes:
            unique_hashes.add(h)
            unique_bytes += len(c)
    if unique_bytes == 0:
        return 1.0
    return total / unique_bytes

def throughput_mbps(bytes_processed: int, seconds: float) -> float:
    if seconds <= 0:
        return 0.0
    return (bytes_processed / (1024 * 1024)) / seconds

def sketch_overhead_percent(sketch_bytes: int, base_bytes: int) -> float:
    if base_bytes == 0:
        return 0.0
    return (sketch_bytes / base_bytes) * 100.0

def bser(v0_boundaries: List[int], v1_boundaries: List[int], tol: int = 0) -> float:
    """
    Prototype BSER: fraction of V0 boundaries that do NOT have a matching boundary in V1 within ±tol bytes.
    tol=0 means exact match, tol=16 allows small drift.
    Lower is better (0 = perfect stability).
    """
    if not v0_boundaries:
        return 0.0
    v1_set = set(v1_boundaries)
    unmatched = 0
    for b in v0_boundaries:
        found = any((b + d) in v1_set for d in range(-tol, tol + 1))
        if not found:
            unmatched += 1
    return unmatched / len(v0_boundaries)

def anchor_hit_rate(hits: int, total: int) -> float:
    if total == 0:
        return 0.0
    return (hits / total) * 100.0
