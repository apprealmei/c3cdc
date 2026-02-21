import hashlib
from pathlib import Path

LINUX_DATASET = Path("datasets/linux")

VERSION_MAP = {
    "linux_v0": "linux-6.18.12",
    "linux_v1": "linux-6.19.2",
}

MANIFEST_FILE = LINUX_DATASET / "manifest_v0.txt"

ALLOWED_EXTS = {
    ".c", ".h", ".S", ".s", ".cpp", ".cc", ".hpp",
    ".py", ".pl", ".sh", ".mk", ".txt", ".md", ".rst"
}

EXCLUDE_EXTS = {
    ".o", ".a", ".so", ".ko", ".cmd",
    ".png", ".jpg", ".jpeg", ".pdf",
    ".xz", ".gz", ".bz2"
}

def collect_files(root: Path):
    files = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix in EXCLUDE_EXTS:
            continue
        if p.suffix not in ALLOWED_EXTS and p.name != "Kconfig":
            continue
        rel = p.relative_to(root).as_posix()
        files.append(rel)
    files.sort()
    return files

def write_manifest(file_list):
    MANIFEST_FILE.write_text("\n".join(file_list) + "\n", encoding="utf-8")
    print(f"[OK] Manifest created: {MANIFEST_FILE} ({len(file_list)} files)")

def read_manifest():
    return [x.strip() for x in MANIFEST_FILE.read_text().splitlines() if x.strip()]

def write_snapshot(root: Path, manifest, out_path: Path):
    out_path.parent.mkdir(parents=True, exist_ok=True)

    files_written = 0
    total_bytes = 0

    with out_path.open("wb") as out:
        for rel in manifest:
            fp = root / rel
            if not fp.exists():
                continue

            data = fp.read_bytes()
            digest = hashlib.sha256(data).digest()

            out.write(b"C3SNAP\x00")
            path_bytes = rel.encode("utf-8")
            out.write(len(path_bytes).to_bytes(2, "little"))
            out.write(path_bytes)
            out.write(len(data).to_bytes(8, "little"))
            out.write(digest)

            out.write(data)

            files_written += 1
            total_bytes += len(data)

    print(f"[OK] Snapshot written: {out_path} | Files: {files_written} | Bytes: {total_bytes}")

def main():
    v0_root = LINUX_DATASET / VERSION_MAP["linux_v0"]

    if not MANIFEST_FILE.exists():
        files = collect_files(v0_root)
        write_manifest(files)
    else:
        files = read_manifest()
        print(f"[OK] Using existing manifest ({len(files)} files)")

    for label, folder in VERSION_MAP.items():
        root = LINUX_DATASET / folder
        out_file = LINUX_DATASET / f"{label}_snapshot.bin"
        write_snapshot(root, files, out_file)

if __name__ == "__main__":
    main()
