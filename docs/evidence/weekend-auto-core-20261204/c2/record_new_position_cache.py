"""Summarize the intentionally observed new-position protection-cache boundary."""
import hashlib
import json
import pathlib
import xml.etree.ElementTree as ET

OUT = pathlib.Path(__file__).resolve().parent

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def parse(mode: str) -> dict:
    raw = (OUT / f"h2-new-position-{mode}.xml").read_bytes()
    suite = ET.fromstring(raw)
    return {
        "tests": int(suite.get("tests", 0)),
        "failures": int(suite.get("failures", 0)),
        "errors": int(suite.get("errors", 0)),
        "skipped": int(suite.get("skipped", 0)),
        "successes": int(suite.get("tests", 0))-int(suite.get("failures", 0))
                      -int(suite.get("errors", 0))-int(suite.get("skipped", 0)),
        "xml_sha256": sha(raw),
    }

for mode in ("before", "candidate"):
    guard = (OUT / f"h2-new-position-{mode}-net-guard.txt").read_text(encoding="utf-8")
    assert "installed_during_run=true" in guard
    assert "blocked_external_attempts=0" in guard
    assert "disabled_reason=null" in guard
before = parse("before")
candidate = parse("candidate")
assert before == {**before, "tests": 1, "failures": 0, "errors": 0, "skipped": 0, "successes": 1}
assert candidate == {**candidate, "tests": 1, "failures": 0, "errors": 0, "skipped": 0, "successes": 1}

candidate_run = json.loads((OUT / "h2-new-position-candidate-run.json").read_text(encoding="utf-8"))
report = {
    "source_pin": "bf2514f5a",
    "pinned_source_sha256": "fde0c3e1e617d04b521cdbc42f1caab0a59b8ccec72186f977bc087e61e7b264",
    "candidate_source_sha256": candidate_run["source_sha256"],
    "candidate_patch_sha256": sha((OUT / "rollback-protection-live.patch").read_bytes()),
    "test_source_sha256": sha((OUT / "WeekendNewPositionCacheProbeTest.java").read_bytes()),
    "scenario": {
        "existing_position_last_check": "established at 300, then marker aged by about 1s",
        "new_same_coin_position": "opened after the last full check with absolute stop 299.5",
        "next_valid_price": "299.4; crosses new line without the large-move fast path",
        "observed": "lastSlCheckAt for the new session stays unset until throttle allows a full scan",
    },
    "baseline": before,
    "candidate": candidate,
    "network_guard": {"installed": True, "blocked_external_attempts": 0,
                      "allowed_jndi_nameserver_probes_per_run": 3, "operational_calls": 0},
    "classification": "reproduced bounded cache limitation; the stop-loss predicate is true but no actual check occurs in this throttle window",
    "candidate_scope": "the rollback patch does not address protection-line cache refresh after a new buy/fill",
    "status": "review evidence only; no product source change, image, or deployment",
}
(OUT / "C2_NEW_POSITION_RESULT.json").write_text(
    json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
print(json.dumps(report, indent=2, ensure_ascii=False))
