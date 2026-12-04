"""Record the pinned H2 before/candidate results without rerunning tests."""
import hashlib
import gzip
import json
import pathlib
import sys
import subprocess
import xml.etree.ElementTree as ET

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a"
HISTORICAL_PATCH_COMMIT = "332408be"

historical_live_patch = subprocess.check_output([
    "git", "show", f"{HISTORICAL_PATCH_COMMIT}:docs/evidence/weekend-auto-core-20261204/c2/rollback-protection-live.patch"
])
(OUT / "rollback-protection-live-failed-only.patch").write_bytes(historical_live_patch)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def result(path, compressed=False):
    raw = gzip.open(path, "rb").read() if compressed else path.read_bytes()
    root = ET.fromstring(raw)
    failures = []
    for case in root.findall("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            failures.append(case.get("name"))
    tests = int(root.get("tests", 0))
    skipped = int(root.get("skipped", 0))
    failed = int(root.get("failures", 0))
    errors = int(root.get("errors", 0))
    return dict(tests=tests, failures=failed, errors=errors, skipped=skipped,
                successes=tests-failed-errors-skipped, failed_cases=failures,
                xml_sha256=sha(raw))


service_paths = {
    "dynamic": "web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java",
    "live": "web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java",
}
source_hashes = {
    name: sha(subprocess.check_output(["git", "show", f"{PIN}:{path}"]))
    for name, path in service_paths.items()
}
guard = (OUT / "h2-candidate-net-guard.txt").read_text(encoding="utf-8")
assert "installed_during_run=true" in guard
assert "blocked_external_attempts=0" in guard
assert "disabled_reason=null" in guard

before = result(OUT / "h2-before.xml.gz", compressed=True)
candidate = result(OUT / "h2-candidate.xml")
assert before["tests"] == candidate["tests"] == 7
assert before["failures"] == 3 and before["skipped"] == 0
assert candidate["successes"] == 7 and candidate["skipped"] == 0

report = {
    "source_pin": PIN,
    "source_commit": subprocess.check_output(["git", "rev-parse", PIN]).decode().strip(),
    "pinned_source_sha256": source_hashes,
    "candidate_source_sha256": {
        name: sha((pathlib.Path(json.loads((OUT / "H2_SCRATCH.json").read_text(encoding="utf-8"))["root"])
                   / path).read_bytes())
        for name, path in service_paths.items()
    },
    "patches": {
        "dynamic_bounded": {"path": "rollback-protection-dynamic-bounded.patch",
                             "sha256": sha((OUT / "rollback-protection-dynamic-bounded.patch").read_bytes())},
        "live_failed_rollback": {"path": "rollback-protection-live-failed-only.patch",
                                 "sha256": sha(historical_live_patch)},
    },
    "test_source_sha256": sha((OUT / "WeekendProtectionRecoveryProbeTest.java").read_bytes()),
    "baseline": before,
    "candidate": candidate,
    "network_guard": {
        "installed": True,
        "blocked_external_attempts": 0,
        "allowed_jndi_nameserver_probes": 3,
        "raw_path": "h2-candidate-net-guard.txt",
    },
    "scope": "local H2 and mocks in a self-extracted pinned-source temp tree; no exchange, server, other DB/container, or deployment calls",
    "full_build": "previous 27m54s full command remains exit 1; do not treat targeted H2 tests as full validation",
    "accepted_or_deployed": False,
}
(OUT / "C2_REVIEW_RESULT.json").write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
subprocess.run([sys.executable, str(OUT / "correct_c2_g18_binding.py")], check=True)
report = json.loads((OUT / "C2_REVIEW_RESULT.json").read_text(encoding="utf-8"))
print(json.dumps({"baseline": before, "candidate": candidate,
                  "candidate_source_sha256": report["candidate_source_sha256"],
                  "network_guard": report["network_guard"]}, indent=2, ensure_ascii=False))
