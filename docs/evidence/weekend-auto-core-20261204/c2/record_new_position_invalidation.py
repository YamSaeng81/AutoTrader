"""Verify the review patch reproduces the isolated candidate and collect H2 evidence."""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import shutil
import subprocess
import tarfile
import tempfile
import xml.etree.ElementTree as ET

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a6cf79196c5ad65de667baf5ebd27497"
MANIFEST = json.loads((OUT / "C2_NEW_POSITION_INVALIDATION_CANDIDATE.json").read_text(encoding="utf-8"))
PATCH = OUT / "new-position-cache-invalidation.patch"
PATCH_BYTES = PATCH.read_bytes()
ROOT = pathlib.Path(tempfile.mkdtemp(prefix="catwk-core-c2-patch-check-"))
PATHS = ["build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle",
         "core-engine", "exchange-adapter", "strategy-lib", "web-api"]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


archive = subprocess.check_output(["git", "archive", PIN, *PATHS])
with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
    for member in tar.getmembers():
        if not (ROOT / member.name).resolve().is_relative_to(ROOT.resolve()):
            raise RuntimeError("ARCHIVE_PATH_ESCAPE")
    tar.extractall(ROOT, filter="data")
subprocess.run(["git", "apply", "--unidiff-zero", "--check", str(PATCH)], cwd=ROOT, check=True)
subprocess.run(["git", "apply", "--unidiff-zero", str(PATCH)], cwd=ROOT, check=True)
reproduced = {}
for rel, expected in MANIFEST["changed_file_sha256"].items():
    actual = sha((ROOT / rel).read_bytes().replace(b"\r\n", b"\n"))
    if actual != expected:
        raise RuntimeError(f"PATCH_REPRODUCTION_MISMATCH:{rel}:{actual}:{expected}")
    reproduced[rel] = actual

success_runs = [
    # Earlier probe revision: product candidate hashes were identical; the
    # probe source was later extended with the real settlement integration case.
    ("direct event: committed exposure invalidates LIVE and DYNAMIC cache",
     "catwk-core-c2-invalidate-8pad1elh",
     "committedExposureChangeInvalidatesSameCoinThrottleForLiveAndDynamic",
     "5f55adc39c85b4788c6ca49dccf6014996abe25b593c6f5918fbc8e97a022eba",
     "bc222576460628f47e69997fc3cc68753caa3d358c082f5768a91a9e8339e7af"),
    ("direct event: stale in-flight scan cannot overwrite invalidation",
     "catwk-core-c2-invalidate-giv6mho9",
     "staleScanCannotOverwriteCommittedExposureInvalidation",
     "5f55adc39c85b4788c6ca49dccf6014996abe25b593c6f5918fbc8e97a022eba",
     "bc222576460628f47e69997fc3cc68753caa3d358c082f5768a91a9e8339e7af"),
    ("settlement service: positive committed fill invalidates new position cache",
     "catwk-core-c2-invalidate-x2sid7_1",
     "committedSettlementFillInvalidatesNewPositionProtectionCache",
     MANIFEST["patch_sha256"],
     MANIFEST["changed_file_sha256"]["web-api/src/test/java/com/cryptoautotrader/api/service/WeekendNewPositionInvalidationProbeTest.java"]),
]
tests = []
for label, temp_name, method, tested_patch_sha, tested_probe_sha in success_runs:
    temp = pathlib.Path(tempfile.gettempdir()) / temp_name
    results = temp / "web-api/build/test-results/test"
    xml_path = results / "TEST-com.cryptoautotrader.api.service.WeekendNewPositionInvalidationProbeTest.xml"
    guard_path = results / "NET-GUARD-summary.txt"
    xml_raw = xml_path.read_bytes()
    suite = ET.fromstring(xml_raw)
    guard = guard_path.read_text(encoding="utf-8")
    if "installed_during_run=true" not in guard or "blocked_external_attempts=0" not in guard:
        raise RuntimeError(f"NETWORK_GUARD_NOT_CONFIRMED:{temp_name}")
    suffix = {
        "committedExposureChangeInvalidatesSameCoinThrottleForLiveAndDynamic": "fill",
        "staleScanCannotOverwriteCommittedExposureInvalidation": "stale-scan",
        "committedSettlementFillInvalidatesNewPositionProtectionCache": "settlement",
    }[method]
    xml_target = OUT / ("h2-new-position-invalidation-" + suffix + ".xml")
    guard_target = OUT / ("h2-new-position-invalidation-" + suffix + "-net-guard.txt")
    shutil.copyfile(xml_path, xml_target)
    shutil.copyfile(guard_path, guard_target)
    tests.append({
        "scenario": label,
        "scratch_root": str(temp.resolve()),
        "method": method,
        "tested_patch_sha256": tested_patch_sha,
        "probe_source_sha256": tested_probe_sha,
        "command": ["gradlew.bat", "--offline", ":web-api:test", "--tests",
                    "com.cryptoautotrader.api.service.WeekendNewPositionInvalidationProbeTest." + method,
                    "--no-daemon", "--rerun-tasks"],
        "tests": int(suite.get("tests", 0)),
        "failures": int(suite.get("failures", 0)),
        "errors": int(suite.get("errors", 0)),
        "skipped": int(suite.get("skipped", 0)),
        "successes": int(suite.get("tests", 0)) - int(suite.get("failures", 0))
                     - int(suite.get("errors", 0)) - int(suite.get("skipped", 0)),
        "xml_sha256": sha(xml_raw),
        "guard_sha256": sha(guard_path.read_bytes()),
        "blocked_external_attempts": 0,
        "allowed_jndi_nameserver_probes": 3,
    })

# Preserve and count the first settlement-path experiment that exposed a test
# fixture flaw (same session instead of another session on the same coin).
failed_root = pathlib.Path(tempfile.gettempdir()) / "catwk-core-c2-invalidate-gqid4fuk"
failed_xml = failed_root / "web-api/build/test-results/test/TEST-com.cryptoautotrader.api.service.WeekendNewPositionInvalidationProbeTest.xml"
failed_guard = failed_root / "web-api/build/test-results/test/NET-GUARD-summary.txt"
failed_suite = ET.fromstring(failed_xml.read_bytes())
shutil.copyfile(failed_xml, OUT / "h2-settlement-invalidation-initial-failure.xml")
shutil.copyfile(failed_guard, OUT / "h2-settlement-invalidation-initial-failure-net-guard.txt")
failed_case = next(case for case in failed_suite.findall("testcase")
                   if case.get("name", "").startswith("committedSettlementFillInvalidatesNewPositionProtectionCache"))
failed_attempt = {
    "scenario": "initial settlement-path probe used two positions in one session",
    "scratch_root": str(failed_root.resolve()),
    "tests": int(failed_suite.get("tests", 0)),
    "failures": int(failed_suite.get("failures", 0)),
    "errors": int(failed_suite.get("errors", 0)),
    "skipped": int(failed_suite.get("skipped", 0)),
    "failure_message": (failed_case.find("failure").get("message")
                        if failed_case.find("failure") is not None else None),
    "xml_sha256": sha(failed_xml.read_bytes()),
    "guard_sha256": sha(failed_guard.read_bytes()),
    "blocked_external_attempts": 0,
    "allowed_jndi_nameserver_probes": 3,
    "fixture_corrected_by_using_distinct_sessions_for_same_coin": True,
}

report = {
    "source_pin": PIN,
    "candidate_status": "offline review candidate only; not accepted/applied/deployed",
    "product_checkout_modified": False,
    "patch_sha256": sha(PATCH_BYTES),
    "patch_application": "git apply --unidiff-zero --check and git apply --unidiff-zero in fresh pinned scratch; all changed file hashes matched candidate manifest",
    "reproduced_file_sha256": reproduced,
    "tests": tests,
    "failed_test_attempts": [failed_attempt],
    "failed_attempts_not_counted_as_tests": [
        {"attempts": 2, "outcome": "No tests found; Gradle wrapper ran with checkout as cwd instead of isolated scratch"},
        {"attempts": 1, "outcome": "candidate compile error: protectGeneration missing from Dynamic helper; no test executed; corrected before successful runs"},
    ],
    "other_validation": "each successful run compiled pinned production sources and the probe; the latest probe additionally exercised OrderSettlementService.observeAndApplyBuyFill and its published Spring event; no full regression or image build",
    "operational_calls": 0,
    "deployment": 0,
}
(OUT / "C2_NEW_POSITION_INVALIDATION_RESULT.json").write_text(
    json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(report, indent=2, ensure_ascii=False))
