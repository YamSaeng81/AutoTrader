package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.*;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.entity.RiskConfigEntity;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.service.*;
import com.cryptoautotrader.api.util.OrderAmounts;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import jakarta.validation.Valid;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

// 예외 처리는 GlobalExceptionHandler 에서 일괄 처리:
//   SessionNotFoundException  → 404
//   SessionStateException     → 409
//   MethodArgumentNotValidException → 400

/**
 * 실전 매매 API 컨트롤러 -- 다중 세션 지원
 * DESIGN.md 섹션 4.4 API 명세 구현
 */
@RestController
@RequestMapping("/api/v1/trading")
@RequiredArgsConstructor
@Slf4j
public class TradingController {

    private final LiveTradingService liveTradingService;
    private final DynamicTradingService dynamicTradingService;
    private final PositionService positionService;
    private final OrderExecutionEngine orderExecutionEngine;
    private final RiskManagementService riskManagementService;
    private final ExchangeHealthMonitor exchangeHealthMonitor;
    private final TelegramNotificationService telegramNotificationService;
    private final PositionRepository positionRepository;
    private final BenchmarkAlphaService benchmarkAlphaService;
    private final com.cryptoautotrader.api.service.UnknownOrderAdjustmentService unknownOrderAdjustmentService;
    private final com.cryptoautotrader.api.service.SellQuarantineReleaseService sellQuarantineReleaseService;
    private final SessionOrderPages sessionOrderPages;
    private final EntryPauseService entryPauseService;
    private final DynamicPerformanceSummaryService dynamicPerformanceSummaryService;

    @Autowired(required = false)
    private UpbitOrderClient upbitOrderClient;

    // -- 세션 관리 ------------------------------------------------

    /** 새 매매 세션 생성 */
    @PostMapping("/sessions")
    public ApiResponse<LiveTradingSessionEntity> createSession(
            @Valid @RequestBody LiveTradingStartRequest request) {
        return ApiResponse.ok(liveTradingService.createSession(request));
    }

    /** 다중 전략 일괄 세션 생성 (동일 코인/타임프레임/투자금, 전략별 독립 세션) */
    @PostMapping("/sessions/multi")
    public ApiResponse<List<LiveTradingSessionEntity>> createMultipleSessions(
            @Valid @RequestBody MultiStrategyLiveTradingRequest request) {
        return ApiResponse.ok(liveTradingService.createMultipleSessions(request));
    }

    /** 전체 세션 목록 */
    @GetMapping("/sessions")
    public ApiResponse<List<LiveTradingSessionEntity>> listSessions() {
        return ApiResponse.ok(liveTradingService.listSessions());
    }

    /**
     * 세션 인덱스 — 선택 UI용 통합 목록(삭제/모의/동적 세션 포함, sessionId 내림차순).
     *
     * <p>live_trading_session 과 dynamic_session 은 별도 BIGSERIAL 이라 sessionId 가 겹칠 수
     * 있다. 두 목록은 각자 sessionType(LIVE/PAPER/DYNAMIC)으로 이미 구분되어 있으므로 단순
     * 연결(concat) 후 정렬만 하면 되고, sessionId 단일 키로 병합하면 안 된다(겹치는 ID의
     * 한쪽이 사라짐).</p>
     */
    @GetMapping("/sessions/index")
    public ApiResponse<List<java.util.Map<String, Object>>> sessionIndex() {
        List<java.util.Map<String, Object>> combined = new java.util.ArrayList<>(liveTradingService.getSessionIndex());
        combined.addAll(dynamicTradingService.getSessionIndex());
        combined.sort(java.util.Comparator.comparingLong(
                (java.util.Map<String, Object> m) -> ((Number) m.get("sessionId")).longValue()).reversed());
        return ApiResponse.ok(combined);
    }

    /** 세션 상세 조회 */
    @GetMapping("/sessions/{id}")
    public ApiResponse<LiveTradingSessionEntity> getSession(@PathVariable Long id) {
        return ApiResponse.ok(liveTradingService.getSession(id));
    }

    /** 세션 시작 */
    @PostMapping("/sessions/{id}/start")
    public ApiResponse<LiveTradingSessionEntity> startSession(@PathVariable Long id) {
        return ApiResponse.ok(liveTradingService.startSession(id));
    }

    /** 세션 정지 */
    @PostMapping("/sessions/{id}/stop")
    public ApiResponse<LiveTradingSessionEntity> stopSession(
            @PathVariable Long id,
            @RequestParam(name = ExpectedExecutionParam.NAME, required = false) String expectedStartedAt) {
        java.time.Instant expected = ExpectedExecutionParam.parse(expectedStartedAt);
        return ApiResponse.ok(expected == null
                ? liveTradingService.stopSession(id)
                : liveTradingService.stopSession(id, expected));
    }

    /** 세션 비상 정지 — {@code expectedStartedAt} 이 있으면 그 실행이 지금 RUNNING 일 때만(아니면 409 EXECUTION_CHANGED, 변경 없음). */
    @PostMapping("/sessions/{id}/emergency-stop")
    public ApiResponse<LiveTradingSessionEntity> emergencyStopSession(
            @PathVariable Long id,
            @RequestParam(name = ExpectedExecutionParam.NAME, required = false) String expectedStartedAt) {
        java.time.Instant expected = ExpectedExecutionParam.parse(expectedStartedAt);
        return ApiResponse.ok(expected == null
                ? liveTradingService.emergencyStopSession(id)
                : liveTradingService.emergencyStopSession(id, expected));
    }

    /** 장기 UNKNOWN 수동 조정 요청 — 책임자·근거·미해결 위험은 필수, 금액은 세션에 돌려줄 원화(0 이면 기록만). */
    public record ManualAdjustmentRequest(String adjustedBy, String reason, String evidence,
                                          java.math.BigDecimal releaseKrw, String unresolvedRisk) {}

    /**
     * 장기 UNKNOWN 주문의 수동 조정 (2026-10-15, V91). 🔴 주문 상태는 UNKNOWN 그대로다(FAILED 로 바꾸지 않는다) — 회계만 맞추고
     * 근거·금액·책임자·미해결 위험을 남긴다. 공유 풀은 이 주문을 계속 미결로 센다. {@code UNKNOWN_ORDER_STATE_DESIGN.md} §1.1.
     */
    @PostMapping("/orders/{id}/manual-adjustment")
    public ApiResponse<com.cryptoautotrader.api.service.UnknownOrderAdjustmentService.Adjustment> manualAdjustment(
            @PathVariable Long id, @RequestBody ManualAdjustmentRequest req) {
        return ApiResponse.ok(unknownOrderAdjustmentService.record(id, req.adjustedBy(), req.reason(), req.evidence(),
                req.releaseKrw(), req.unresolvedRisk(), java.time.Instant.now()));
    }

    /** 매도 격리 해제 요청 — 책임자·근거·증거는 필수, 대조한 포지션 수량은 지금 DB 값과 같아야 한다. */
    public record QuarantineReleaseRequest(String releasedBy, String reason, String evidence,
                                           java.math.BigDecimal confirmedPositionSize) {}

    /**
     * 매도 격리 해제 (2026-10-19, V94). 🔴 "이 매도는 이미 포지션·잔액에 반영돼 있다" 는 사람의 판정을 반영 표시로 남긴다 — 잔액·수량·주문 상태는
     * 바꾸지 않는다. 포지션 수량 = 체결 매수 합 − 체결 매도 합이 아니면(이 매도가 수량에 빠지지 않았으면) 거절한다.
     */
    @PostMapping("/orders/{id}/quarantine-release")
    public ApiResponse<com.cryptoautotrader.api.service.SellQuarantineReleaseService.Release> quarantineRelease(
            @PathVariable Long id, @RequestBody QuarantineReleaseRequest req) {
        return ApiResponse.ok(sellQuarantineReleaseService.release(id, req.releasedBy(), req.reason(), req.evidence(),
                req.confirmedPositionSize(), java.time.Instant.now()));
    }

    /** 세션 삭제 (STOPPED 상태만) */
    @DeleteMapping("/sessions/{id}")
    public ApiResponse<Void> deleteSession(@PathVariable Long id) {
        liveTradingService.deleteSession(id);
        return ApiResponse.ok(null);
    }

    /** 세션의 포지션 목록 */
    @GetMapping("/sessions/{id}/positions")
    public ApiResponse<List<PositionEntity>> getSessionPositions(@PathVariable Long id) {
        return ApiResponse.ok(liveTradingService.getSessionPositions(id));
    }

    /** 세션 가격 차트 데이터 (캔들 + 매수매도 시점) */
    @GetMapping("/sessions/{id}/chart")
    public ApiResponse<Map<String, Object>> getSessionChart(@PathVariable Long id) {
        List<MarketDataCacheEntity> candles = liveTradingService.getChartCandles(id);
        BigDecimal feeRate = fetchFeeRate(liveTradingService.getSession(id).getCoinPair());
        List<Map<String, Object>> allOrders = liveTradingService.getAllSessionOrders(id).stream()
                .map(o -> toOrderMap(o, feeRate))
                .toList();

        List<Map<String, Object>> candleData = candles.stream().map(c -> {
            Map<String, Object> m = new HashMap<>();
            m.put("time", c.getTime().toEpochMilli());
            m.put("open", c.getOpen());
            m.put("high", c.getHigh());
            m.put("low", c.getLow());
            m.put("close", c.getClose());
            m.put("volume", c.getVolume());
            return m;
        }).toList();

        return ApiResponse.ok(Map.of("candles", candleData, "orders", allOrders));
    }

    /**
     * 세션의 주문 내역 — 허용 필드 {@link OrderView} 페이지(읽기 API 1단계, 2026-11-29).
     *
     * <p>응답 모양 {@code ApiResponse<Page<…>>}·기본 순서(createdAt 최신순)·page/size 의미는 그대로다. 엔티티 직렬화를 끊어
     * {@code responseJson}·{@code clientOrderId}·{@code intentOwner}·{@code failedReason} 원문·거래소 주문번호 전체값이 나가지 않는다.
     * 세션 없음은 404, page 음수·size 1~100 밖·허용 밖 정렬은 400.</p>
     */
    @GetMapping("/sessions/{id}/orders")
    public ApiResponse<Page<OrderView>> getSessionOrders(
            @PathVariable Long id,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size,
            @RequestParam(required = false) String sort) {
        PageRequest request = SessionOrderPages.request(page, size, sort); // 검증 먼저 — 잘못된 입력은 세션 조회 전에 400
        liveTradingService.getSession(id); // 존재 확인 — 없으면 SessionNotFoundException(404)
        return ApiResponse.ok(sessionOrderPages.page("LIVE", id, request.getPageNumber(), request.getPageSize(), sort));
    }

    // -- 전체 매매 상태 -------------------------------------------

    /** 전체 비상 정지 (모든 세션) */
    @PostMapping("/emergency-stop")
    public ApiResponse<TradingStatusResponse> emergencyStopAll() {
        liveTradingService.emergencyStopAll(false);
        return ApiResponse.ok(liveTradingService.getGlobalStatus());
    }

    /** §10 비상 청산 dry-run — 실제 주문 없이 청산 시나리오만 로그 기록 */
    @PostMapping("/emergency-stop/dry-run")
    public ApiResponse<TradingStatusResponse> emergencyStopDryRun() {
        liveTradingService.emergencyStopAll(true);
        return ApiResponse.ok(liveTradingService.getGlobalStatus());
    }

    /** 전체 매매 상태 요약 */
    @GetMapping("/status")
    public ApiResponse<TradingStatusResponse> getStatus() {
        return ApiResponse.ok(liveTradingService.getGlobalStatus());
    }

    // -- FD01 실자금 신규 진입 일시중지 (청산·손절·추적 유지) -------------

    /** 신규 진입 일시중지 요청 — 사유 필수(최대 500자). */
    public record EntryPauseRequest(String reason, String updatedBy) {}

    /** 신규 진입 재개 요청 — 사유 선택(최대 500자). */
    public record EntryPauseResumeRequest(String reason, String updatedBy) {}

    /** FD01 현재 실자금 신규 진입 일시중지 상태 조회 */
    @GetMapping("/entry-pause")
    public ApiResponse<EntryPauseService.Status> getEntryPauseStatus() {
        return ApiResponse.ok(entryPauseService.currentStatus());
    }

    /** FD01 운영자 수동 신규 진입 일시중지(ON) — LIVE·DYNAMIC 신규 매수만 중단, 기존 보유 손절·청산 유지 */
    @PostMapping("/entry-pause")
    public ApiResponse<EntryPauseService.Status> pauseEntry(@RequestBody(required = false) EntryPauseRequest req) {
        try {
            String reason = req == null ? null : req.reason();
            String updatedBy = req == null ? null : req.updatedBy();
            return ApiResponse.ok(entryPauseService.pauseManual(reason, updatedBy));
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage(), e);
        }
    }

    /** FD01 운영자 수동 신규 진입 재개(OFF) */
    @PostMapping("/entry-pause/resume")
    public ApiResponse<EntryPauseService.Status> resumeEntry(@RequestBody(required = false) EntryPauseResumeRequest req) {
        try {
            String reason = req == null ? null : req.reason();
            String updatedBy = req == null ? null : req.updatedBy();
            return ApiResponse.ok(entryPauseService.resume(reason, updatedBy, Instant.now()));
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage(), e);
        }
    }

    // -- 포지션 관리 (전체) ----------------------------------------

    /**
     * 현재 열린 포지션 목록.
     *
     * <p>기본은 실전매매(LIVE)만 반환한다 — 이 컨트롤러는 실전매매 화면 전용이고,
     * 필터가 없으면 동적 멀티코인 세션 포지션이 섞여 보인다.
     * {@code ?sessionKind=ALL} 로 전체 조회 가능.</p>
     */
    @GetMapping("/positions")
    public ApiResponse<List<PositionEntity>> getPositions(
            @RequestParam(defaultValue = "LIVE") String sessionKind) {
        return ApiResponse.ok("ALL".equalsIgnoreCase(sessionKind)
                ? positionService.getOpenPositions()
                : positionService.getOpenPositions(sessionKind.toUpperCase()));
    }

    /** 포지션 상세 조회 */
    @GetMapping("/positions/{id}")
    public ApiResponse<PositionEntity> getPosition(@PathVariable Long id) {
        return ApiResponse.ok(positionService.getPosition(id));
    }

    // -- 주문 관리 (전체) ------------------------------------------

    /** 주문 내역 (페이징) — 세션/날짜 필터 선택 적용 */
    @GetMapping("/orders")
    public ApiResponse<Page<OrderEntity>> getOrders(
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size,
            @RequestParam(required = false) java.util.List<Long> sessionId,
            @RequestParam(required = false) @org.springframework.format.annotation.DateTimeFormat(iso = org.springframework.format.annotation.DateTimeFormat.ISO.DATE) LocalDate dateFrom,
            @RequestParam(required = false) @org.springframework.format.annotation.DateTimeFormat(iso = org.springframework.format.annotation.DateTimeFormat.ISO.DATE) LocalDate dateTo) {
        ZoneId kst = ZoneId.of("Asia/Seoul");
        Instant from = dateFrom != null ? dateFrom.atStartOfDay(kst).toInstant() : null;
        Instant to   = dateTo  != null ? dateTo.plusDays(1).atStartOfDay(kst).toInstant() : null;
        return ApiResponse.ok(orderExecutionEngine.getOrders(PageRequest.of(page, size), sessionId, from, to));
    }

    /** 주문 상세 조회 */
    @GetMapping("/orders/{id}")
    public ApiResponse<OrderEntity> getOrder(@PathVariable Long id) {
        return orderExecutionEngine.getOrder(id)
                .map(ApiResponse::ok)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND,
                        "주문을 찾을 수 없습니다: id=" + id));
    }

    /** 주문 취소 */
    @DeleteMapping("/orders/{id}")
    public ApiResponse<OrderEntity> cancelOrder(@PathVariable Long id) {
        return ApiResponse.ok(orderExecutionEngine.cancelOrder(id));
    }

    // -- 리스크 설정 -----------------------------------------------

    /** 리스크 설정 조회 */
    @GetMapping("/risk/config")
    public ApiResponse<RiskConfigEntity> getRiskConfig() {
        return ApiResponse.ok(riskManagementService.getRiskConfig());
    }

    /** 리스크 설정 수정 */
    @PutMapping("/risk/config")
    public ApiResponse<RiskConfigEntity> updateRiskConfig(@Valid @RequestBody RiskConfigEntity config) {
        return ApiResponse.ok(riskManagementService.updateRiskConfig(config));
    }

    // -- 거래소 상태 -----------------------------------------------

    /** 거래소 연결 상태 조회 */
    @GetMapping("/health/exchange")
    public ApiResponse<ExchangeHealthResponse> getExchangeHealth() {
        return ApiResponse.ok(exchangeHealthMonitor.getHealthStatus());
    }

    // -- 내부 변환 ─────────────────────────────────────────────

    private static final BigDecimal DEFAULT_FEE_RATE = new BigDecimal("0.0005");

    /** Upbit getOrderChance() API로 실시간 수수료율 조회. 실패 시 기본값 0.0005 사용. */
    private BigDecimal fetchFeeRate(String coinPair) {
        if (upbitOrderClient == null) return DEFAULT_FEE_RATE;
        try {
            Map<String, Object> chance = upbitOrderClient.getOrderChance(coinPair);
            Object askFee = chance.get("ask_fee");
            if (askFee != null) return new BigDecimal(askFee.toString());
        } catch (Exception e) {
            // API 호출 실패 시 기본값 사용
        }
        return DEFAULT_FEE_RATE;
    }

    private Map<String, Object> toOrderMap(OrderEntity o, BigDecimal feeRate) {
        BigDecimal price = o.getPrice() != null ? o.getPrice() : BigDecimal.ZERO;
        // ⚠️ o.getQuantity()를 그대로 쓰면 안 된다 — 시장가 매수 행은 KRW 금액이 들어 있어서
        //    price × quantity 수수료가 10^8 배로 튄다. 단위 판정은 OrderAmounts 가 담당.
        BigDecimal coinQty = OrderAmounts.coinQuantity(o);
        BigDecimal krwAmount = OrderAmounts.krwAmount(o);
        BigDecimal fee = krwAmount != null
                ? krwAmount.multiply(feeRate).setScale(0, RoundingMode.HALF_UP)
                : BigDecimal.ZERO;

        Map<String, Object> map = new HashMap<>();
        map.put("id", o.getId());
        map.put("coinPair", o.getCoinPair());
        map.put("side", o.getSide());
        map.put("price", price);
        map.put("quantity", coinQty != null ? coinQty : BigDecimal.ZERO);
        map.put("krwAmount", krwAmount != null ? krwAmount : BigDecimal.ZERO);
        map.put("fee", fee);
        map.put("state", o.getState());
        map.put("signalReason", o.getSignalReason() != null ? o.getSignalReason() : "");
        map.put("createdAt", o.getCreatedAt() != null ? o.getCreatedAt().toString() : null);
        map.put("filledAt", o.getFilledAt() != null ? o.getFilledAt().toString() : null);

        // SELL 주문: 연결된 포지션에서 매수단가·실현손익 추가
        if ("SELL".equals(o.getSide()) && o.getPositionId() != null) {
            positionRepository.findById(o.getPositionId()).ifPresent(pos -> {
                BigDecimal buyPrice = pos.getAvgPrice();
                BigDecimal realizedPnl = pos.getRealizedPnl() != null ? pos.getRealizedPnl() : BigDecimal.ZERO;
                // SELL 행이므로 coinQty 는 quantity 그대로 = 코인 수량이다 (OrderAmounts 참조)
                BigDecimal costBasis = coinQty != null ? buyPrice.multiply(coinQty) : BigDecimal.ZERO;
                BigDecimal pnlPct = costBasis.compareTo(BigDecimal.ZERO) > 0
                        ? realizedPnl.divide(costBasis, 4, RoundingMode.HALF_UP).multiply(BigDecimal.valueOf(100))
                        : BigDecimal.ZERO;
                map.put("buyPrice", buyPrice);
                map.put("realizedPnl", realizedPnl);
                map.put("realizedPnlPct", pnlPct);
            });
        }
        return map;
    }

    // -- 성과 통계 ------------------------------------------------

    /**
     * 전체 실전매매 성과 요약.
     * @param closedSince ISO-8601 날짜/시각(예: "2026-06-23" 또는 "2026-06-23T00:00:00Z") 지정 시
     *                     그 이후 청산된 포지션만 집계 — P0 체결가 버그(2026-06-23 수정) 이전
     *                     오염된 "가짜 본전" 데이터를 제외하고 볼 때 사용 (날짜만 지정 시 KST 자정 기준).
     */
    @GetMapping("/performance")
    public ApiResponse<PerformanceSummaryResponse> getPerformance(
            @RequestParam(required = false) String closedSince) {
        Instant since = parseClosedSince(closedSince);
        PerformanceSummaryResponse summary = liveTradingService.getPerformanceSummary(since);
        dynamicPerformanceSummaryService.enrich(summary, since);   // 선택 필드만 채운다 — LIVE 집계 불변
        return ApiResponse.ok(summary);
    }

    /**
     * 벤치마크(매수 후 보유) 대비 알파 — 2026-08-07 신설.
     *
     * <p>운영 중인 실자본 세션의 수익률을 같은 기간 BTC·알트를 그냥 보유했을 때와 비교한다.
     * 이 비교가 없어서 수개월간 "잘하고 있는지" 판정 자체가 불가능했다.
     */
    @GetMapping("/benchmark-alpha")
    public ApiResponse<Map<String, Object>> getBenchmarkAlpha() {
        return ApiResponse.ok(benchmarkAlphaService.getAlphaSummary());
    }

    private Instant parseClosedSince(String raw) {
        if (raw == null || raw.isBlank()) return null;
        try {
            return Instant.parse(raw);
        } catch (Exception e) {
            return LocalDate.parse(raw).atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
        }
    }

    // -- 텔레그램 알림 ---------------------------------------------

    /** 텔레그램 테스트 메시지 전송 */
    @PostMapping("/telegram/test")
    public ApiResponse<String> sendTelegramTest() {
        boolean success = telegramNotificationService.sendTestMessage();
        if (success) {
            return ApiResponse.ok("텔레그램 테스트 메시지 전송 성공");
        } else {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "텔레그램 메시지 전송 실패 — 봇 토큰 및 채팅 ID를 확인하세요.");
        }
    }
}
