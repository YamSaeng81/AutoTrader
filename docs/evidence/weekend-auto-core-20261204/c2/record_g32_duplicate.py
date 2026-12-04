"""Verify the isolated G32 candidate patch and retain its focused H2 evidence."""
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
PATCH = OUT / "new-position-cache-invalidation.patch"
MANIFEST = json.loads((OUT / "C2_NEW_POSITION_INVALIDATION_CANDIDATE.json").read_text(encoding="utf-8"))
SCRATCH_META = json.loads((OUT / "H2_INVALIDATION_SCRATCH.json").read_text(encoding="utf-8"))
SCRATCH = pathlib.Path(SCRATCH_META["root"])
RESULTS = SCRATCH / "web-api/build/test-results/test"
TEST_NAME = "com.cryptoautotrader.api.service.WeekendNewPositionInvalidationProbeTest"
XML = RESULTS / f"TEST-{TEST_NAME}.xml"
GUARD = RESULTS / "NET-GUARD-summary.txt"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


patch_bytes = PATCH.read_bytes()
patch_sha = sha(patch_bytes)
if patch_sha != MANIFEST["patch_sha256"]:
    raise RuntimeError("PATCH_HASH_MISMATCH")

root = pathlib.Path(tempfile.mkdtemp(prefix="catwk-core-c2-g32-apply-check-"))
paths = ["build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle",
         "core-engine", "exchange-adapter", "strategy-lib", "web-api"]
archive = subprocess.check_output(["git", "archive", PIN, *paths])
with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
    for member in tar.getmembers():
        if not (root / member.name).resolve().is_relative_to(root.resolve()):
            raise RuntimeError("ARCHIVE_PATH_ESCAPE")
    tar.extractall(root, filter="data")
subprocess.run(["git", "apply", "--unidiff-zero", "--check", str(PATCH)], cwd=root, check=True)
subprocess.run(["git", "apply", "--unidiff-zero", str(PATCH)], cwd=root, check=True)
reproduced = {}
for rel, expected in MANIFEST["changed_file_sha256"].items():
    actual = sha((root / rel).read_bytes().replace(b"\r\n", b"\n"))
    if actual != expected:
        raise RuntimeError(f"PATCH_REPRODUCTION_MISMATCH:{rel}:{actual}:{expected}")
    reproduced[rel] = actual

xml_raw = XML.read_bytes()
suite = ET.fromstring(xml_raw)
case = next(c for c in suite.findall("testcase")
            if c.get("name", "").startswith("committedFillInvalidatesAndChecksNewStopWhenSameLiveSessionHasDuplicateOpenRows"))
guard_raw = GUARD.read_bytes()
guard_text = guard_raw.decode("utf-8")
if (suite.get("tests"), suite.get("failures"), suite.get("errors"), suite.get("skipped")) != ("1", "0", "0", "0"):
    raise RuntimeError("G32_TEST_NOT_CLEAN")
if any(child.tag in {"failure", "error", "skipped"} for child in list(case)):
    raise RuntimeError("G32_TESTCASE_NOT_CLEAN")
if "installed_during_run=true" not in guard_text or "blocked_external_attempts=0" not in guard_text:
    raise RuntimeError("NETWORK_GUARD_NOT_CONFIRMED")

# Retain both the original G32 behavior failure and the later candidate fixture
# setup error; neither is silently folded into a pass count.
initial_root = pathlib.Path(tempfile.gettempdir()) / "catwk-core-c2-invalidate-gqid4fuk"
initial_xml = initial_root / f"web-api/build/test-results/test/TEST-{TEST_NAME}.xml"
initial_guard = initial_root / "web-api/build/test-results/test/NET-GUARD-summary.txt"
setup_failure_root = pathlib.Path(tempfile.gettempdir()) / "catwk-core-c2-invalidate-l63fdeir"
setup_failure_xml = setup_failure_root / f"web-api/build/test-results/test/TEST-{TEST_NAME}.xml"
setup_failure_guard = setup_failure_root / "web-api/build/test-results/test/NET-GUARD-summary.txt"
for source, target in [
    (XML, OUT / "h2-new-position-invalidation-g32.xml"),
    (GUARD, OUT / "h2-new-position-invalidation-g32-net-guard.txt"),
    (initial_xml, OUT / "h2-new-position-invalidation-g32-before-list-fix.xml"),
    (initial_guard, OUT / "h2-new-position-invalidation-g32-before-list-fix-net-guard.txt"),
    (setup_failure_xml, OUT / "h2-new-position-invalidation-g32-fixture-setup-failure.xml"),
    (setup_failure_guard, OUT / "h2-new-position-invalidation-g32-fixture-setup-failure-net-guard.txt"),
]:
    shutil.copyfile(source, target)

initial_suite = ET.fromstring(initial_xml.read_bytes())
setup_suite = ET.fromstring(setup_failure_xml.read_bytes())
test_source = MANIFEST["changed_file_sha256"][
    "web-api/src/test/java/com/cryptoautotrader/api/service/WeekendNewPositionInvalidationProbeTest.java"]
result = {
    "source_pin": PIN,
    "candidate_status": "offline review candidate only; not accepted/applied/deployed",
    "product_checkout_modified": False,
    "candidate_patch_sha256": patch_sha,
    "candidate_changed_file_sha256": reproduced,
    "test_source_sha256": test_source,
    "current_patch_test": {
        "scenario": "same LIVE session and coin with two OPEN rows; positive settlement fill; next valid price checks and closes the new row",
        "method": case.get("name", "").removesuffix("()"),
        "command": ["gradlew.bat", "--offline", ":web-api:test", "--tests",
                    TEST_NAME + ".committedFillInvalidatesAndChecksNewStopWhenSameLiveSessionHasDuplicateOpenRows",
                    "--no-daemon", "--rerun-tasks"],
        "scratch_root": str(SCRATCH.resolve()),
        "tests": int(suite.get("tests", 0)),
        "failures": int(suite.get("failures", 0)),
        "errors": int(suite.get("errors", 0)),
        "skipped": int(suite.get("skipped", 0)),
        "xml_sha256": sha(xml_raw),
        "network_guard_sha256": sha(guard_raw),
        "network_guard_installed": "installed_during_run=true" in guard_text,
        "blocked_external_attempts": 0,
        "allowed_jndi_nameserver_probes": 3,
    },
    "prior_candidate_counterexample": {
        "tests": int(initial_suite.get("tests", 0)),
        "failures": int(initial_suite.get("failures", 0)),
        "errors": int(initial_suite.get("errors", 0)),
        "skipped": int(initial_suite.get("skipped", 0)),
        "xml_sha256": sha(initial_xml.read_bytes()),
        "guard_sha256": sha(initial_guard.read_bytes()),
        "classification": "candidate used a single-result LIVE position query, which threw on duplicate OPEN rows before lastSlCheckAt; corrected candidate iterates the existing list query",
    },
    "fixture_setup_failure_not_counted_as_product_result": {
        "tests": int(setup_suite.get("tests", 0)),
        "failures": int(setup_suite.get("failures", 0)),
        "errors": int(setup_suite.get("errors", 0)),
        "skipped": int(setup_suite.get("skipped", 0)),
        "xml_sha256": sha(setup_failure_xml.read_bytes()),
        "guard_sha256": sha(setup_failure_guard.read_bytes()),
        "cause": "test coin KRW-SAME-SESSION-... exceeded LIVE coin_pair varchar(20); changed to KRW-DUP-... before the passing run",
    },
    "patch_application": "git apply --unidiff-zero --check plus apply on a fresh git archive; all candidate file hashes matched",
    "full_build_or_suite": "not run",
    "operational_calls": 0,
    "deployment": 0,
}
(OUT / "C2_G32_DUPLICATE_RESULT.json").write_text(
    json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(result, indent=2, ensure_ascii=False))
