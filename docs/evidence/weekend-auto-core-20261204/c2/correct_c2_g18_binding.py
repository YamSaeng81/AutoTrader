"""Reconstruct exact historical C2 candidate source bytes to correct G18 metadata."""
import hashlib
import json
import pathlib
import subprocess
import tempfile

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a"
PATCH_COMMIT = "332408be"
PATCH_PATHS = {
    "dynamic_bounded": ("rollback-protection-dynamic-bounded.patch", "rollback-protection-dynamic-bounded.patch"),
    "live_failed_rollback": ("rollback-protection-live.patch", "rollback-protection-live-failed-only.patch"),
}
SOURCE_PATHS = {
    "dynamic": "web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java",
    "live": "web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java",
}

def git_bytes(spec: str) -> bytes:
    return subprocess.check_output(["git", "show", spec])

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

report_path = OUT / "C2_REVIEW_RESULT.json"
report = json.loads(report_path.read_text(encoding="utf-8"))
assert report["source_pin"] == PIN
assert report["baseline"]["tests"] == report["candidate"]["tests"] == 7
assert report["candidate"]["successes"] == 7

root = pathlib.Path(tempfile.mkdtemp(prefix="catwk-c2-g18-source-binding-"))
for rel in SOURCE_PATHS.values():
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(git_bytes(f"{PIN}:{rel}"))

patch_hashes = {}
patch_files = []
for key, (source_name, artifact_name) in PATCH_PATHS.items():
    expected = report["patches"][key]["sha256"]
    patch = git_bytes(f"{PATCH_COMMIT}:docs/evidence/weekend-auto-core-20261204/c2/{source_name}")
    assert sha(patch) == expected, f"HISTORICAL_PATCH_HASH_MISMATCH:{source_name}"
    (OUT / artifact_name).write_bytes(patch)
    report["patches"][key]["path"] = artifact_name
    patch_file = root / artifact_name
    patch_file.write_bytes(patch)
    patch_files.append(str(patch_file))
    patch_hashes[key] = sha(patch)

subprocess.run(["git", "apply", "--check", *patch_files], cwd=root, check=True)
subprocess.run(["git", "apply", *patch_files], cwd=root, check=True)
candidate_hashes = {key: sha((root / rel).read_bytes()) for key, rel in SOURCE_PATHS.items()}
assert candidate_hashes["dynamic"] != report["pinned_source_sha256"]["dynamic"]
assert candidate_hashes["live"] != report["pinned_source_sha256"]["live"]

report["candidate_source_sha256"] = candidate_hashes
report["candidate_source_binding"] = {
    "method": "git archive source bytes at bf2514f5a plus exact review-only patches from commit 332408be",
    "patch_sha256": patch_hashes,
    "test_rerun": False,
    "reason": "corrects the prior report field that accidentally hashed unmodified pinned sources",
}
report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(json.dumps({"candidate_source_sha256": candidate_hashes,
                  "patch_sha256": patch_hashes, "test_rerun": False}, indent=2))
