"""Verify the supplied per-file SHA-256 inventory."""
import hashlib
from pathlib import Path

root = Path(__file__).resolve().parents[1]
count = 0
for line in (root / 'MANIFEST.sha256').read_text(encoding='utf-8').splitlines():
    digest, name = line.split('  ', 1)
    path = root / name
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise SystemExit(f'Checksum mismatch or missing file: {name}')
    count += 1
print(f'Verified {count} packaged files.')
