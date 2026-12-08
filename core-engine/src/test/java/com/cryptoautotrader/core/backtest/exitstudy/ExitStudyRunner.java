package com.cryptoautotrader.core.backtest.exitstudy;

import com.cryptoautotrader.core.backtest.exitstudy.CandleJsonGzLoader.FrozenRoster;
import com.cryptoautotrader.core.backtest.exitstudy.CandleJsonGzLoader.MarketDataset;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.ArmSpec;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.CostAxis;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyEngine.ExitReason;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyEngine.RoundTripRecord;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyEngine.RunResult;
import com.cryptoautotrader.core.selector.CompositePresets;
import com.cryptoautotrader.strategy.Candle;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfSystemProperty;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.zip.GZIPOutputStream;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 청산 구조 비교 오프라인 실험 실행기.
 *
 * <p>{@code -Dexitstudy.cache=... -Dexitstudy.roster=... -Dexitstudy.out=... -Dexitstudy.phase=DEV|HOLDOUT}
 * 시스템 프로퍼티가 지정된 경우에만 실행되며, 일반 {@code :core-engine:test} 회귀에서는 자동 스킵된다.</p>
 *
 * <p>각 {@code (panel × coin × cost × arm)} 작업은 완전히 독립된 전략 인스턴스와 자본으로
 * 병렬 실행되므로 단일 스레드 실행 결과와 비트 단위로 동일하며, 제출 순서대로 결과를 병합한다.</p>
 */
class ExitStudyRunner {

    private static final Instant DEV_START = Instant.parse("2022-01-01T00:00:00Z");
    private static final Instant DEV_END = Instant.parse("2026-01-01T00:00:00Z");
    private static final Instant HOLDOUT_START = Instant.parse("2026-01-01T00:00:00Z");
    private static final Instant HOLDOUT_END = Instant.parse("2026-12-07T00:00:00Z");

    private record TaskSpec(String panel, String coin, CostAxis cost, ArmSpec arm) {}

    private record TaskOutput(String panel, RunResult result) {}

    @Test
    @EnabledIfSystemProperty(named = "exitstudy.cache", matches = ".+")
    void executePhase() throws Exception {
        Path cacheDir = Path.of(System.getProperty("exitstudy.cache"));
        Path rosterPath = Path.of(System.getProperty("exitstudy.roster"));
        Path outBaseDir = Path.of(System.getProperty("exitstudy.out"));
        String phase = System.getProperty("exitstudy.phase", "DEV").toUpperCase();
        String study = System.getProperty("exitstudy.study", "EXIT_STUDY").toUpperCase();
        boolean isDailyExpansion = "DAILY_EXPANSION".equals(study);
        String filePrefix = isDailyExpansion ? "daily_" : "";

        Instant evalStart;
        Instant evalEnd;
        String phaseLower;
        switch (phase) {
            case "DEV" -> {
                evalStart = DEV_START;
                evalEnd = DEV_END;
                phaseLower = "dev";
            }
            case "HOLDOUT" -> {
                evalStart = HOLDOUT_START;
                evalEnd = HOLDOUT_END;
                phaseLower = "holdout";
            }
            default -> throw new IllegalArgumentException("지원하지 않는 phase: " + phase);
        }

        FrozenRoster roster = CandleJsonGzLoader.loadRoster(rosterPath);
        List<String> panelG = "DEV".equals(phase) ? roster.panelGDev() : roster.panelGHoldout();
        List<String> panelM = "DEV".equals(phase) ? roster.panelMDev() : roster.panelMHoldout();

        // 필요 코인 캐시 로딩 (BTC는 BtcMarketGuard 및 Track B를 위해 항상 로드)
        Map<String, List<Candle>> candlesByCoin = new LinkedHashMap<>();
        List<String> allCoins = new ArrayList<>();
        allCoins.addAll(panelG);
        for (String m : panelM) {
            if (!allCoins.contains(m)) {
                allCoins.add(m);
            }
        }
        if (!allCoins.contains("KRW-BTC")) {
            allCoins.add("KRW-BTC");
        }
        for (String coin : allCoins) {
            Path gz = cacheDir.resolve(coin + ".json.gz");
            MarketDataset ds = CandleJsonGzLoader.loadMarketGz(gz);
            assertThat(ds.status()).isEqualTo("OK");
            candlesByCoin.put(coin, ds.candles());
        }
        List<Candle> btcCandles = candlesByCoin.get("KRW-BTC");

        // 복합 전략 프리셋 등록을 메인 스레드에서 1회 보장
        CompositePresets.ensureRegistered();

        List<TaskSpec> tasks = new ArrayList<>();
        if (isDailyExpansion) {
            for (String panelName : List.of("G", "M")) {
                List<String> targets = "G".equals(panelName) ? panelG : panelM;
                for (String coin : targets) {
                    for (CostAxis cost : CostAxis.values()) {
                        for (ArmSpec arm : ExitStudyArm.DAILY_EXPANSION_ARMS) {
                            tasks.add(new TaskSpec(panelName, coin, cost, arm));
                        }
                    }
                }
            }
        } else {
            for (String panelName : List.of("G", "M")) {
                List<String> targets = "G".equals(panelName) ? panelG : panelM;
                for (String coin : targets) {
                    for (CostAxis cost : CostAxis.values()) {
                        for (ArmSpec arm : ExitStudyArm.TRACK_A_ARMS) {
                            tasks.add(new TaskSpec(panelName, coin, cost, arm));
                        }
                    }
                }
            }
            for (CostAxis cost : CostAxis.values()) {
                for (ArmSpec arm : ExitStudyArm.TRACK_B_ARMS) {
                    tasks.add(new TaskSpec("B_BTC", "KRW-BTC", cost, arm));
                }
            }
        }

        int threads = Math.max(1, Math.min(14, Runtime.getRuntime().availableProcessors()));
        int totalTasks = tasks.size();
        long startedNs = System.nanoTime();
        AtomicInteger completedCounter = new AtomicInteger(0);
        System.out.printf("[ExitStudy %s] 병렬 실행 시작: tasks=%d, threads=%d%n", phase, totalTasks, threads);
        System.out.flush();

        List<TaskOutput> orderedOutputs = new ArrayList<>(totalTasks);
        ExecutorService executor = Executors.newFixedThreadPool(threads);
        try {
            List<Future<TaskOutput>> futures = new ArrayList<>(totalTasks);
            for (TaskSpec task : tasks) {
                List<Candle> targetCandles = candlesByCoin.get(task.coin());
                futures.add(executor.submit(() -> {
                    RunResult res = new ExitStudyEngine().run(
                            task.coin(), task.arm(), task.cost(), targetCandles, btcCandles, evalStart, evalEnd);
                    int done = completedCounter.incrementAndGet();
                    double elapsedSec = (System.nanoTime() - startedNs) / 1_000_000_000.0;
                    System.out.printf("[ExitStudy %s %d/%d] %s %s %s %s -> trades=%d, ret=%+.2f%% (%.1fs)%n",
                            phase, done, totalTasks, task.panel(), task.coin(), task.cost().label(),
                            task.arm().armId(), res.roundTrips(), res.totalReturnPct().doubleValue(), elapsedSec);
                    System.out.flush();
                    return new TaskOutput(task.panel(), res);
                }));
            }
            for (Future<TaskOutput> future : futures) {
                orderedOutputs.add(future.get());
            }
        } finally {
            executor.shutdownNow();
        }

        List<String> summaryLines = new ArrayList<>();
        summaryLines.add("phase,panel,coin,track,arm,cost,initialCapital,finalEquity,totalReturnPct,"
                + "evaluatedBars,warmupBars,inPositionBars,entries,roundTrips,ambiguousCount,"
                + "signalExitBlockedCount,signalExitBlockedMinHoldCount,signalExitBlockedBreakevenCount,"
                + "exitSL,exitTP,exitTimeStop,exitTrailing,exitStrategySell,exitPeriodEnd");

        List<String> equityLines = new ArrayList<>();
        equityLines.add("phase,panel,coin,track,arm,cost,date,equity");

        List<String> tradeLines = new ArrayList<>();
        tradeLines.add("phase,panel,coin,track,arm,cost,entryTime,exitTime,entryPrice,exitPrice,"
                + "quantity,entryAmount,entryFee,exitFee,netPnl,returnOnEntryPct,exitReason,ambiguous,holdHours");

        for (TaskOutput out : orderedOutputs) {
            appendResultRows(phase, out.panel(), out.result(), summaryLines, equityLines, tradeLines);
        }

        Path cacheOutDir = outBaseDir.resolve("cache");
        Path resultsOutDir = outBaseDir.resolve("results");
        Files.createDirectories(cacheOutDir);
        Files.createDirectories(resultsOutDir);

        Path summaryPath = resultsOutDir.resolve(filePrefix + phaseLower + "_summary.csv");
        Path equityGzPath = cacheOutDir.resolve(filePrefix + phaseLower + "_equity_daily.csv.gz");
        Path tradesGzPath = cacheOutDir.resolve(filePrefix + phaseLower + "_trades.csv.gz");
        Path metaPath = resultsOutDir.resolve(filePrefix + phaseLower + "_run_meta.json");

        Files.write(summaryPath, summaryLines, StandardCharsets.UTF_8);
        writeGzipLines(equityGzPath, equityLines);
        writeGzipLines(tradesGzPath, tradeLines);

        String gitSha = resolveGitHead();
        String metaJson = buildMetaJson(phase, evalStart, evalEnd, gitSha, roster, panelG, panelM,
                summaryLines.size() - 1, tradeLines.size() - 1, equityLines.size() - 1);
        Files.writeString(metaPath, metaJson, StandardCharsets.UTF_8);

        System.out.printf("[ExitStudyRunner] %s 완료 — summary=%d행, trades=%d건, daily=%d행 (sha=%s)%n",
                phase, summaryLines.size() - 1, tradeLines.size() - 1, equityLines.size() - 1, gitSha);
    }

    private static void appendResultRows(
            String phase,
            String panel,
            RunResult res,
            List<String> summaryLines,
            List<String> equityLines,
            List<String> tradeLines
    ) {
        Map<ExitReason, Integer> ec = res.exitCounts();
        summaryLines.add(String.join(",",
                phase, panel, res.coin(), res.track(), res.arm(), res.cost(),
                res.initialCapital().toPlainString(),
                res.finalEquity().setScale(2, RoundingMode.HALF_UP).toPlainString(),
                res.totalReturnPct().toPlainString(),
                String.valueOf(res.evaluatedBars()),
                String.valueOf(res.warmupBars()),
                String.valueOf(res.inPositionBars()),
                String.valueOf(res.entries()),
                String.valueOf(res.roundTrips()),
                String.valueOf(res.ambiguousCount()),
                String.valueOf(res.signalExitBlockedCount()),
                String.valueOf(res.signalExitBlockedMinHoldCount()),
                String.valueOf(res.signalExitBlockedBreakevenCount()),
                String.valueOf(ec.getOrDefault(ExitReason.SL, 0)),
                String.valueOf(ec.getOrDefault(ExitReason.TP, 0)),
                String.valueOf(ec.getOrDefault(ExitReason.TIME_STOP, 0)),
                String.valueOf(ec.getOrDefault(ExitReason.TRAILING, 0)),
                String.valueOf(ec.getOrDefault(ExitReason.STRATEGY_SELL, 0)),
                String.valueOf(ec.getOrDefault(ExitReason.PERIOD_END, 0))
        ));

        for (Map.Entry<LocalDate, BigDecimal> e : res.dailyEquity().entrySet()) {
            equityLines.add(String.join(",",
                    phase, panel, res.coin(), res.track(), res.arm(), res.cost(),
                    e.getKey().toString(),
                    e.getValue().setScale(4, RoundingMode.HALF_UP).toPlainString()));
        }

        for (RoundTripRecord t : res.trades()) {
            tradeLines.add(String.join(",",
                    phase, panel, res.coin(), res.track(), res.arm(), res.cost(),
                    t.entryTime().toString(),
                    t.exitTime().toString(),
                    t.entryPrice().toPlainString(),
                    t.exitPrice().toPlainString(),
                    t.quantity().toPlainString(),
                    t.entryAmount().toPlainString(),
                    t.entryFee().toPlainString(),
                    t.exitFee().toPlainString(),
                    t.netPnl().toPlainString(),
                    t.returnOnEntryPct().toPlainString(),
                    t.exitReason().name(),
                    Boolean.toString(t.ambiguous()),
                    String.format("%.4f", t.holdHours())));
        }
    }

    private static void writeGzipLines(Path path, List<String> lines) throws IOException {
        try (BufferedWriter bw = new BufferedWriter(
                new OutputStreamWriter(new GZIPOutputStream(Files.newOutputStream(path)), StandardCharsets.UTF_8))) {
            for (String line : lines) {
                bw.write(line);
                bw.newLine();
            }
        }
    }

    private static String resolveGitHead() {
        try {
            Process p = new ProcessBuilder("git", "rev-parse", "HEAD")
                    .redirectErrorStream(true)
                    .start();
            try (BufferedReader br = new BufferedReader(new InputStreamReader(p.getInputStream(), StandardCharsets.UTF_8))) {
                String sha = br.readLine();
                p.waitFor();
                return sha == null ? "UNKNOWN" : sha.trim();
            }
        } catch (Exception e) {
            return "UNKNOWN";
        }
    }

    private static String buildMetaJson(
            String phase,
            Instant evalStart,
            Instant evalEnd,
            String gitSha,
            FrozenRoster roster,
            List<String> panelG,
            List<String> panelM,
            int summaryRows,
            int tradeRows,
            int equityRows
    ) {
        return "{\n"
                + "  \"phase\": \"" + phase + "\",\n"
                + "  \"executed_at_utc\": \"" + Instant.now() + "\",\n"
                + "  \"runner_git_sha\": \"" + gitSha + "\",\n"
                + "  \"eval_start_utc\": \"" + evalStart + "\",\n"
                + "  \"eval_end_utc\": \"" + evalEnd + "\",\n"
                + "  \"black_swan_guard_included\": false,\n"
                + "  \"track_a_params\": {\"weakThreshold\": 0.20, \"strongThreshold\": 0.40, \"emaFilterDampenFactor\": 0.7, \"ema200MarginPct\": 3.0, \"investRatio\": 0.80},\n"
                + "  \"track_b_params\": {\"ema200MarginPct\": 0.0, \"investRatio\": 0.80},\n"
                + "  \"panel_g_count\": " + panelG.size() + ",\n"
                + "  \"panel_m_count\": " + panelM.size() + ",\n"
                + "  \"cache_file_count\": " + roster.cacheSha256().size() + ",\n"
                + "  \"summary_rows\": " + summaryRows + ",\n"
                + "  \"trade_rows\": " + tradeRows + ",\n"
                + "  \"equity_rows\": " + equityRows + "\n"
                + "}\n";
    }
}
