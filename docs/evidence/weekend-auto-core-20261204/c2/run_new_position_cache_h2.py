"""Reproduce the documented new-position protection-line cache window."""
import hashlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

OUT = pathlib.Path(__file__).resolve().parent
PIN = "bf2514f5a"
REL = "web-api/src/test/java/com/cryptoautotrader/api/service/WeekendNewPositionCacheProbeTest.java"
SERVICE = "web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java"
CLASS = "com.cryptoautotrader.api.service.WeekendNewPositionCacheProbeTest"
METHOD = "newPositionLineAfterRecentPassWaitsForThrottleWindow"

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def extract() -> pathlib.Path:
    root = pathlib.Path(tempfile.mkdtemp(prefix="catwk-core-c2-new-position-"))
    paths = ["build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle",
             "core-engine", "exchange-adapter", "strategy-lib", "web-api"]
    archive = subprocess.check_output(["git", "archive", PIN, *paths])
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            if not (root / member.name).resolve().is_relative_to(root.resolve()):
                raise RuntimeError("ARCHIVE_PATH_ESCAPE")
        tar.extractall(root, filter="data")
    source = (OUT / "WeekendProtectionRecoveryProbeTest.java").read_text(encoding="utf-8")
    source = source.replace("WeekendProtectionRecoveryProbeTest", "WeekendNewPositionCacheProbeTest")
    test = r'''
    @Test
    void newPositionLineAfterRecentPassWaitsForThrottleWindow() {
        String coin="KRW-NEWPOS-"+(System.nanoTime()%100000);
        Fx existing=holding("LIVE", null, new BigDecimal("285"), coin);
        assertThat(tick(existing,"300")).as("existing position establishes cache").isTrue();

        Fx openedAfterPass=holding("LIVE", null, new BigDecimal("299.5"), coin);
        PositionEntity newPosition=positionRepository.findById(openedAfterPass.positionId()).orElseThrow();
        assertThat(RealtimeProtectLines.stopHit(new BigDecimal("299.4"), newPosition.getAvgPrice(),
                newPosition.getStopLossPrice(), null))
            .as("the newly opened position protection line is crossed").isTrue();

        assertThat(tick(existing,"299.4"))
            .as("cached old line and per-coin throttle defer the new line to next full check").isFalse();
        assertThat(field(openedAfterPass,"lastSlCheckAt").get(openedAfterPass.sessionId()))
            .as("new position received no actual SL check in this throttle window").isNull();
    }
'''
    source = source[:source.rfind("}")] + test + source[source.rfind("}"):]
    target = root / REL
    target.write_text(source, encoding="utf-8")
    (OUT / "WeekendNewPositionCacheProbeTest.java").write_text(source, encoding="utf-8")
    return root

def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in {"before", "candidate"}:
        raise SystemExit("usage: python run_new_position_cache_h2.py before|candidate")
    mode = sys.argv[1]
    root = extract()
    if mode == "candidate":
        subprocess.run(["git", "apply", str(OUT / "rollback-protection-live.patch")], cwd=root, check=True)
    service_hash = sha((root / SERVICE).read_bytes())
    command = [str(root / "gradlew.bat"), "--offline", ":web-api:test", "--tests",
               f"{CLASS}.{METHOD}", "--no-daemon"]
    env = dict(os.environ, TEST_NET_GUARD="on")
    output = OUT / f"h2-new-position-{mode}-build.txt"
    started = time.time()
    with output.open("wb") as log:
        result = subprocess.run(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
    results = root / "web-api/build/test-results/test"
    xml = results / f"TEST-{CLASS}.xml"
    guard = results / "NET-GUARD-summary.txt"
    if xml.exists(): shutil.copyfile(xml, OUT / f"h2-new-position-{mode}.xml")
    if guard.exists(): shutil.copyfile(guard, OUT / f"h2-new-position-{mode}-net-guard.txt")
    record = {
        "mode": mode,
        "source_pin": PIN,
        "source_sha256": service_hash,
        "test_source_sha256": sha((root / REL).read_bytes()),
        "command": ["gradlew.bat", "--offline", ":web-api:test", "--tests", f"{CLASS}.{METHOD}", "--no-daemon"],
        "exit_code": result.returncode,
        "started_epoch": started,
        "ended_epoch": time.time(),
        "temporary_root": str(root),
        "test_xml": f"h2-new-position-{mode}.xml",
        "network_guard": f"h2-new-position-{mode}-net-guard.txt",
        "operational_calls": 0,
    }
    (OUT / f"h2-new-position-{mode}-run.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    print(json.dumps(record, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
