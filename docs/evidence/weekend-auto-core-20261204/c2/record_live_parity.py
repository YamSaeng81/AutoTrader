"""Bind saved LIVE parity evidence using both raw and LF-normalized bytes.

This follow-up deliberately preserves the original C2_LIVE_PARITY_RESULT.json.
It performs no build or test invocation.
"""
import difflib
import hashlib
import json
import pathlib
import subprocess
import xml.etree.ElementTree as ET

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a"
REL = "web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java"

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def normalized_source(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")

def parse(mode: str) -> dict:
    raw = (OUT / f"h2-live-parity-{mode}.xml").read_bytes()
    suite = ET.fromstring(raw)
    failures = []
    errors = []
    for case in suite.findall("testcase"):
        if case.find("failure") is not None:
            failures.append(case.get("name"))
        if case.find("error") is not None:
            errors.append(case.get("name"))
    tests = int(suite.get("tests", 0))
    skipped = int(suite.get("skipped", 0))
    return {"tests": tests, "failures": int(suite.get("failures", 0)),
            "errors": int(suite.get("errors", 0)), "skipped": skipped,
            "successes": tests-int(suite.get("failures", 0))-int(suite.get("errors", 0))-skipped,
            "failed_cases": failures, "error_cases": errors, "xml_sha256": sha(raw)}

before = parse("before")
candidate = parse("candidate")
pin_bytes = subprocess.check_output(["git", "show", f"{PIN}:{REL}"])
run = json.loads((OUT / "h2-live-parity-candidate-run.json").read_text(encoding="utf-8"))
candidate_bytes = pathlib.Path(run["temporary_root"], REL).read_bytes()
previous = json.loads((OUT / "C2_LIVE_PARITY_RESULT.json").read_text(encoding="utf-8"))
for mode in ("before", "candidate"):
    guard = (OUT / f"h2-live-parity-{mode}-net-guard.txt").read_text(encoding="utf-8")
    assert "installed_during_run=true" in guard
    assert "disabled_reason=null" in guard
    assert "blocked_external_attempts=0" in guard
assert before["tests"] == 2 and before["failures"] == 2 and before["errors"] == 0 and before["skipped"] == 0
assert candidate["tests"] == 2 and candidate["successes"] == 2 and candidate["failures"] == 0
assert candidate["errors"] == 0 and candidate["skipped"] == 0
pin_normalized = normalized_source(pin_bytes)
candidate_normalized = normalized_source(candidate_bytes)
assert sha(pin_bytes) == previous["pinned_source_sha256"]
assert sha(candidate_bytes) == previous["candidate_source_sha256"]
assert sha((OUT / "rollback-protection-live.patch").read_bytes()) == previous["candidate_patch_sha256"]
assert sha((OUT / "WeekendProtectionLiveParityProbeTest.java").read_bytes()) == previous["test_source_sha256"]
# Raw inequality alone is not evidence: CRLF and LF normalize to the same bytes.
# Require a source difference after line-ending normalization as well.
assert pin_normalized != candidate_normalized
diff_lines = list(difflib.unified_diff(
    pin_normalized.decode("utf-8").splitlines(),
    candidate_normalized.decode("utf-8").splitlines(),
    fromfile="pinned-LF-normalized", tofile="candidate-LF-normalized", lineterm=""))

report = {
    "source_pin": PIN,
    "source_commit": subprocess.check_output(["git", "rev-parse", PIN]).decode().strip(),
    "source_path": REL,
    "comparison": "raw hashes retained; equality decision uses LF-normalized source bytes",
    "pinned_source_raw_sha256": sha(pin_bytes),
    "candidate_source_raw_sha256": sha(candidate_bytes),
    "pinned_source_lf_normalized_sha256": sha(pin_normalized),
    "candidate_source_lf_normalized_sha256": sha(candidate_normalized),
    "normalized_sources_differ": True,
    "unified_diff_lines": len(diff_lines),
    "original_report_sha256": sha((OUT / "C2_LIVE_PARITY_RESULT.json").read_bytes()),
    "candidate_patch": "rollback-protection-live.patch",
    "candidate_patch_sha256": previous["candidate_patch_sha256"],
    "test_source_sha256": previous["test_source_sha256"],
    "saved_test_counts": {"baseline": before, "candidate": candidate},
    "saved_network_guard": {"installed": True, "blocked_external_attempts": 0,
                             "live_network_calls": 0},
    "tests_rerun": 0,
    "operational_calls": 0,
    "candidate_status": "review-only; no product acceptance, image, or deployment",
}
target = OUT / "C2_LIVE_PARITY_BINDING_FOLLOWUP.json"
target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(json.dumps(report, indent=2, ensure_ascii=False))
