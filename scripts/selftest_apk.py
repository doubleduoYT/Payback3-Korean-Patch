"""Build a synthetic APK (no game data), patch it twice and check that the
output is identical. Used by CI; prints the output path for apksig checks."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]

from helpers import make_apk, make_profile  # noqa: E402
from pb3kpatch import cli  # noqa: E402

out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
out_dir.mkdir(parents=True, exist_ok=True)
apk = make_apk()
(out_dir / "in.apk").write_bytes(apk)
(out_dir / "profile.json").write_text(json.dumps(make_profile(apk)))
common = ["--profile", str(out_dir / "profile.json")]
assert cli.main(common + ["extract-text", str(out_dir / "in.apk"), "-o", str(out_dir / "t.json")]) == 0
digests = []
for name in ("a.apk", "b.apk"):
    assert cli.main(common + ["patch", str(out_dir / "in.apk"), "-t", str(out_dir / "t.json"), "--pseudo",
                              "-o", str(out_dir / name), "--key-dir", str(out_dir / "key")]) == 0
    digests.append(hashlib.sha256((out_dir / name).read_bytes()).hexdigest())
if digests[0] != digests[1]:
    sys.exit(f"NOT reproducible: {digests}")
print(f"reproducible build OK: {digests[0]}")
print(out_dir / "a.apk")
