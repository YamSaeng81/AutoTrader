"""Bind the focused LIVE parity results to exact pinned and candidate bytes."""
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
candidate_bytes = pathlib.Path(
    json.loads((OUT / "h2-live-parity-candidate-run.json").read_text(encoding="utf-8"))["temporary_root"]
    , REL).read_bytes()
for mode in ("before", "candidate"):
    guard = (OUT / f"h2-live-parity-{mode}-net-guard.txt").read_text(encoding="utf-8")
    assert "installed_during_run=true" in guard
    assert "disabled_reason=null" in guard
    assert "blocked_external_attempts=0" in guard
assert before["tests"] == 2 and before["failures"] == 2 and before["errors"] == 0 and before["skipped"] == 0
assert candidate["tests"] == 2 and candidate["successes"] == 2 and candidate["failures"] == 0
assert candidate["errors"] == 0 and candidate["skipped"] == 0
assert sha(pin_bytes) != sha(candidate_bytes)

report = {
    "source_pin": PIN,
    "source_commit": subprocess.check_output(["git", "rev-parse", PIN]).decode().strip(),
    "source_path": REL,
    "pinned_source_sha256": sha(pin_bytes),
    "candidate_source_sha256": sha(candidate_bytes),
    "candidate_patch": "rollback-protection-live.patch",
    "candidate_patch_sha256": sha((OUT / "rollback-protection-live.patch").read_bytes()),
    "test_source_sha256": sha((OUT / "WeekendProtectionLiveParityProbeTest.java").read_bytes()),
    "baseline": before,
    "candidate": candidate,
    "network_guard": {
        "installed": True,
        "blocked_external_attempts": 0,
        "allowed_jndi_nameserver_probes_per_run": 3,
        "live_network_calls": 0,
    },
    "scope": "two focused LIVE cases, H2, self-extracted pinned source, exchange/network isolated",
    "candidate_status": "review-only; not accepted, applied to product, imaged, or deployed",
    "limitation": "does not address new-position protection-line cache creation or timeout/UNKNOWN semantics",
}
(OUT / "C2_LIVE_PARITY_RESULT.json").write_text(
    json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(json.dumps(report, indent=2, ensure_ascii=False))
