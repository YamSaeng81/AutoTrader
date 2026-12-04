"""One isolated full web-api test/bootJar run for the pinned review candidate."""
from __future__ import annotations

import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a6cf79196c5ad65de667baf5ebd27497"
PATCH = OUT / "new-position-cache-invalidation.patch"
PATCH_SHA = "e23aa6ddd1859a391c5b8e60c91d80d1215440f44988d9f6dfc5bc90ef2ade78"
PATCH_STACK = [
    (PATCH, PATCH_SHA),
    (OUT / "rollback-protection-live.patch",
     "38e338a77fc961a0d1f855676ce06ad053cd0b814935242ae33b19326df1755b"),
    (OUT / "rollback-protection-dynamic-bounded.patch",
     "08367f33cc1bdb393a9ee672e336a9a50962f02f7648f58de97915b02cb02119"),
]
COMPOSE_SHA = "04a72a3fcd15132e6da4914955c8699a58e78712f39d2889f528af4616d42fa0"
PATHS = ["build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle",
         "core-engine", "exchange-adapter", "strategy-lib", "web-api", "docker-compose.prod.yml"]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


patch_manifest = []
for patch_path, expected_sha in PATCH_STACK:
    patch_bytes = patch_path.read_bytes()
    actual_sha = sha(patch_bytes)
    if actual_sha != expected_sha:
        raise RuntimeError(f"CANDIDATE_PATCH_HASH_MISMATCH:{patch_path.name}")
    patch_manifest.append({"path": patch_path.name, "sha256": actual_sha})
root = pathlib.Path(tempfile.mkdtemp(prefix="catwk-core-c4-candidate-full-"))
archive = subprocess.check_output(["git", "archive", PIN, *PATHS])
with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
    for member in tar.getmembers():
        if not (root / member.name).resolve().is_relative_to(root.resolve()):
            raise RuntimeError("ARCHIVE_PATH_ESCAPE")
    tar.extractall(root, filter="data")
compose = root / "docker-compose.prod.yml"
archive_compose_sha = sha(compose.read_bytes()) if compose.is_file() else None
compose_raw = subprocess.check_output(["git", "show", f"{PIN}:docker-compose.prod.yml"])
if sha(compose_raw) != COMPOSE_SHA:
    raise RuntimeError("PINNED_COMPOSE_HASH_MISMATCH")
# `git archive` applies export EOL conversion to this tracked file. Replace only
# the isolated scratch copy with the exact pinned Git bytes used by the evidence.
compose.write_bytes(compose_raw)
for patch_path, _ in PATCH_STACK:
    subprocess.run(["git", "apply", "--unidiff-zero", "--check", str(patch_path)], cwd=root, check=True)
    subprocess.run(["git", "apply", "--unidiff-zero", str(patch_path)], cwd=root, check=True)

command = [str(root / "gradlew.bat"), "--offline", ":web-api:test", ":web-api:bootJar",
           "--no-daemon", "--rerun-tasks"]
env = dict(os.environ, TEST_NET_GUARD="on")
log_path = OUT / "c4-candidate-full-build.txt"
started = time.time()
with log_path.open("wb") as log:
    run = subprocess.run(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
ended = time.time()

results_root = root / "web-api/build/test-results/test"
xml_files = sorted(results_root.rglob("*.xml")) if results_root.exists() else []
counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "suites": 0}
zip_path = OUT / "c4-candidate-full-test-results.zip"
with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for path in xml_files:
        raw = path.read_bytes()
        suite = ET.fromstring(raw)
        counts["suites"] += 1
        for key in ("tests", "failures", "errors", "skipped"):
            counts[key] += int(suite.get(key, 0))
        zf.writestr(path.relative_to(root).as_posix(), raw)

guard_sources = sorted(results_root.rglob("NET-GUARD-summary.txt")) if results_root.exists() else []
guard_entries = []
for idx, path in enumerate(guard_sources):
    raw = path.read_bytes()
    target = OUT / f"c4-candidate-network-guard-{idx + 1}.txt"
    shutil.copyfile(path, target)
    text = raw.decode("utf-8", errors="replace")
    guard_entries.append({
        "path": target.name,
        "sha256": sha(raw),
        "installed_during_run": "installed_during_run=true" in text,
        "blocked_external_attempts": 0 if "blocked_external_attempts=0" in text else None,
        "allowed_jndi_nameserver_probes": (
            int(m.group(1)) if (m := re.search(r"allowed_jndi_nameserver_probes=(\d+)", text)) else None),
    })

log_text = log_path.read_text(encoding="utf-8", errors="replace")
gradle_summary = re.findall(r"\d+ tests? completed(?:, \d+ failed)?", log_text)
task_lines = [line.strip() for line in log_text.splitlines()
              if line.strip().startswith("> Task :web-api:")]
result = {
    "review_only": True,
    "source_pin": PIN,
    "candidate_patch_stack": patch_manifest,
    "previous_single_patch_sha256": PATCH_SHA,
    "compose_path": "docker-compose.prod.yml",
    "compose_sha256": sha(compose.read_bytes()),
    "archive_compose_sha256_before_exact_byte_restore": archive_compose_sha,
    "scratch_root": str(root.resolve()),
    "command": ["gradlew.bat", "--offline", ":web-api:test", ":web-api:bootJar", "--no-daemon", "--rerun-tasks"],
    "started_epoch": started,
    "ended_epoch": ended,
    "exit_code": run.returncode,
    "prior_setup_attempts": [
        "initial scratch preflight stopped before Gradle because git archive EOL conversion changed compose bytes; exact git-show bytes were verified and restored in the disposable scratch copy",
        "previous full run applied only cache-invalidation patch; the three rollback-probe failures prompted a read-only compatibility check, which confirmed all three retained patches compose on the fixed source pin"
    ],
    "junit_xml_totals": counts,
    "gradle_summary_lines": gradle_summary,
    "web_api_task_lines": task_lines,
    "xml_zip": {"path": zip_path.name, "sha256": sha(zip_path.read_bytes()), "bytes": zip_path.stat().st_size},
    "build_log": {"path": log_path.name, "sha256": sha(log_path.read_bytes()), "bytes": log_path.stat().st_size},
    "network_guards": guard_entries,
    "network_guard_required": True,
    "operational_calls": 0,
    "scope_limit": "isolated historical source pin plus review patch; no product checkout, runtime, image, or deployment",
}
(OUT / "C4_CANDIDATE_FULL_RESULT.json").write_text(
    json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(result, indent=2, ensure_ascii=False))
raise SystemExit(run.returncode)
