package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.controller.PaperTradingController;
import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.dto.LiveTradingStartRequest;
import com.cryptoautotrader.api.dto.MultiStrategyLiveTradingRequest;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.core.risk.EntryFilterProfile;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * 다중 실전매매 생성 요청의 {@code strategyParams}/{@code maxHoldHours} 방어적 전파 및
 * 모의투자 단건 상세 API({@code toBalanceMap})의 {@code strategyParams} 포함 계약 테스트.
 */
class LiveTradingMultiSessionParamsTest {

    @Test
    @DisplayName("다중 실전 요청 변환 시 strategyParams·maxHoldHours가 각 전략에 독립 방어적 복사로 전파된다")
    void toSingleStartRequestCopiesStrategyParamsAndMaxHoldHoursDefensively() {
        Map<String, Object> params = new HashMap<>();
        params.put(EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO, true);
        params.put(EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, 3.0);

        MultiStrategyLiveTradingRequest req = new MultiStrategyLiveTradingRequest();
        req.setStrategyTypes(List.of("COMPOSITE_MTF_BTC", "COMPOSITE_MTF_MOMENTUM"));
        req.setCoinPair("KRW-BTC");
        req.setTimeframe("H1");
        req.setInitialCapital(new BigDecimal("100000"));
        req.setStopLossPct(new BigDecimal("5.0"));
        req.setInvestRatio(new BigDecimal("80"));
        req.setMaxHoldHours(24);
        req.setStrategyParams(params);
        req.setAllowExperimentalLive(false);

        LiveTradingStartRequest first = LiveTradingService.toSingleStartRequest(req, "COMPOSITE_MTF_BTC");
        LiveTradingStartRequest second = LiveTradingService.toSingleStartRequest(req, "COMPOSITE_MTF_MOMENTUM");

        assertThat(first.getStrategyType()).isEqualTo("COMPOSITE_MTF_BTC");
        assertThat(first.getMaxHoldHours()).isEqualTo(24);
        assertThat(first.getStopLossPct()).isEqualByComparingTo("5.0");
        assertThat(first.getStrategyParams())
                .containsEntry(EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO, true)
                .containsEntry(EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, 3.0);

        // 방어적 복사: first 맵을 수정해도 second나 원본 req에 영향이 없어야 한다.
        first.getStrategyParams().put("mutated", true);
        assertThat(second.getStrategyParams()).doesNotContainKey("mutated");
        assertThat(req.getStrategyParams()).doesNotContainKey("mutated");

        // strategyParams 미지정 시 null 유지 (기존 기본 동작 불변)
        MultiStrategyLiveTradingRequest bare = new MultiStrategyLiveTradingRequest();
        bare.setStrategyTypes(List.of("COMPOSITE_MTF_BTC"));
        bare.setCoinPair("KRW-BTC");
        bare.setTimeframe("H1");
        bare.setInitialCapital(new BigDecimal("100000"));
        LiveTradingStartRequest bareSingle = LiveTradingService.toSingleStartRequest(bare, "COMPOSITE_MTF_BTC");
        assertThat(bareSingle.getStrategyParams()).isNull();
        assertThat(bareSingle.getMaxHoldHours()).isNull();
    }

    @Test
    @DisplayName("PaperTradingController 단건 잔고 조회 응답에도 strategyParams가 포함된다")
    void paperSessionBalanceResponseIncludesStrategyParams() {
        PaperTradingService paperService = mock(PaperTradingService.class);
        PaperPositionRepository posRepo = mock(PaperPositionRepository.class);
        PaperTradingController controller = new PaperTradingController(paperService, posRepo);

        Map<String, Object> expectedParams = Map.of(
                "executionMode", "LIVE_ALIGNED",
                EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO, true,
                EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, 3.0
        );
        VirtualBalanceEntity entity = VirtualBalanceEntity.builder()
                .id(607L)
                .strategyName("COMPOSITE_MTF_BTC")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .status("RUNNING")
                .initialCapital(new BigDecimal("10000000"))
                .totalKrw(new BigDecimal("10000000"))
                .availableKrw(new BigDecimal("10000000"))
                .realizedPnl(BigDecimal.ZERO)
                .totalFee(BigDecimal.ZERO)
                .startedAt(Instant.now())
                .strategyParams(expectedParams)
                .build();

        when(paperService.getSessionValuation(607L))
                .thenReturn(new PaperTradingService.SessionValuation(entity, 0L));

        ApiResponse<Map<String, Object>> res = controller.getSessionBalance(607L);
        assertThat(res.isSuccess()).isTrue();
        assertThat(res.getData()).containsKey("strategyParams");
        assertThat(res.getData().get("strategyParams")).isEqualTo(expectedParams);
    }
}
