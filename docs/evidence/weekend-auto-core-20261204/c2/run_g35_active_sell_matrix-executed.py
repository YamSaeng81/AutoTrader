"""Run an isolated LIVE sibling-protection matrix for pinned active SELL states.

This creates a disposable scratch tree from the fixed operational source pin,
applies the already-recorded review-only candidate patch, adds one focused H2
probe, and never edits or runs the product checkout.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import pathlib
import re
import subprocess
import tarfile
import tempfile
import xml.etree.ElementTree as ET


OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a6cf79196c5ad65de667baf5ebd27497"
CLASS = "com.cryptoautotrader.api.service.WeekendNewPositionInvalidationProbeTest"
METHOD = "everyPinnedActiveLiveSellStateKeepsDuplicateSiblingOpen"
TEST_REL = pathlib.Path(
    "web-api/src/test/java/com/cryptoautotrader/api/service/"
    "WeekendNewPositionInvalidationProbeTest.java"
)
PATCH = OUT / "new-position-cache-invalidation.patch"
MANIFEST = json.loads(
    (OUT / "C2_NEW_POSITION_INVALIDATION_CANDIDATE.json").read_text(encoding="utf-8")
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


if sha(PATCH.read_bytes()) != MANIFEST["patch_sha256"]:
    raise SystemExit("CANDIDATE_PATCH_HASH_MISMATCH")
if PIN != MANIFEST["source_pin"]:
    raise SystemExit("SOURCE_PIN_MISMATCH")

root = pathlib.Path(tempfile.mkdtemp(prefix="catwk-core-c2-g35-matrix-"))
paths = [
    "build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle",
    "core-engine", "exchange-adapter", "strategy-lib", "web-api",
]
archive = subprocess.check_output(["git", "archive", PIN, *paths])
with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
    for member in tar.getmembers():
        if not (root / member.name).resolve().is_relative_to(root.resolve()):
            raise SystemExit("ARCHIVE_PATH_ESCAPE")
    tar.extractall(root, filter="data")

subprocess.run(["git", "apply", "--unidiff-zero", "--check", str(PATCH)], cwd=root, check=True)
subprocess.run(["git", "apply", "--unidiff-zero", str(PATCH)], cwd=root, check=True)
for rel, expected in MANIFEST["changed_file_sha256"].items():
    actual = sha((root / rel).read_bytes().replace(b"\r\n", b"\n"))
    if actual != expected:
        raise SystemExit(f"PATCH_REPRODUCTION_MISMATCH:{rel}:{actual}:{expected}")

engine_path = root / "web-api/src/main/java/com/cryptoautotrader/api/service/OrderExecutionEngine.java"
engine_source = engine_path.read_text(encoding="utf-8")
match = re.search(r"ACTIVE_STATES\s*=\s*List\.of\((.*?)\);", engine_source, re.S)
if match is None:
    raise SystemExit("PINNED_ACTIVE_STATES_NOT_FOUND")
active_states = re.findall(r'"([A-Z_]+)"', match.group(1))
if not active_states or len(active_states) != len(set(active_states)):
    raise SystemExit("PINNED_ACTIVE_STATES_INVALID")

test_path = root / TEST_REL
test_source = test_path.read_text(encoding="utf-8")
if METHOD in test_source:
    raise SystemExit("PROBE_ALREADY_PRESENT")
probe = r'''
    @Test
    void everyPinnedActiveLiveSellStateKeepsDuplicateSiblingOpen() {
        for (String activeState : OrderExecutionEngine.ACTIVE_STATES) {
            String coin = newCoin();
            Fx first = holding("LIVE", null, new BigDecimal("299.5"), coin);
            PositionEntity closing = positionRepository.findById(first.positionId()).orElseThrow();
            closing.setStatus("CLOSING");
            positionRepository.saveAndFlush(closing);
            PositionEntity sibling = positionRepository.saveAndFlush(PositionEntity.builder()
                    .coinPair(coin).side("BUY").entryPrice(new BigDecimal("300"))
                    .avgPrice(new BigDecimal("300")).size(BigDecimal.ONE)
                    .investedKrw(new BigDecimal("300")).entryAllocationKrw(new BigDecimal("300"))
                    .stopLossPrice(new BigDecimal("299.5")).status("OPEN")
                    .sessionKind("LIVE").sessionId(first.sessionId()).openedAt(Instant.now()).build());
            orderRepository.saveAndFlush(OrderEntity.builder().coinPair(coin).side("SELL")
                    .orderType("MARKET").quantity(BigDecimal.ONE).state(activeState)
                    .sessionKind("LIVE").sessionId(first.sessionId()).positionId(first.positionId())
                    .clientOrderId("offline-g35-" + activeState + "-" + sibling.getId())
                    .createdAt(Instant.now()).build());

            eventPublisher.publishEvent(new PositionExposureChangedEvent("LIVE", coin));
            int sellsBefore = sells(first);
            assertThat(tick(first, "299.4"))
                    .as("sibling stop predicate is observed for active SELL state " + activeState).isTrue();
            assertThat(sells(first)).as("no duplicate SELL for " + activeState).isEqualTo(sellsBefore);
            assertThat(positionRepository.findById(sibling.getId()).orElseThrow().getStatus())
                    .as("sibling remains OPEN for " + activeState).isEqualTo("OPEN");

            RealtimeProtectLines protections = (RealtimeProtectLines)
                    ReflectionTestUtils.getField(target(first), "rtProtect");
            @SuppressWarnings("unchecked")
            java.util.Map<String, java.util.List<?>> lines = (java.util.Map<String, java.util.List<?>>)
                    ReflectionTestUtils.getField(protections, "lines");
            assertThat(lines.get(coin)).as("sibling protection line retained for " + activeState)
                    .hasSize(1);
        }
    }
'''
test_source = test_source[:test_source.rfind("}")] + probe + test_source[test_source.rfind("}"):]
test_path.write_text(test_source, encoding="utf-8", newline="\n")

command = [
    str(root / "gradlew.bat"), "--offline", ":web-api:test", "--tests",
    f"{CLASS}.{METHOD}", "--no-daemon", "--rerun-tasks",
]
log_path = OUT / "h2-g35-active-sell-matrix-build.txt"
env = dict(os.environ, TEST_NET_GUARD="on")
with log_path.open("wb") as log:
    result = subprocess.run(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)

xml_path = root / "web-api/build/test-results/test" / f"TEST-{CLASS}.xml"
guard_path = root / "web-api/build/test-results/test/NET-GUARD-summary.txt"
if not xml_path.is_file() or not guard_path.is_file():
    raise SystemExit(f"MISSING_TEST_EVIDENCE:exit={result.returncode}")
xml_bytes = xml_path.read_bytes()
guard_bytes = guard_path.read_bytes()
suite = ET.fromstring(xml_bytes)
guard_text = guard_bytes.decode("utf-8")
xml_out = OUT / "h2-g35-active-sell-matrix.xml"
guard_out = OUT / "h2-g35-active-sell-matrix-net-guard.txt"
xml_out.write_bytes(xml_bytes)
guard_out.write_bytes(guard_bytes)

summary = {
    "review_only": True,
    "finding_scope": "isolated candidate behavior across the exact pinned ACTIVE_STATES list",
    "source_pin": PIN,
    "candidate_patch_sha256": sha(PATCH.read_bytes()),
    "candidate_probe_generator_sha256": sha(pathlib.Path(__file__).read_bytes()),
    "candidate_test_source_sha256": sha(test_path.read_bytes()),
    "active_states_from_pinned_engine": active_states,
    "scratch": str(root),
    "command": ["gradlew.bat", "--offline", ":web-api:test", "--tests", f"{CLASS}.{METHOD}", "--no-daemon", "--rerun-tasks"],
    "result": {
        "exit_code": result.returncode,
        "tests": int(suite.get("tests", 0)),
        "failures": int(suite.get("failures", 0)),
        "errors": int(suite.get("errors", 0)),
        "skipped": int(suite.get("skipped", 0)),
        "status": "passed" if result.returncode == 0 and suite.get("failures") == "0"
                  and suite.get("errors") == "0" and suite.get("skipped") == "0" else "failed",
    },
    "network_guard": {
        "installed_during_run": "installed_during_run=true" in guard_text,
        "blocked_external_attempts": 0 if "blocked_external_attempts=0" in guard_text else None,
        "allowed_local_nameserver_probes": 3 if "allowed_local_nameserver_probes=3" in guard_text else None,
        "summary_sha256": sha(guard_bytes),
    },
    "xml": {"path": xml_out.name, "sha256": sha(xml_bytes)},
    "build_log": {"path": log_path.name, "sha256": sha(log_path.read_bytes())},
    "scope_limits": [
        "Scratch source is extracted from a fixed historical source pin; product checkout was not edited.",
        "This tests fail-closed sibling protection only; it does not define UNKNOWN-order resolution, TTL, cancellation, retry, or production reachability.",
        "No full build, image, deployment, or operational call was performed.",
    ],
    "operational_calls": 0,
}
result_path = OUT / "C2_G35_ACTIVE_SELL_MATRIX_RESULT.json"
result_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(summary, indent=2))
raise SystemExit(result.returncode)
