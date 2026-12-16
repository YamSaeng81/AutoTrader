package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.BulkDeleteRequest;
import com.cryptoautotrader.api.dto.DataBatchCollectRequest;
import com.cryptoautotrader.api.dto.DataCollectRequest;
import com.cryptoautotrader.api.repository.BacktestTradeRepository;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import com.cryptoautotrader.api.service.BacktestJobService;
import com.cryptoautotrader.api.service.BacktestService;
import com.cryptoautotrader.api.service.CsvExportService;
import com.cryptoautotrader.api.service.DataCollectionService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.data.domain.PageRequest;

import java.time.LocalDate;
import java.util.List;
import java.util.stream.LongStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

/**
 * 백테스트·데이터 컨트롤러 입력 상한 방어와 CSV 수식 인젝션 방어 단위 테스트.
 */
class BacktestAndCsvInputGuardTest {

    private BacktestService backtestService;
    private BacktestTradeRepository tradeRepo;
    private BacktestController backtest;
    private DataCollectionService collection;
    private DataController data;

    @BeforeEach
    void setUp() {
        backtestService = mock(BacktestService.class);
        tradeRepo = mock(BacktestTradeRepository.class);
        backtest = new BacktestController(backtestService, mock(BacktestJobService.class), tradeRepo,
                mock(CandleDataRepository.class));
        collection = mock(DataCollectionService.class);
        data = new DataController(collection, mock(CandleDataRepository.class));
    }

    private static List<Long> ids(int n) {
        return LongStream.rangeClosed(1, n).boxed().toList();
    }

    @Test
    @DisplayName("(1) getTrades — size=9999999, page=-3 은 PageRequest.of(0, 10000) 으로 클램핑된다")
    void tradesPageClamped() {
        backtest.getTrades(1L, -3, 9_999_999);
        verify(tradeRepo).findByBacktestRunIdOrderByExecutedAtAsc(1L, PageRequest.of(0, 10_000));
        backtest.getTrades(2L, 1, 50);
        verify(tradeRepo).findByBacktestRunIdOrderByExecutedAtAsc(2L, PageRequest.of(1, 50));
        backtest.getTrades(3L, 0, 0);
        verify(tradeRepo).findByBacktestRunIdOrderByExecutedAtAsc(3L, PageRequest.of(0, 1));
    }

    @Test
    @DisplayName("(2) compare — ID 101개·빈 목록은 거부, 정상 2개는 통과")
    void compareLimit() {
        assertThatThrownBy(() -> backtest.compare(ids(101)))
                .isInstanceOf(IllegalArgumentException.class).hasMessage("비교 대상 ID는 1~100개 사이여야 합니다.");
        assertThatThrownBy(() -> backtest.compare(List.of())).isInstanceOf(IllegalArgumentException.class);
        assertThatCode(() -> backtest.compare(ids(2))).doesNotThrowAnyException();
        verify(backtestService).compareBacktests(ids(2));
    }

    @Test
    @DisplayName("(3) bulkDeleteBacktests — ID 101개·빈 목록·null 은 거부되고 삭제는 호출되지 않는다")
    void bulkDeleteLimit() {
        BulkDeleteRequest over = new BulkDeleteRequest();
        over.setIds(ids(101));
        BulkDeleteRequest empty = new BulkDeleteRequest();
        empty.setIds(List.of());
        assertThatThrownBy(() -> backtest.bulkDeleteBacktests(over))
                .isInstanceOf(IllegalArgumentException.class).hasMessage("일괄 삭제 대상 ID는 1~100개 사이여야 합니다.");
        assertThatThrownBy(() -> backtest.bulkDeleteBacktests(empty)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> backtest.bulkDeleteBacktests(null)).isInstanceOf(IllegalArgumentException.class);
        verify(backtestService, never()).bulkDeleteBacktests(any());
    }

    private static DataCollectRequest single(LocalDate s, LocalDate e) {
        DataCollectRequest r = new DataCollectRequest();
        r.setCoinPair("KRW-BTC");
        r.setTimeframe("H1");
        r.setStartDate(s);
        r.setEndDate(e);
        return r;
    }

    private static DataBatchCollectRequest batch(LocalDate s, LocalDate e) {
        DataBatchCollectRequest r = new DataBatchCollectRequest();
        r.setCoinPairs(List.of("KRW-BTC", "KRW-ETH"));
        r.setTimeframe("H1");
        r.setStartDate(s);
        r.setEndDate(e);
        return r;
    }

    @Test
    @DisplayName("(4-a) collectData — 시작일>종료일·3661일·누락은 거부되고 수집이 호출되지 않는다")
    void collectDataRejectsBadRange() {
        LocalDate d = LocalDate.of(2025, 1, 1);
        assertThatThrownBy(() -> data.collectData(single(d.plusDays(1), d)))
                .isInstanceOf(IllegalArgumentException.class).hasMessage("수집 시작일은 종료일보다 늦을 수 없습니다.");
        assertThatThrownBy(() -> data.collectData(single(d, d.plusDays(3661))))
                .isInstanceOf(IllegalArgumentException.class).hasMessage("수집 기간은 최대 3660일을 초과할 수 없습니다.");
        assertThatThrownBy(() -> data.collectData(single(null, d)))
                .isInstanceOf(IllegalArgumentException.class).hasMessage("수집 시작일과 종료일이 모두 필요합니다.");
        verifyNoInteractions(collection);
    }

    @Test
    @DisplayName("(4-b) 정상 30일 범위는 collectData·collectBatch 모두 수집 서비스를 호출하고, 배치 역전 기간은 거부된다")
    void collectNormalRangeCallsService() {
        LocalDate s = LocalDate.of(2025, 1, 1);
        LocalDate e = s.plusDays(30);
        data.collectData(single(s, e));
        verify(collection).collectCandles("KRW-BTC", "H1", s, e);
        data.collectBatch(batch(s, e));
        verify(collection).collectBatch(List.of("KRW-BTC", "KRW-ETH"), "H1", s, e);
        assertThatThrownBy(() -> data.collectBatch(batch(e, s))).isInstanceOf(IllegalArgumentException.class);
        assertThatCode(() -> data.collectData(single(s, s.plusDays(3660)))).doesNotThrowAnyException();
    }

    @Test
    @DisplayName("(5) CSV q — =,+,@,-,탭 시작 수식 문자열은 앞에 작은따옴표가 붙어 무력화된다")
    void csvFormulaNeutralized() {
        assertThat(CsvExportService.q("=CMD|' /C calc'!A0")).isEqualTo("'=CMD|' /C calc'!A0");
        assertThat(CsvExportService.q("+SUM(1,2)")).isEqualTo("\"'+SUM(1,2)\"");
        assertThat(CsvExportService.q("@SUM(A1)")).isEqualTo("'@SUM(A1)");
        assertThat(CsvExportService.q("-SUM(A1)")).isEqualTo("'-SUM(A1)");
        assertThat(CsvExportService.q("\t=1+1")).isEqualTo("'\t=1+1");
        assertThat(CsvExportService.q("+1+1")).isEqualTo("'+1+1");
    }

    @Test
    @DisplayName("(6) CSV q — 순수 부호 숫자·일반 문자열은 보존되고 쉼표·따옴표는 RFC 4180 으로 이스케이프된다")
    void csvPlainValuesPreserved() {
        assertThat(CsvExportService.q("-123.45")).isEqualTo("-123.45");
        assertThat(CsvExportService.q("+0.5")).isEqualTo("+0.5");
        assertThat(CsvExportService.q("-7")).isEqualTo("-7");
        assertThat(CsvExportService.q("골든크로스 진입")).isEqualTo("골든크로스 진입");
        assertThat(CsvExportService.q("TREND")).isEqualTo("TREND");
        assertThat(CsvExportService.q("a,b")).isEqualTo("\"a,b\"");
        assertThat(CsvExportService.q("say \"hi\"")).isEqualTo("\"say \"\"hi\"\"\"");
        assertThat(CsvExportService.q(null)).isEmpty();
    }

    private static CsvExportService csvService(com.cryptoautotrader.api.repository.BacktestTradeRepository trades,
                                               com.cryptoautotrader.api.repository.StrategyLogRepository logs) {
        return new CsvExportService(mock(com.cryptoautotrader.api.repository.BacktestRunRepository.class),
                mock(com.cryptoautotrader.api.repository.BacktestMetricsRepository.class), trades,
                mock(com.cryptoautotrader.api.repository.PositionRepository.class),
                mock(com.cryptoautotrader.api.repository.OrderRepository.class),
                mock(com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository.class),
                mock(com.cryptoautotrader.api.repository.paper.PaperPositionRepository.class),
                mock(com.cryptoautotrader.api.repository.LiveTradingSessionRepository.class), logs);
    }

    @Test
    @DisplayName("(7) exportBacktestTrades(null) 은 최근 50,000건(executedAt 내림차순) 페이지만 조회하고 무제한 findAll(Sort)은 호출하지 않는다")
    void unfilteredTradesExportCapped() {
        var trades = mock(BacktestTradeRepository.class);
        org.mockito.Mockito.when(trades.findAll(any(org.springframework.data.domain.Pageable.class)))
                .thenReturn(org.springframework.data.domain.Page.empty());
        csvService(trades, mock(com.cryptoautotrader.api.repository.StrategyLogRepository.class)).exportBacktestTrades(null);
        verify(trades).findAll(PageRequest.of(0, 50_000,
                org.springframework.data.domain.Sort.by(org.springframework.data.domain.Sort.Direction.DESC, "executedAt")));
        verify(trades, never()).findAll(any(org.springframework.data.domain.Sort.class));
        assertThat(CsvExportService.MAX_UNFILTERED_EXPORT_ROWS).isEqualTo(50_000);
    }

    @Test
    @DisplayName("(8) exportStrategyLogs(null, null) 은 최근 50,000건(createdAt 내림차순) 페이지만 조회하고 무제한 findAll(Sort)은 호출하지 않는다")
    void unfilteredStrategyLogExportCapped() {
        var logs = mock(com.cryptoautotrader.api.repository.StrategyLogRepository.class);
        org.mockito.Mockito.when(logs.findAll(any(org.springframework.data.domain.Pageable.class)))
                .thenReturn(org.springframework.data.domain.Page.empty());
        csvService(mock(BacktestTradeRepository.class), logs).exportStrategyLogs(null, null);
        verify(logs).findAll(PageRequest.of(0, 50_000,
                org.springframework.data.domain.Sort.by(org.springframework.data.domain.Sort.Direction.DESC, "createdAt")));
        verify(logs, never()).findAll(any(org.springframework.data.domain.Sort.class));
    }

    @Test
    @DisplayName("타입만 지정한 전략 로그 내보내기는 최근 50,000건 페이지만 조회하고 무제한 조회를 호출하지 않는다")
    void typeOnlyStrategyLogExportCapped() {
        var logs = mock(com.cryptoautotrader.api.repository.StrategyLogRepository.class);
        PageRequest page = PageRequest.of(0, 50_000);
        org.mockito.Mockito.when(logs.findAllBySessionTypeOrderByCreatedAtDesc("PAPER", page))
                .thenReturn(org.springframework.data.domain.Page.empty());

        csvService(mock(BacktestTradeRepository.class), logs).exportStrategyLogs("PAPER", null);

        verify(logs).findAllBySessionTypeOrderByCreatedAtDesc("PAPER", page);
        verify(logs, never()).findAllBySessionTypeOrderByCreatedAtDesc("PAPER");
    }

    private static CsvExportService csvServiceFull(BacktestTradeRepository trades,
                                                   com.cryptoautotrader.api.repository.PositionRepository positions,
                                                   com.cryptoautotrader.api.repository.OrderRepository orders,
                                                   com.cryptoautotrader.api.repository.paper.PaperPositionRepository paperPositions,
                                                   com.cryptoautotrader.api.repository.StrategyLogRepository logs) {
        return new CsvExportService(mock(com.cryptoautotrader.api.repository.BacktestRunRepository.class),
                mock(com.cryptoautotrader.api.repository.BacktestMetricsRepository.class), trades, positions, orders,
                mock(com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository.class),
                paperPositions,
                mock(com.cryptoautotrader.api.repository.LiveTradingSessionRepository.class), logs);
    }

    private static org.springframework.data.domain.Sort desc(String field) {
        return org.springframework.data.domain.Sort.by(org.springframework.data.domain.Sort.Direction.DESC, field);
    }

    @Test
    @DisplayName("(9-a) exportLiveTradingPositions(null) 은 최근 50,000건(openedAt 내림차순) 페이지만 조회하고 무제한 findAll(Sort)은 호출하지 않는다")
    void unfilteredLivePositionsExportCapped() {
        var positions = mock(com.cryptoautotrader.api.repository.PositionRepository.class);
        org.mockito.Mockito.when(positions.findAll(any(org.springframework.data.domain.Pageable.class)))
                .thenReturn(org.springframework.data.domain.Page.empty());
        csvServiceFull(mock(BacktestTradeRepository.class), positions,
                mock(com.cryptoautotrader.api.repository.OrderRepository.class),
                mock(com.cryptoautotrader.api.repository.paper.PaperPositionRepository.class),
                mock(com.cryptoautotrader.api.repository.StrategyLogRepository.class)).exportLiveTradingPositions(null);
        verify(positions).findAll(PageRequest.of(0, 50_000, desc("openedAt")));
        verify(positions, never()).findAll(any(org.springframework.data.domain.Sort.class));
    }

    @Test
    @DisplayName("(9-b) exportLiveTradingOrders(null, null, null) 은 최근 50,000건(createdAt 내림차순) 페이지만 조회하고 무제한 findAll(Sort)은 호출하지 않는다")
    void unfilteredLiveOrdersExportCapped() {
        var orders = mock(com.cryptoautotrader.api.repository.OrderRepository.class);
        org.mockito.Mockito.when(orders.findAll(any(org.springframework.data.domain.Pageable.class)))
                .thenReturn(org.springframework.data.domain.Page.empty());
        csvServiceFull(mock(BacktestTradeRepository.class),
                mock(com.cryptoautotrader.api.repository.PositionRepository.class), orders,
                mock(com.cryptoautotrader.api.repository.paper.PaperPositionRepository.class),
                mock(com.cryptoautotrader.api.repository.StrategyLogRepository.class)).exportLiveTradingOrders(null, null, null);
        verify(orders).findAll(PageRequest.of(0, 50_000, desc("createdAt")));
        verify(orders, never()).findAll(any(org.springframework.data.domain.Sort.class));
    }

    @Test
    @DisplayName("(9-c) exportPaperTradingPositions() 는 최근 50,000건(openedAt 내림차순) 페이지만 조회하고 무제한 findAll(Sort)은 호출하지 않는다")
    void unfilteredPaperPositionsExportCapped() {
        var paper = mock(com.cryptoautotrader.api.repository.paper.PaperPositionRepository.class);
        org.mockito.Mockito.when(paper.findAll(any(org.springframework.data.domain.Pageable.class)))
                .thenReturn(org.springframework.data.domain.Page.empty());
        csvServiceFull(mock(BacktestTradeRepository.class),
                mock(com.cryptoautotrader.api.repository.PositionRepository.class),
                mock(com.cryptoautotrader.api.repository.OrderRepository.class), paper,
                mock(com.cryptoautotrader.api.repository.StrategyLogRepository.class)).exportPaperTradingPositions();
        verify(paper).findAll(PageRequest.of(0, 50_000, desc("openedAt")));
        verify(paper, never()).findAll(any(org.springframework.data.domain.Sort.class));
    }

    @Test
    @DisplayName("(9-d) 필터 지정 export 는 기존 단건/필터 리포지토리 메서드를 그대로 호출하고 페이지 조회를 쓰지 않는다")
    void filteredExportsUnchanged() {
        var trades = mock(BacktestTradeRepository.class);
        var logs = mock(com.cryptoautotrader.api.repository.StrategyLogRepository.class);
        CsvExportService svc = csvServiceFull(trades,
                mock(com.cryptoautotrader.api.repository.PositionRepository.class),
                mock(com.cryptoautotrader.api.repository.OrderRepository.class),
                mock(com.cryptoautotrader.api.repository.paper.PaperPositionRepository.class), logs);
        svc.exportBacktestTrades(1L);
        svc.exportStrategyLogs("PAPER", 10L);
        verify(trades).findByBacktestRunIdOrderByExecutedAtAsc(1L);
        verify(trades, never()).findAll(any(org.springframework.data.domain.Pageable.class));
        verify(logs).findAllBySessionTypeAndSessionIdOrderByCreatedAtDesc("PAPER", 10L);
        verify(logs, never()).findAll(any(org.springframework.data.domain.Pageable.class));
    }
}
