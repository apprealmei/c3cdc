@"
# C3-CDC Prototype

Confidence-Calibrated Cross-Version Content-Defined Chunking (C3-CDC).

## Quick start

V0 (sketch generation):
python run_c3cdc.py --mode v0 --input <snapshot.bin> --sketch outputs\linux\linux_manifest.c3sk --outdir outputs\linux

V1+ (anchor replay):
python run_c3cdc.py --mode v1 --input <snapshot.bin> --sketch outputs\linux\linux_manifest.c3sk --outdir outputs\linux --tol 32

## Metrics reported
- Deduplication Ratio (DR)
- Boundary Shift Error Rate (BSER)
- Throughput (MB/s)
- Anchor Hit Rate
- Sketch Overhead (%)

## Notes
Datasets and generated outputs are intentionally excluded from the repo.
"@ | Set-Content -Encoding UTF8 README.md