package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.controller.GlobalExceptionHandler;
import com.cryptoautotrader.api.controller.PaperTradingController;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.core.risk.ExitRuleChecker;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.catchThrowable;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.spy;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 보호 66세션(PAPER #522..587) 백엔드 정지 방어 테스트 — 단건 정지·일괄 정지·컨트롤러 409 응답.
 */
class PaperProtectedSessionStopGuardTest {

    private VirtualBalanceRepository balanceRepo;
    private PaperPositionRepository positionRepo;
    private PaperTradingService service;

    @BeforeEach
    void setUp() {
        balanceRepo = mock(VirtualBalanceRepository.class);
        positionRepo = mock(PaperPositionRepository.class);
        RiskManagementService risk = mock(RiskManagementService.class);
        when(risk.getExitRuleChecker()).thenReturn(new ExitRuleChecker(ExitRuleConfig.defaults()));
        service = new PaperTradingService(balanceRepo, positionRepo, mock(PaperOrderRepository.class),
                mock(MarketDataCacheRepository.class), mock(TelegramNotificationService.class),
                mock(OptimisticRetry.class), mock(RulesetRegistry.class), mock(StrategyLogRepository.class),
                risk, mock(StrategyEnablementGate.class));
    }

    private static VirtualBalanceEntity running(long id) {
        return VirtualBalanceEntity.builder().id(id).strategyName("DAILY_SMA20").coinPair("KRW-BTC").timeframe("H1")
                .totalKrw(BigDecimal.ONE).availableKrw(BigDecimal.ONE).initialCapital(BigDecimal.ONE)
                .status("RUNNING").build();
    }

    @Test
    @DisplayName("(1) 보호 경계 522·587 정지는 DeletionBlockedException 으로 거절되고 DB 조회·저장·포지션 조회가 0회다")
    void protectedStopBlocked() {
        for (long id : new long[]{522L, 587L}) {
            assertThatThrownBy(() -> service.stopWithOutcome(id))
                    .isInstanceOf(SessionDeletionGuard.DeletionBlockedException.class)
                    .hasMessageContaining("#" + id).hasMessageContaining("522~587");
        }
        verifyNoInteractions(balanceRepo, positionRepo);
    }

    @Test
    @DisplayName("(2) 경계 밖 521·588 은 보호 차단 없이 정상 조회 경로로 진입한다")
    void boundaryOutsidePassesGuard() {
        when(balanceRepo.findById(anyLong())).thenReturn(Optional.empty());
        for (long id : new long[]{521L, 588L}) {
            Throwable t = catchThrowable(() -> service.stopWithOutcome(id));
            assertThat(t).isNotInstanceOf(SessionDeletionGuard.DeletionBlockedException.class);
            verify(balanceRepo).findById(id);
        }
    }

    @Test
    @DisplayName("(3) stopAll 은 RUNNING [522, 550, 587, 607] 중 보호 세션을 건너뛰고 607 만 정지한다")
    void stopAllSkipsProtected() {
        when(balanceRepo.findAllByOrderByIdDesc())
                .thenReturn(List.of(running(607), running(587), running(550), running(522)));
        PaperTradingService spyService = spy(service);
        PaperTradingService.SessionValuation ok = new PaperTradingService.SessionValuation(running(607), 0);
        doReturn(ok).when(spyService).stopWithOutcome(607L);

        List<PaperTradingService.SessionValuation> result = spyService.stopAll();

        assertThat(result).containsExactly(ok);
        verify(spyService).stopWithOutcome(607L);
        verify(spyService, never()).stopWithOutcome(522L);
        verify(spyService, never()).stopWithOutcome(550L);
        verify(spyService, never()).stopWithOutcome(587L);
    }

    private MockMvc mvc(PaperTradingService svc) {
        return MockMvcBuilders.standaloneSetup(new PaperTradingController(svc, mock(PaperPositionRepository.class)))
                .setControllerAdvice(new GlobalExceptionHandler()).build();
    }

    @Test
    @DisplayName("(4) POST /sessions/522/stop 은 GlobalExceptionHandler 를 거쳐 HTTP 409 CONFLICT 로 응답한다")
    void controllerReturns409ForProtected() throws Exception {
        mvc(service).perform(post("/api/v1/paper-trading/sessions/522/stop"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("CONFLICT"));
    }

    @Test
    @DisplayName("(5) 일반 IllegalStateException(이미 정지됨 등)은 기존 INVALID_REQUEST 응답 계약을 유지한다")
    void controllerKeepsInvalidRequestContract() throws Exception {
        PaperTradingService svc = mock(PaperTradingService.class);
        when(svc.stopWithOutcome(any())).thenThrow(new IllegalStateException("이미 정지된 세션입니다."));
        mvc(svc).perform(post("/api/v1/paper-trading/sessions/700/stop"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("INVALID_REQUEST"))
                .andExpect(jsonPath("$.error.message").value("이미 정지된 세션입니다."));
    }
}
