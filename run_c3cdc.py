import argparse
import os
import mmap

from c3cdc.core import chunk_v0, chunk_v1plus
from c3cdc.metrics import (
    file_id_from_bytes, boundaries_to_chunks, dedup_ratio, throughput_mbps,
    sketch_overhead_percent, bser, anchor_hit_rate
)


def read_file_bytes(path: str):
    """
    Returns a memory-mapped bytes-like object.
    Works for very large files without loading into RAM.
    """
    f = open(path, "rb")
    mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    return mm, f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["v0", "v1"], required=True,
                    help="v0 generates sketch; v1 loads sketch and replays anchors")
    ap.add_argument("--input", required=True, help="Path to input file (V0 or V1+)")
    ap.add_argument("--sketch", required=True, help="Path to .c3sk (JSON) file")
    ap.add_argument("--outdir", default="outputs", help="Output directory for logs (optional)")
    ap.add_argument("--tol", type=int, default=0, help="BSER tolerance in bytes (0 = exact)")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)

    data = None
    fh = None

    try:
        data, fh = read_file_bytes(args.input)
        fid = file_id_from_bytes(data)

        if args.mode == "v0":
            res = chunk_v0(
                data=data,
                file_id=fid,
                out_sketch_path=args.sketch
            )
            chunks = boundaries_to_chunks(data, res.boundaries)

            dr = dedup_ratio(chunks)
            tput = throughput_mbps(res.bytes_processed, res.seconds)

            sketch_size = os.path.getsize(args.sketch)
            overhead = sketch_overhead_percent(sketch_size, len(data))

            print("\n=== C³-CDC V0 (Sketch Generation) ===")
            print(f"Input: {args.input}")
            print(f"File ID: {str(fid)[:16]}...")
            print(f"Bytes: {len(data)}")
            print(f"Boundaries: {len(res.boundaries)}")
            print(f"Anchors stored: {len(res.anchors)}")
            print(f"DR: {dr:.4f}")
            print(f"Throughput: {tput:.2f} MB/s")
            print(f"Sketch: {args.sketch} ({sketch_size} bytes)")
            print(f"Sketch Overhead: {overhead:.4f}%")

            b0_path = os.path.join(args.outdir, "v0_boundaries.txt")
            with open(b0_path, "w", encoding="utf-8") as f:
                for b in res.boundaries:
                    f.write(str(b) + "\n")
            print(f"Saved V0 boundaries: {b0_path}")

        else:
            b0_path = os.path.join(args.outdir, "v0_boundaries.txt")
            if not os.path.exists(b0_path):
                raise FileNotFoundError(
                    f"Missing {b0_path}. Run --mode v0 first with the same --outdir."
                )

            with open(b0_path, "r", encoding="utf-8") as f:
                v0_bounds = [int(x.strip()) for x in f if x.strip()]

            res = chunk_v1plus(
                data=data,
                sketch_path=args.sketch
            )
            chunks = boundaries_to_chunks(data, res.boundaries)

            dr = dedup_ratio(chunks)
            tput = throughput_mbps(res.bytes_processed, res.seconds)

            bser_val = bser(v0_bounds, res.boundaries, tol=args.tol)
            ahr = anchor_hit_rate(res.anchor_hits, res.anchors_total)

            print("\n=== C³-CDC V1+ (Anchor Replay) ===")
            print(f"Input: {args.input}")
            print(f"Bytes: {len(data)}")
            print(f"Boundaries: {len(res.boundaries)}")
            print(f"Anchor Hit Rate: {ahr:.2f}% ({res.anchor_hits}/{res.anchors_total})")
            print(f"BSER (tol={args.tol}): {bser_val:.4f} (lower is better)")
            print(f"DR: {dr:.4f}")
            print(f"Throughput: {tput:.2f} MB/s")
            print(f"Sketch used: {args.sketch}")

    finally:
        # Always close mmap + file handle
        try:
            if data is not None:
                data.close()
        except Exception:
            pass
        try:
            if fh is not None:
                fh.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
