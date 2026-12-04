"""Run only the two new LIVE parity cases against pinned source and candidate."""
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
TEST_REL = pathlib.Path("web-api/src/test/java/com/cryptoautotrader/api/service/WeekendProtectionLiveParityProbeTest.java")
SOURCE_REL = pathlib.Path("web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java")
TEST_NAMES = [
    "liveNoOrderRollbackInvalidatesThrottleAndChecksPosition",
    "livePartialFillRetainsAndRechecksResidualPosition",
]

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def extract() -> pathlib.Path:
    root = pathlib.Path(tempfile.mkdtemp(prefix="catwk-core-c2-live-parity-"))
    paths = ["build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle",
             "core-engine", "exchange-adapter", "strategy-lib", "web-api"]
    archive = subprocess.check_output(["git", "archive", PIN, *paths])
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            target = (root / member.name).resolve()
            if not target.is_relative_to(root.resolve()):
                raise RuntimeError("ARCHIVE_PATH_ESCAPE")
        tar.extractall(root, filter="data")
    return root

def prepare_test(root: pathlib.Path) -> None:
    source = (OUT / "WeekendProtectionRecoveryProbeTest.java").read_text(encoding="utf-8")
    source = source.replace("WeekendProtectionRecoveryProbeTest", "WeekendProtectionLiveParityProbeTest")
    tests = r'''
    @Test
    void liveNoOrderRollbackInvalidatesThrottleAndChecksPosition() {
        Fx f=holding("LIVE", null);
        PositionEntity pos=positionRepository.findById(f.positionId()).orElseThrow();
        pos.setStatus("CLOSING");
        pos.setClosingAt(Instant.now());
        positionRepository.saveAndFlush(pos);
        field(f,"rtStopLossLastCheckMs").put(f.coin(),System.currentTimeMillis()-1000);

        liveTradingService.reconcileClosingPositions();

        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("OPEN");
        assertThat(field(f,"rtStopLossLastCheckMs")).doesNotContainKey(f.coin());
        assertThat(tick(f,"300")).as("first fresh price after no-order recovery must run SL check").isTrue();
    }

    @Test
    void livePartialFillRetainsAndRechecksResidualPosition() {
        Fx f=holding("LIVE", null);
        PositionEntity pos=positionRepository.findById(f.positionId()).orElseThrow();
        pos.setRealizedPnl(BigDecimal.ZERO);
        pos.setPositionFee(BigDecimal.ZERO);
        pos.setStatus("CLOSING");
        pos.setClosingAt(Instant.now());
        positionRepository.saveAndFlush(pos);
        OrderEntity partial=OrderEntity.builder()
            .positionId(f.positionId()).coinPair(f.coin()).side("SELL").orderType("MARKET")
            .price(new BigDecimal("280")).quantity(SIZE).filledQuantity(new BigDecimal("4.9"))
            .state("FILLED").exchangeOrderId("offline-live-partial-"+f.positionId())
            .filledAt(Instant.now()).sessionId(f.sessionId()).sessionKind("LIVE")
            .signalPrice(new BigDecimal("280")).build();
        orderRepository.saveAndFlush(partial);
        field(f,"rtStopLossLastCheckMs").put(f.coin(),System.currentTimeMillis()-1000);

        liveTradingService.reconcileClosingPositions();

        PositionEntity residual=positionRepository.findById(f.positionId()).orElseThrow();
        assertThat(residual.getStatus()).isEqualTo("OPEN");
        assertThat(residual.getSize()).isEqualByComparingTo("4.9");
        assertThat(field(f,"rtStopLossLastCheckMs")).doesNotContainKey(f.coin());
        assertThat(tick(f,"300")).as("residual OPEN position gets an immediate SL check").isTrue();
    }
'''
    index = source.rfind("}")
    if index < 0:
        raise RuntimeError("TEST_CLASS_CLOSE_NOT_FOUND")
    source = source[:index] + tests + source[index:]
    (root / TEST_REL).write_text(source, encoding="utf-8")
    (OUT / TEST_REL.name).write_text(source, encoding="utf-8")

def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in {"before", "candidate"}:
        raise SystemExit("usage: python run_live_parity_h2.py before|candidate")
    mode = sys.argv[1]
    root = extract()
    prepare_test(root)
    if mode == "candidate":
        patch = OUT / "rollback-protection-live.patch"
        subprocess.run(["git", "apply", str(patch)], cwd=root, check=True)
    source_bytes = (root / SOURCE_REL).read_bytes()
    class_name = "com.cryptoautotrader.api.service.WeekendProtectionLiveParityProbeTest"
    cmd = [str(root / "gradlew.bat"), "--offline", ":web-api:test"]
    for name in TEST_NAMES:
        cmd.extend(["--tests", f"{class_name}.{name}"])
    cmd.append("--no-daemon")
    env = dict(os.environ, TEST_NET_GUARD="on")
    log_path = OUT / f"h2-live-parity-{mode}-build.txt"
    started = time.time()
    with log_path.open("wb") as log:
        result = subprocess.run(cmd, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
    results = root / "web-api/build/test-results/test"
    xml_source = results / f"TEST-{class_name}.xml"
    guard_source = results / "NET-GUARD-summary.txt"
    if xml_source.exists():
        shutil.copyfile(xml_source, OUT / f"h2-live-parity-{mode}.xml")
    if guard_source.exists():
        shutil.copyfile(guard_source, OUT / f"h2-live-parity-{mode}-net-guard.txt")
    record = {
        "mode": mode,
        "source_pin": PIN,
        "source_sha256": sha(source_bytes),
        "test_source_sha256": sha((root / TEST_REL).read_bytes()),
        "command": ["gradlew.bat", "--offline", ":web-api:test", "--tests", f"{class_name}.*specified-methods", "--no-daemon"],
        "exit_code": result.returncode,
        "started_epoch": started,
        "ended_epoch": time.time(),
        "temporary_root": str(root),
        "test_xml": f"h2-live-parity-{mode}.xml",
        "network_guard": f"h2-live-parity-{mode}-net-guard.txt",
        "operational_calls": 0,
    }
    (OUT / f"h2-live-parity-{mode}-run.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
