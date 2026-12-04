"""Run one isolated H2 lifecycle probe against the pinned source and review patch."""
from __future__ import annotations

import hashlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import tarfile
import tempfile
import time
import xml.etree.ElementTree as ET

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a6cf79196c5ad65de667baf5ebd27497"
PATCH = OUT / "new-position-cache-invalidation.patch"
EXPECTED_PATCH_SHA = "e23aa6ddd1859a391c5b8e60c91d80d1215440f44988d9f6dfc5bc90ef2ade78"
REL = pathlib.Path("web-api/src/test/java/com/cryptoautotrader/api/service/DynamicPaperTradingTest.java")
METHOD = "paperBuyInvalidatesExistingDynamicProtectionCacheAfterCommit"
TEST_CLASS = "com.cryptoautotrader.api.service.DynamicPaperTradingTest"
PATHS = ["build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle",
         "core-engine", "exchange-adapter", "strategy-lib", "web-api"]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


patch_bytes = PATCH.read_bytes()
patch_sha = sha(patch_bytes)
if patch_sha != EXPECTED_PATCH_SHA:
    raise RuntimeError(f"CANDIDATE_PATCH_HASH_MISMATCH:{patch_sha}")
root = pathlib.Path(tempfile.mkdtemp(prefix="catwk-core-c2-dynamic-paper-life-"))
archive = subprocess.check_output(["git", "archive", PIN, *PATHS])
with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
    for member in tar.getmembers():
        if not (root / member.name).resolve().is_relative_to(root.resolve()):
            raise RuntimeError("ARCHIVE_PATH_ESCAPE")
    tar.extractall(root, filter="data")
subprocess.run(["git", "apply", "--unidiff-zero", "--check", str(PATCH)], cwd=root, check=True)
subprocess.run(["git", "apply", "--unidiff-zero", str(PATCH)], cwd=root, check=True)

test_path = root / REL
source = test_path.read_text(encoding="utf-8")
source = source.replace(
    "import org.springframework.transaction.support.TransactionTemplate;",
    "import org.springframework.transaction.support.TransactionTemplate;\n"
    "import org.springframework.test.util.ReflectionTestUtils;\n"
    "import org.springframework.test.util.AopTestUtils;\n"
    "import java.util.Map;",
)
if "import org.springframework.test.util.ReflectionTestUtils;" not in source:
    raise RuntimeError("IMPORT_INJECTION_MARKER_MISMATCH")
method = r'''
    @Test
    @DisplayName("DYNAMIC PAPER 매수 체결 커밋이 코인 보호선 캐시와 throttle을 무효화한다")
    void paperBuyInvalidatesExistingDynamicProtectionCacheAfterCommit() {
        String coin = "KRW-C2P";
        Object target = AopTestUtils.getTargetObject(dynamicTradingService);
        RealtimeProtectLines protections = (RealtimeProtectLines)
                ReflectionTestUtils.getField(target, "rtProtect");
        @SuppressWarnings("unchecked")
        Map<String, List<RealtimeProtectLines.Line>> cached =
                (Map<String, List<RealtimeProtectLines.Line>>) ReflectionTestUtils.getField(protections, "lines");
        @SuppressWarnings("unchecked")
        Map<String, Long> throttles =
                (Map<String, Long>) ReflectionTestUtils.getField(target, "rtCheckLastMs");
        cached.put(coin, List.of(new RealtimeProtectLines.Line(
                new BigDecimal("300"), new BigDecimal("285"), null, null)));
        throttles.put(coin, System.currentTimeMillis());
        long generationBefore = protections.generation(coin);

        DynamicSessionEntity session = newSession("PAPER");
        BigDecimal signalPrice = new BigDecimal("90000000");
        String blocked = dynamicTradingService.executeBuy(session, coin, candles(signalPrice),
                StrategySignal.buy(BigDecimal.valueOf(70), "isolated cache lifecycle"), BigDecimal.ONE);

        assertThat(blocked).isNull();
        PositionEntity opened = positionRepository.findBySessionKindAndStatus("DYN_PAPER", "OPEN")
                .stream().filter(p -> p.getSessionId().equals(session.getId())).findFirst().orElseThrow();
        assertThat(opened.getSize()).isGreaterThan(BigDecimal.ZERO);
        assertThat(dynamicSessionRepository.findById(session.getId()).orElseThrow().getCurrentPositionId())
                .isEqualTo(opened.getId());
        assertThat(cached).doesNotContainKey(coin);
        assertThat(throttles).doesNotContainKey(coin);
        assertThat(protections.generation(coin)).isGreaterThan(generationBefore);
        verify(orderExecutionEngine, never()).submitOrder(any());
        verify(orderExecutionEngine, never()).submitOrderAfterCommit(any());
    }
'''
if source.count("\n}") < 1:
    raise RuntimeError("TEST_CLASS_CLOSE_NOT_FOUND")
source = source[:source.rfind("\n}")] + method + source[source.rfind("\n}"):]
test_path.write_text(source, encoding="utf-8", newline="\n")
test_sha = sha(test_path.read_bytes())
command = [str(root / "gradlew.bat"), "--offline", ":web-api:test", "--tests",
           f"{TEST_CLASS}.{METHOD}", "--no-daemon", "--rerun-tasks"]
started = time.time()
log_path = OUT / "h2-dynamic-paper-exposure-lifecycle-build.txt"
env = dict(os.environ, TEST_NET_GUARD="on")
with log_path.open("wb") as log:
    result = subprocess.run(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
results = root / "web-api/build/test-results/test"
xml_source = results / f"TEST-{TEST_CLASS}.xml"
guard_source = results / "NET-GUARD-summary.txt"
xml_target = OUT / "h2-dynamic-paper-exposure-lifecycle.xml"
guard_target = OUT / "h2-dynamic-paper-exposure-lifecycle-net-guard.txt"
if xml_source.exists():
    shutil.copyfile(xml_source, xml_target)
if guard_source.exists():
    shutil.copyfile(guard_source, guard_target)
summary = {
    "review_only": True,
    "source_pin": PIN,
    "candidate_patch_sha256": patch_sha,
    "test_source_sha256": test_sha,
    "scratch_root": str(root.resolve()),
    "command": ["gradlew.bat", "--offline", ":web-api:test", "--tests",
                f"{TEST_CLASS}.{METHOD}", "--no-daemon", "--rerun-tasks"],
    "started_epoch": started,
    "ended_epoch": time.time(),
    "exit_code": result.returncode,
    "prior_setup_attempts": [
        "first isolated compile failed before test execution because the import injection marker was absent; product source was untouched",
        "second isolated H2 run reached the test but fixture coin exceeded the pinned 20-character DB limit; no product source was changed",
    ],
    "operational_calls": 0,
    "scope": "actual DYNAMIC PAPER executeBuy fill and AFTER_COMMIT exposure invalidation; no product checkout edits",
}
if xml_target.exists():
    xml_bytes = xml_target.read_bytes()
    suite = ET.fromstring(xml_bytes)
    summary["test_result"] = {
        "tests": int(suite.get("tests", 0)),
        "failures": int(suite.get("failures", 0)),
        "errors": int(suite.get("errors", 0)),
        "skipped": int(suite.get("skipped", 0)),
        "xml_sha256": sha(xml_bytes),
    }
if guard_target.exists():
    guard_bytes = guard_target.read_bytes()
    guard_text = guard_bytes.decode("utf-8", errors="replace")
    summary["network_guard"] = {
        "sha256": sha(guard_bytes),
        "installed_during_run": "installed_during_run=true" in guard_text,
        "blocked_external_attempts": 0 if "blocked_external_attempts=0" in guard_text else None,
        "raw_summary": guard_text,
    }
summary["build_log_sha256"] = sha(log_path.read_bytes())
(OUT / "C2_DYNAMIC_PAPER_EXPOSURE_LIFECYCLE_RESULT.json").write_text(
    json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(summary, indent=2, ensure_ascii=False))
raise SystemExit(result.returncode)
