"""Check whether the retained rollback and cache candidates compose on the fixed pin."""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import subprocess
import tarfile
import tempfile
import time

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a6cf79196c5ad65de667baf5ebd27497"
PATCHES = [
    OUT / "new-position-cache-invalidation.patch",
    OUT / "rollback-protection-live.patch",
    OUT / "rollback-protection-dynamic-bounded.patch",
]
PATHS = ["build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle",
         "core-engine", "exchange-adapter", "strategy-lib", "web-api"]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


root = pathlib.Path(tempfile.mkdtemp(prefix="catwk-core-c2-patch-stack-"))
archive = subprocess.check_output(["git", "archive", PIN, *PATHS])
with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
    for member in tar.getmembers():
        if not (root / member.name).resolve().is_relative_to(root.resolve()):
            raise RuntimeError("ARCHIVE_PATH_ESCAPE")
    tar.extractall(root, filter="data")

results = []
for patch in PATCHES:
    raw = patch.read_bytes()
    check = subprocess.run(["git", "apply", "--unidiff-zero", "--check", str(patch)],
                           cwd=root, capture_output=True, text=True)
    item = {"path": patch.name, "sha256": sha(raw), "check_exit": check.returncode,
            "check_stderr": check.stderr[-2000:]}
    if check.returncode == 0:
        apply = subprocess.run(["git", "apply", "--unidiff-zero", str(patch)],
                               cwd=root, capture_output=True, text=True)
        item["apply_exit"] = apply.returncode
        item["apply_stderr"] = apply.stderr[-2000:]
        if apply.returncode:
            results.append(item)
            break
    results.append(item)

result = {
    "review_only": True,
    "source_pin": PIN,
    "scratch_root": str(root.resolve()),
    "patches": results,
    "status": "composes" if len(results) == len(PATCHES)
              and all(x.get("check_exit") == 0 and x.get("apply_exit") == 0 for x in results)
              else "conflict",
    "created_epoch": time.time(),
    "operational_calls": 0,
}
(OUT / "C2_CANDIDATE_PATCH_STACK_RESULT.json").write_text(
    json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(result, indent=2, ensure_ascii=False))
if result["status"] != "composes":
    raise SystemExit(1)
