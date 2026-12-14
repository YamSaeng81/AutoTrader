package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.core.risk.EntryFilterProfile;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * {@link MarketDataSyncService#collectionTargets()}가 PAPER F1 세션만 존재할 때도
 * {@code KRW-BTC:H1}을 수집 대상에 포함하는지 검증한다.
 */
class MarketDataSyncEntryFilterTest {

    private MarketDataSyncService newService(VirtualBalanceRepository balanceRepo) {
        LiveTradingSessionRepository liveRepo = mock(LiveTradingSessionRepository.class);
        when(liveRepo.findByStatus("RUNNING")).thenReturn(List.of());
        when(liveRepo.findByStatus("CREATED")).thenReturn(List.of());
        return new MarketDataSyncService(
                balanceRepo,
                mock(MarketDataUpsertService.class),
                mock(MarketDataCacheRepository.class),
                liveRepo);
    }

    @Test
    @DisplayName("KRW-ETH H1 PAPER F1 세션만 RUNNING이어도 KRW-BTC:H1이 수집 대상에 포함된다")
    void paperF1SessionAddsBtcH1ToCollectionTargets() {
        VirtualBalanceRepository balanceRepo = mock(VirtualBalanceRepository.class);
        VirtualBalanceEntity ethF1 = VirtualBalanceEntity.builder()
                .coinPair("KRW-ETH").timeframe("H1").status("RUNNING")
                .strategyParams(Map.of(EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO, true))
                .build();
        when(balanceRepo.findByStatusOrderByStartedAtAsc("RUNNING")).thenReturn(List.of(ethF1));

        List<String> keys = newService(balanceRepo).collectionTargets().stream()
                .map(p -> p[0] + ":" + p[1]).toList();
        assertThat(keys).contains("KRW-BTC:H1", "KRW-ETH:H1");
    }

    @Test
    @DisplayName("F2만 켠 PAPER 세션이나 F1 세션이 정지(RUNNING 없음)이면 KRW-BTC:H1을 추가하지 않는다")
    void f2OnlyOrStoppedF1DoesNotAddBtcH1() {
        VirtualBalanceRepository balanceRepo = mock(VirtualBalanceRepository.class);
        VirtualBalanceEntity ethF2Only = VirtualBalanceEntity.builder()
                .coinPair("KRW-ETH").timeframe("H1").status("RUNNING")
                .strategyParams(Map.of(EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, 3.0))
                .build();
        when(balanceRepo.findByStatusOrderByStartedAtAsc("RUNNING")).thenReturn(List.of(ethF2Only));

        List<String> keysF2 = newService(balanceRepo).collectionTargets().stream()
                .map(p -> p[0] + ":" + p[1]).toList();
        assertThat(keysF2).containsExactly("KRW-ETH:H1");

        // 정지된 F1 세션 (RUNNING 목록 비어 있음)
        when(balanceRepo.findByStatusOrderByStartedAtAsc("RUNNING")).thenReturn(List.of());
        List<String> keysStopped = newService(balanceRepo).collectionTargets().stream()
                .map(p -> p[0] + ":" + p[1]).toList();
        assertThat(keysStopped).isEmpty();
    }
}
