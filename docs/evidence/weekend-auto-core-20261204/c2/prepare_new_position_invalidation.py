"""Build an isolated candidate against the pinned operational source only.

This script never edits the checkout's product tree. It extracts bf2514f5a to a
fresh temp directory, applies a review-only cache-invalidation candidate, adds
an H2 probe, and records the scratch path for a separately invoked test run.
"""
from __future__ import annotations

import io
import difflib
import hashlib
import json
import pathlib
import subprocess
import tarfile
import tempfile

PIN = "bf2514f5a6cf79196c5ad65de667baf5ebd27497"
OUT = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path(tempfile.mkdtemp(prefix="catwk-core-c2-invalidate-"))
PATHS = ["build.gradle", "settings.gradle", "gradlew", "gradlew.bat", "gradle",
         "core-engine", "exchange-adapter", "strategy-lib", "web-api"]


def edit(rel: str, replacements: list[tuple[str, str]]) -> None:
    path = ROOT / rel
    text = path.read_text(encoding="utf-8")
    for old, new in replacements:
        count = text.count(old)
        if count != 1:
            raise RuntimeError(f"EXPECTED_ONE_MATCH:{rel}:{count}:{old[:80]!r}")
        text = text.replace(old, new, 1)
    path.write_text(text, encoding="utf-8", newline="\n")


def add_before(rel: str, marker: str, content: str) -> None:
    path = ROOT / rel
    text = path.read_text(encoding="utf-8")
    if text.count(marker) != 1:
        raise RuntimeError(f"EXPECTED_ONE_MARKER:{rel}:{text.count(marker)}:{marker[:80]!r}")
    path.write_text(text.replace(marker, content + marker, 1), encoding="utf-8", newline="\n")


archive = subprocess.check_output(["git", "archive", PIN, *PATHS])
with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
    for member in tar.getmembers():
        target = (ROOT / member.name).resolve()
        if not target.is_relative_to(ROOT.resolve()):
            raise RuntimeError("ARCHIVE_PATH_ESCAPE")
    tar.extractall(ROOT, filter="data")

event = ROOT / "web-api/src/main/java/com/cryptoautotrader/api/service/PositionExposureChangedEvent.java"
event.write_text(
    "package com.cryptoautotrader.api.service;\n\n"
    "/** Published only after a positive position-size change is committed. */\n"
    "public record PositionExposureChangedEvent(String sessionKind, String coinPair) {}\n",
    encoding="utf-8", newline="\n")

edit("web-api/src/main/java/com/cryptoautotrader/api/service/RealtimeProtectLines.java", [
    ("    private final Map<String, List<Line>> lines = new ConcurrentHashMap<>();\n"
     "    private final Map<String, BigDecimal> lastValidPrice = new ConcurrentHashMap<>();",
     "    private final Map<String, List<Line>> lines = new ConcurrentHashMap<>();\n"
     "    private final Map<String, BigDecimal> lastValidPrice = new ConcurrentHashMap<>();\n"
     "    private final Map<String, Long> generations = new ConcurrentHashMap<>();\n"
     "    private final Map<String, Object> coinLocks = new ConcurrentHashMap<>();\n\n"
     "    private Object lock(String coinCode) { return coinLocks.computeIfAbsent(coinCode, k -> new Object()); }\n\n"
     "    long generation(String coinCode) {\n"
     "        synchronized (lock(coinCode)) { return generations.getOrDefault(coinCode, 0L); }\n"
     "    }\n\n"
     "    /** Invalidate after a committed exposure change; generation prevents an older scan publishing stale lines. */\n"
     "    void invalidate(String coinCode) {\n"
     "        synchronized (lock(coinCode)) {\n"
     "            generations.put(coinCode, generations.getOrDefault(coinCode, 0L) + 1L);\n"
     "            lines.remove(coinCode);\n"
     "            lastValidPrice.remove(coinCode);\n"
     "        }\n"
     "    }"),
    ("    boolean firstHit(String coinCode, BigDecimal price) {\n"
     "        BigDecimal prev = lastValidPrice.put(coinCode, price);\n"
     "        List<Line> ls = lines.get(coinCode);\n"
     "        if (ls == null) return false;\n"
     "        for (Line l : ls) {\n"
     "            if (l.hit(price) && (prev == null || !l.hit(prev))) return true;\n"
     "        }\n"
     "        return false;\n"
     "    }",
     "    boolean firstHit(String coinCode, BigDecimal price) {\n"
     "        return firstHit(coinCode, price, generation(coinCode));\n"
     "    }\n\n"
     "    boolean firstHit(String coinCode, BigDecimal price, long expectedGeneration) {\n"
     "        synchronized (lock(coinCode)) {\n"
     "            if (generations.getOrDefault(coinCode, 0L) != expectedGeneration) return true;\n"
     "            BigDecimal prev = lastValidPrice.put(coinCode, price);\n"
     "            List<Line> ls = lines.get(coinCode);\n"
     "            if (ls == null) return false;\n"
     "            for (Line l : ls) {\n"
     "                if (l.hit(price) && (prev == null || !l.hit(prev))) return true;\n"
     "            }\n"
     "            return false;\n"
     "        }\n"
     "    }"),
    ("    Collector collector() {\n"
     "        return new Collector();\n"
     "    }\n\n"
     "    final class Collector {\n",
     "    Collector collector() { return new Collector(-1L); }\n\n"
     "    Collector collector(Long expectedGeneration) {\n"
     "        return new Collector(expectedGeneration == null ? -1L : expectedGeneration);\n"
     "    }\n\n"
     "    final class Collector {\n"
     "        private final long expectedGeneration;\n"
     "        private Collector(long expectedGeneration) { this.expectedGeneration = expectedGeneration; }\n"),
    ("        void store(String coinCode) {\n"
     "            if (next.isEmpty()) lines.remove(coinCode);\n"
     "            else lines.put(coinCode, List.copyOf(next));\n"
     "        }",
     "        boolean store(String coinCode) {\n"
     "            synchronized (lock(coinCode)) {\n"
     "                if (expectedGeneration >= 0L && generations.getOrDefault(coinCode, 0L) != expectedGeneration) return false;\n"
     "                if (next.isEmpty()) lines.remove(coinCode);\n"
     "                else lines.put(coinCode, List.copyOf(next));\n"
     "                return true;\n"
     "            }\n"
     "        }"),
])

service = "web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java"
edit(service, [
    ("        String coinCode = event.getCoinCode();\n"
     "        BigDecimal price = event.getPrice();\n"
     "        long now = System.currentTimeMillis();",
     "        String coinCode = event.getCoinCode();\n"
     "        long protectGeneration = rtProtect.generation(coinCode);\n"
     "        BigDecimal price = event.getPrice();\n"
     "        long now = System.currentTimeMillis();"),
    ("        boolean firstCross = rtProtect.firstHit(coinCode, price);",
     "        boolean firstCross = rtProtect.firstHit(coinCode, price, protectGeneration);"),
    ("        RealtimeProtectLines.Collector nextLines = rtProtect.collector();",
     "        RealtimeProtectLines.Collector nextLines = rtProtect.collector(protectGeneration);"),
    ("        nextLines.store(coinCode);",
     "        if (!nextLines.store(coinCode)) {\n"
     "            rtStopLossLastCheckMs.remove(coinCode);\n"
     "            spikeCheckLastMs.remove(coinCode);\n"
     "        }"),
    ("            Optional<PositionEntity> openPos = positionRepository\n"
     "                    .findBySessionKindAndSessionIdAndCoinPairAndStatus(\"LIVE\", session.getId(), coinCode, \"OPEN\");\n"
     "            if (openPos.isEmpty()) continue;\n\n"
     "            PositionEntity pos = openPos.get();\n"
     "            if (pos.getAvgPrice() == null || pos.getAvgPrice().compareTo(BigDecimal.ZERO) <= 0) continue;",
     "            List<PositionEntity> openPositions = positionRepository\n"
     "                    .findBySessionKindAndSessionIdAndCoinPairAndStatusList(\"LIVE\", session.getId(), coinCode, \"OPEN\");\n"
     "            if (openPositions.isEmpty()) continue;\n\n"
     "            // Duplicate OPEN rows are anomalous, but each retained protection line must still be checked.\n"
     "            if (openPositions.size() > 1) {\n"
     "                log.error(\"🔴 LIVE 중복 OPEN 포지션 {}건 — 보호선은 모두 점검하고 수동 확인 필요 (id={}, posIds={})\",\n"
     "                        openPositions.size(), session.getId(),\n"
     "                        openPositions.stream().map(PositionEntity::getId).toList());\n"
     "            }\n"
     "            boolean sellIntentPending = orderRepository\n"
     "                    .findBySessionKindAndSessionIdOrderByCreatedAtDesc(\"LIVE\", session.getId()).stream()\n"
     "                    .anyMatch(order -> \"SELL\".equalsIgnoreCase(order.getSide())\n"
     "                            && coinCode.equals(order.getCoinPair())\n"
     "                            && List.of(\"PENDING\", \"INTENT_READY\", \"SUBMITTING\", \"SUBMITTED\", \"PARTIAL_FILLED\", \"UNKNOWN\")\n"
     "                                    .contains(order.getState()));\n"
     "            for (PositionEntity pos : openPositions) {\n"
     "            if (pos.getAvgPrice() == null || pos.getAvgPrice().compareTo(BigDecimal.ZERO) <= 0) continue;"),
    ("            }\n"
     "        }\n"
     "        if (!nextLines.store(coinCode)) {",
     "            }\n"
     "            }\n"
     "        }\n"
     "        if (!nextLines.store(coinCode)) {"),
])
edit(service, [
    ("            boolean slTriggered = RealtimeProtectLines.stopHit(price, pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct);\n\n"
     "            if (slTriggered) {",
     "            boolean slTriggered = RealtimeProtectLines.stopHit(price, pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct);\n\n"
     "            if (slTriggered) {\n"
     "                if (sellIntentPending) {\n"
     "                    // Keep sibling exposure OPEN and protected while another LIVE SELL intent is unresolved.\n"
     "                    nextLines.add(pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct, null);\n"
     "                    continue;\n"
     "                }\n"
     "                sellIntentPending = true;")
])
add_before(service, "    @Transactional\n    public void onRealtimePriceEvent(RealtimePriceEvent event) {",
    "    @org.springframework.transaction.event.TransactionalEventListener(phase = org.springframework.transaction.event.TransactionPhase.AFTER_COMMIT, fallbackExecution = true)\n"
    "    public void onCommittedPositionExposureChanged(PositionExposureChangedEvent event) {\n"
    "        if (!\"LIVE\".equals(event.sessionKind())) return;\n"
    "        rtProtect.invalidate(event.coinPair());\n"
    "        rtStopLossLastCheckMs.remove(event.coinPair());\n"
    "        spikeCheckLastMs.remove(event.coinPair());\n"
    "    }\n\n")

service = "web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java"
edit(service, [
    ("        String coinCode = event.getCoinCode();\n"
     "        BigDecimal price = event.getPrice();\n"
     "        long now = System.currentTimeMillis();",
     "        String coinCode = event.getCoinCode();\n"
     "        long protectGeneration = rtProtect.generation(coinCode);\n"
     "        BigDecimal price = event.getPrice();\n"
     "        long now = System.currentTimeMillis();"),
    ("        boolean firstCross = protectFirstCross(coinCode, price);",
     "        boolean firstCross = protectFirstCross(coinCode, price, protectGeneration);"),
    ("    private boolean protectFirstCross(String coinCode, BigDecimal price) {\n"
     "        boolean hit = rtProtect.firstHit(coinCode, price);",
     "    private boolean protectFirstCross(String coinCode, BigDecimal price, long protectGeneration) {\n"
     "        boolean hit = rtProtect.firstHit(coinCode, price, protectGeneration);"),
    ("        RealtimeProtectLines.Collector next = rtProtect.collector();",
     "        RealtimeProtectLines.Collector next = rtProtect.collector(protectGeneration);"),
    ("        next.store(coinCode);",
     "        if (!next.store(coinCode)) rtCheckLastMs.remove(coinCode);"),
    ("        runAfterCommit(() -> log.info(\"[Dynamic][PAPER] 매수 체결: id={} {} {}개 @ {} SL={} TP={} (수수료={}, 포지션 {})\",",
     "        runAfterCommit(() -> eventPublisher.publishEvent(\n"
     "                new PositionExposureChangedEvent(\"DYNAMIC\", coinPair)));\n"
     "        runAfterCommit(() -> log.info(\"[Dynamic][PAPER] 매수 체결: id={} {} {}개 @ {} SL={} TP={} (수수료={}, 포지션 {})\","),
])
add_before(service, "    @Transactional\n    public void onRealtimePriceEvent(RealtimePriceEvent event) {",
    "    @org.springframework.transaction.event.TransactionalEventListener(phase = org.springframework.transaction.event.TransactionPhase.AFTER_COMMIT, fallbackExecution = true)\n"
    "    public void onCommittedPositionExposureChanged(PositionExposureChangedEvent event) {\n"
    "        if (!\"DYNAMIC\".equals(event.sessionKind())) return;\n"
    "        rtProtect.invalidate(event.coinPair());\n"
    "        rtCheckLastMs.remove(event.coinPair());\n"
    "    }\n\n")

service = "web-api/src/main/java/com/cryptoautotrader/api/service/OrderSettlementService.java"
edit(service, [
    ("    @org.springframework.beans.factory.annotation.Autowired(required = false)\n"
     "    private TelegramNotificationService telegramService;",
     "    @org.springframework.beans.factory.annotation.Autowired(required = false)\n"
     "    private TelegramNotificationService telegramService;\n\n"
     "    @org.springframework.beans.factory.annotation.Autowired(required = false)\n"
     "    private org.springframework.context.ApplicationEventPublisher eventPublisher;"),
    ("        bufferCommittedBuy(applied);\n        return true;",
     "        if (eventPublisher != null && applied.deltaVolume().signum() > 0) {\n"
     "            eventPublisher.publishEvent(new PositionExposureChangedEvent(applied.kind(), applied.coinPair()));\n"
     "        }\n"
     "        bufferCommittedBuy(applied);\n        return true;"),
])

service = "web-api/src/main/java/com/cryptoautotrader/api/service/OrderExecutionEngine.java"
edit(service, [
    ("    @Autowired(required = false)\n    private TelegramNotificationService telegramService;",
     "    @Autowired(required = false)\n    private TelegramNotificationService telegramService;\n\n"
     "    @Autowired(required = false)\n"
     "    private org.springframework.context.ApplicationEventPublisher exposureEventPublisher;"),
    ("        if (\"BUY\".equalsIgnoreCase(order.getSide())) {\n"
     "            handleBuyFill(order);\n"
     "        } else if (\"SELL\".equalsIgnoreCase(order.getSide())) {\n"
     "            handleSellFill(order);\n"
     "        }",
     "        if (\"BUY\".equalsIgnoreCase(order.getSide())) {\n"
     "            handleBuyFill(order);\n"
     "            publishPositionExposureAfterCommit(order);\n"
     "        } else if (\"SELL\".equalsIgnoreCase(order.getSide())) {\n"
     "            handleSellFill(order);\n"
     "        }"),
])
add_before(service, "    private void handleSellFill(OrderEntity order) {",
    "    private void publishPositionExposureAfterCommit(OrderEntity order) {\n"
    "        if (exposureEventPublisher == null || order.getFilledQuantity() == null\n"
    "                || order.getFilledQuantity().signum() <= 0\n"
    "                || !OrderSettlementService.isSharedPoolKind(order.getSessionKind())) return;\n"
    "        Runnable publish = () -> exposureEventPublisher.publishEvent(\n"
    "                new PositionExposureChangedEvent(order.getSessionKind(), order.getCoinPair()));\n"
    "        if (TransactionSynchronizationManager.isSynchronizationActive()) {\n"
    "            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {\n"
    "                @Override public void afterCommit() { publish.run(); }\n"
    "            });\n"
    "        } else {\n"
    "            publish.run();\n"
    "        }\n"
    "    }\n\n")

# Reuse the retained end-to-end H2 probe and add a Spring-published invalidation case.
probe_path = OUT / "WeekendNewPositionCacheProbeTest.java"
probe = probe_path.read_text(encoding="utf-8").replace(
    "class WeekendNewPositionCacheProbeTest", "class WeekendNewPositionInvalidationProbeTest")
probe = probe.replace("    @Autowired private LiveTradingService liveTradingService;",
    "    @Autowired private org.springframework.context.ApplicationEventPublisher eventPublisher;\n"
    "    @Autowired private LiveTradingService liveTradingService;")
method = r'''
    @Test
    void committedExposureChangeInvalidatesSameCoinThrottleForLiveAndDynamic() {
        for (String kind : List.of("LIVE", "DYNAMIC")) {
            String coin = newCoin();
            Fx old = holding(kind, null, new BigDecimal("285"), coin);
            assertThat(tick(old, "300")).isTrue();
            elapsed(old, "LIVE".equals(kind) ? "rtStopLossLastCheckMs" : "rtCheckLastMs", 1_000);

            Fx added = holding(kind, null, new BigDecimal("299.5"), coin);
            assertThat(tick(added, "299.4")).as("baseline throttle for new line " + kind).isFalse();
            eventPublisher.publishEvent(new PositionExposureChangedEvent(kind, coin));
            assertThat(tick(added, "299.4")).as("committed exposure invalidates cache " + kind).isTrue();
        }
    }
'''
method2 = r'''
    @Test
    void staleScanCannotOverwriteCommittedExposureInvalidation() {
        String coin = newCoin();
        Fx old = holding("LIVE", null, new BigDecimal("285"), coin);
        assertThat(tick(old, "300")).isTrue();
        RealtimeProtectLines protections = (RealtimeProtectLines)
                ReflectionTestUtils.getField(target(old), "rtProtect");
        RealtimeProtectLines.Collector staleScan = protections.collector(protections.generation(coin));
        staleScan.add(new BigDecimal("300"), new BigDecimal("285"), null, null);

        Fx added = holding("LIVE", null, new BigDecimal("299.5"), coin);
        eventPublisher.publishEvent(new PositionExposureChangedEvent("LIVE", coin));
        assertThat(staleScan.store(coin)).as("an older scan cannot republish stale protection lines").isFalse();
        assertThat(tick(added, "299.4")).as("the throttle marker was invalidated with the stale scan").isTrue();
    }
'''
probe = probe[:probe.rfind("}")] + method + method2 + probe[probe.rfind("}"):]
same_session_method = r'''
    @Test
    void committedFillInvalidatesAndKeepsDuplicateSiblingOpenWhileSellIntentPending() {
        String coin = "KRW-DUP-" + (System.nanoTime() % 100000);
        Fx existing = holding("LIVE", null, new BigDecimal("285"), coin);
        assertThat(tick(existing, "300")).isTrue();

        PositionEntity added = positionRepository.saveAndFlush(PositionEntity.builder()
                .coinPair(coin).side("BUY").entryPrice(new BigDecimal("300"))
                .avgPrice(new BigDecimal("300")).size(BigDecimal.ZERO)
                .investedKrw(BigDecimal.ZERO).entryAllocationKrw(new BigDecimal("300"))
                .stopLossPrice(new BigDecimal("299.5")).status("OPEN")
                .sessionKind("LIVE").sessionId(existing.sessionId()).openedAt(Instant.now()).build());
        Fx newlyFilled = new Fx("LIVE", existing.sessionId(), added.getId(), coin);

        assertThat(tick(newlyFilled, "299.4"))
                .as("the existing protection cache throttles before the new fill").isFalse();
        OrderEntity buy = orderRepository.saveAndFlush(OrderEntity.builder()
                .coinPair(coin).side("BUY").orderType("MARKET")
                .quantity(new BigDecimal("300")).reservedKrw(new BigDecimal("300"))
                .state("SUBMITTED").sessionKind("LIVE").sessionId(existing.sessionId())
                .positionId(added.getId()).exchangeOrderId("offline-duplicate-fill-" + added.getId())
                .clientOrderId("offline-duplicate-client-" + added.getId())
                .feeSource(OrderExecutionEngine.FEE_SOURCE_PENDING)
                .createdAt(Instant.now()).submittedAt(Instant.now()).build());
        OrderResponse fill = new OrderResponse();
        fill.setUuid(buy.getExchangeOrderId());
        fill.setSide("bid"); fill.setOrdType("price"); fill.setState("done"); fill.setMarket(coin);
        fill.setPrice(new BigDecimal("300")); fill.setExecutedVolume(BigDecimal.ONE);
        fill.setExecutedFunds(new BigDecimal("300")); fill.setPaidFee(new BigDecimal("0.15"));

        assertThat(settlementService.observeAndApplyBuyFill(buy.getId(), fill)).isTrue();
        assertThat(tick(newlyFilled, "299.4"))
                .as("committed fill invalidates throttle and checks the new duplicate-row stop").isTrue();
        System.out.println("[G34-FIX] positions=" + positionRepository.findBySessionKindAndSessionId("LIVE", existing.sessionId())
                .stream().map(p -> p.getId() + ":" + p.getStatus()).toList());
        System.out.println("[G34-FIX] orders=" + orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", existing.sessionId())
                .stream().map(o -> o.getId() + ":" + o.getSide() + ":" + o.getState() + ":" + o.getPositionId()).toList());
        List<OrderEntity> submitted = orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc(
                "LIVE", existing.sessionId());
        List<OrderEntity> sellOrders = submitted.stream().filter(o -> "SELL".equalsIgnoreCase(o.getSide())).toList();
        assertThat(submitted).hasSize(2);
        assertThat(sellOrders).hasSize(1);
        Long soldPositionId = sellOrders.get(0).getPositionId();
        Long siblingPositionId = soldPositionId.equals(existing.positionId()) ? added.getId() : existing.positionId();
        assertThat(positionRepository.findById(soldPositionId).orElseThrow().getStatus()).isEqualTo("CLOSING");
        assertThat(positionRepository.findById(siblingPositionId).orElseThrow().getStatus())
                .as("the sibling has no order intent and remains protected OPEN").isEqualTo("OPEN");
        eventPublisher.publishEvent(new PositionExposureChangedEvent("LIVE", coin));
        assertThat(tick(newlyFilled, "299.4")).as("pending LIVE SELL blocks another duplicate-row intent").isTrue();
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", existing.sessionId()))
                .hasSize(2);
        assertThat(positionRepository.findById(siblingPositionId).orElseThrow().getStatus()).isEqualTo("OPEN");
    }
'''
probe = probe[:probe.rfind("}")] + same_session_method + probe[probe.rfind("}"):]
intent_ready_method = r'''
    @Test
    void intentReadyLiveSellKeepsDuplicateSiblingOpen() {
        String coin = "KRW-G34R-" + (System.nanoTime() % 10000);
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
                .orderType("MARKET").quantity(BigDecimal.ONE).state("INTENT_READY")
                .sessionKind("LIVE").sessionId(first.sessionId()).positionId(first.positionId())
                .clientOrderId("offline-g34-ready-" + sibling.getId()).createdAt(Instant.now()).build());
        eventPublisher.publishEvent(new PositionExposureChangedEvent("LIVE", coin));
        int before = sells(first);
        assertThat(tick(first, "299.4")).isTrue();
        assertThat(sells(first)).as("INTENT_READY is an active SELL state").isEqualTo(before);
        assertThat(positionRepository.findById(sibling.getId()).orElseThrow().getStatus())
                .as("sibling stays OPEN and protected while intent is ready").isEqualTo("OPEN");
    }
'''
probe = probe[:probe.rfind("}")] + intent_ready_method + probe[probe.rfind("}"):]
(ROOT / "web-api/src/test/java/com/cryptoautotrader/api/service/WeekendNewPositionInvalidationProbeTest.java").write_text(
    probe, encoding="utf-8", newline="\n")

(OUT / "H2_INVALIDATION_SCRATCH.json").write_text(json.dumps({
    "root": str(ROOT), "source_pin": PIN,
    "test_plan": [
        "WeekendNewPositionInvalidationProbeTest.committedExposureChangeInvalidatesSameCoinThrottleForLiveAndDynamic",
        "WeekendNewPositionInvalidationProbeTest.staleScanCannotOverwriteCommittedExposureInvalidation",
        "WeekendNewPositionInvalidationProbeTest.committedSettlementFillInvalidatesNewPositionProtectionCache",
        "WeekendNewPositionInvalidationProbeTest.nonAtomicLimitBuyFillInvalidatesNewPositionProtectionCacheAfterCommit",
        "WeekendNewPositionInvalidationProbeTest.committedFillInvalidatesAndKeepsDuplicateSiblingOpenWhileSellIntentPending",
        "WeekendNewPositionInvalidationProbeTest.intentReadyLiveSellKeepsDuplicateSiblingOpen",
    ],
    "mode": "isolated H2; offline; exchange clients mocked; existing NetworkIsolationGuard retained",
    "status": "candidate not applied to checkout product sources"
}, indent=2) + "\n", encoding="utf-8", newline="\n")

changed_paths = [
    "web-api/src/main/java/com/cryptoautotrader/api/service/PositionExposureChangedEvent.java",
    "web-api/src/main/java/com/cryptoautotrader/api/service/RealtimeProtectLines.java",
    "web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java",
    "web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java",
    "web-api/src/main/java/com/cryptoautotrader/api/service/OrderSettlementService.java",
    "web-api/src/main/java/com/cryptoautotrader/api/service/OrderExecutionEngine.java",
    "web-api/src/test/java/com/cryptoautotrader/api/service/WeekendNewPositionInvalidationProbeTest.java",
]
patch_parts = []
hashes = {}
for rel in changed_paths:
    target = ROOT / rel
    after = target.read_bytes()
    hashes[rel] = hashlib.sha256(after).hexdigest()
    exists = subprocess.run(["git", "cat-file", "-e", f"{PIN}:{rel}"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    before = subprocess.check_output(["git", "show", f"{PIN}:{rel}"]) if exists else b""
    old_lines = before.decode("utf-8").splitlines(keepends=True)
    new_lines = after.decode("utf-8").splitlines(keepends=True)
    a = "a/" + rel if before else "/dev/null"
    b = "b/" + rel
    patch_parts.extend(difflib.unified_diff(old_lines, new_lines, fromfile=a, tofile=b, n=0))
patch_bytes = "".join(patch_parts).encode("utf-8")
(OUT / "new-position-cache-invalidation.patch").write_bytes(patch_bytes)
(OUT / "C2_NEW_POSITION_INVALIDATION_CANDIDATE.json").write_text(json.dumps({
    "source_pin": PIN,
    "source_revision": "G21 cache invalidation + G32 LIVE duplicate-row scan + G34 serialized active-sell guard (including INTENT_READY)",
    "product_tree_modified": False,
    "status": "offline review candidate only; not accepted/applied/deployed",
    "changed_file_sha256": hashes,
    "patch_sha256": hashlib.sha256(patch_bytes).hexdigest(),
}, indent=2) + "\n", encoding="utf-8", newline="\n")
print(ROOT)
