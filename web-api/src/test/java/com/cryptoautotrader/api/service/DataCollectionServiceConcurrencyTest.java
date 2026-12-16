package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.CoinCollectResult;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

/**
 * {@link DataCollectionService} 동일 마켓·타임프레임 동시 수동 수집 중복 실행 방지 테스트.
 * {@code fetchAndSave} 또는 {@code fetchRangeAndSave}를 오버라이드해 외부 네트워크 호출은 0건이다.
 */
class DataCollectionServiceConcurrencyTest {

    private static final LocalDate FROM = LocalDate.of(2025, 1, 1);
    private static final LocalDate TO = LocalDate.of(2025, 1, 2);

    private final ExecutorService pool = Executors.newFixedThreadPool(4);
    private final TelegramNotificationService telegram = mock(TelegramNotificationService.class);

    /** 키별 호출 수를 세고, 지정 키는 래치가 풀릴 때까지 대기하는 테스트용 서비스. */
    static class StubService extends DataCollectionService {
        final Map<String, AtomicInteger> calls = new ConcurrentHashMap<>();
        final Map<String, CountDownLatch> started = new ConcurrentHashMap<>();
        final Map<String, CountDownLatch> release = new ConcurrentHashMap<>();
        volatile String failKey;

        StubService(TelegramNotificationService telegram) {
            super(mock(CandleDataRepository.class), telegram);
        }

        @Override
        protected int fetchAndSave(String coinPair, String timeframe, LocalDate s, LocalDate e) {
            String key = coinPair + ":" + timeframe;
            calls.computeIfAbsent(key, k -> new AtomicInteger()).incrementAndGet();
            CountDownLatch st = started.get(key);
            if (st != null) st.countDown();
            CountDownLatch rel = release.get(key);
            if (rel != null) {
                try {
                    rel.await(5, TimeUnit.SECONDS);
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                }
            }
            if (key.equals(failKey)) throw new RuntimeException("모의 수집 실패");
            return 7;
        }

        int count(String key) {
            AtomicInteger n = calls.get(key);
            return n == null ? 0 : n.get();
        }

        /** 해당 키 수집을 다른 스레드에서 시작해 fetchAndSave 진입까지 기다린다. */
        Future<?> startBlocking(ExecutorService pool, String coin, String tf) throws InterruptedException {
            String key = coin + ":" + tf;
            started.put(key, new CountDownLatch(1));
            release.put(key, new CountDownLatch(1));
            Future<?> f = pool.submit(() -> collectCandles(coin, tf, FROM, TO));
            assertThat(started.get(key).await(5, TimeUnit.SECONDS)).isTrue();
            return f;
        }
    }

    @AfterEach
    void tearDown() {
        pool.shutdownNow();
    }

    @Test
    @DisplayName("(1) 동일 (KRW-BTC, H1) 수집 진행 중 두 번째 요청은 차단되어 fetchAndSave 가 1회만 호출된다")
    void duplicateBlocked() throws Exception {
        StubService svc = new StubService(telegram);
        Future<?> first = svc.startBlocking(pool, "KRW-BTC", "H1");
        assertThat(svc.isCollecting("KRW-BTC", "H1")).isTrue();

        svc.collectCandles("KRW-BTC", "H1", FROM, TO);   // 중복 — 경고만 남기고 즉시 반환

        svc.release.get("KRW-BTC:H1").countDown();
        first.get(5, TimeUnit.SECONDS);
        assertThat(svc.count("KRW-BTC:H1")).isEqualTo(1);
        assertThat(svc.isCollecting("KRW-BTC", "H1")).isFalse();
    }

    @Test
    @DisplayName("(2) 다른 코인·다른 타임프레임은 동시에 정상 실행된다")
    void differentKeysRunConcurrently() throws Exception {
        StubService svc = new StubService(telegram);
        Future<?> btc = svc.startBlocking(pool, "KRW-BTC", "H1");

        svc.collectCandles("KRW-ETH", "H1", FROM, TO);
        svc.collectCandles("KRW-BTC", "M15", FROM, TO);

        assertThat(svc.count("KRW-ETH:H1")).isEqualTo(1);
        assertThat(svc.count("KRW-BTC:M15")).isEqualTo(1);
        assertThat(svc.isCollecting("KRW-BTC", "H1")).isTrue();
        svc.release.get("KRW-BTC:H1").countDown();
        btc.get(5, TimeUnit.SECONDS);
    }

    @Test
    @DisplayName("(3) fetchAndSave 예외 후에도 키가 해제되어 다음 재요청이 정상 실행된다")
    void keyReleasedAfterFailure() {
        StubService svc = new StubService(telegram);
        svc.failKey = "KRW-BTC:H1";
        svc.collectCandles("KRW-BTC", "H1", FROM, TO);
        assertThat(svc.isCollecting("KRW-BTC", "H1")).isFalse();

        svc.failKey = null;
        svc.collectCandles("KRW-BTC", "H1", FROM, TO);
        assertThat(svc.count("KRW-BTC:H1")).isEqualTo(2);
    }

    @Test
    @DisplayName("(4) collectBatch 는 진행 중 코인을 3초 재시도 없이 즉시 실패로 기록하고 다른 코인은 정상 수집한다")
    @SuppressWarnings("unchecked")
    void batchSkipsInFlightWithoutRetry() throws Exception {
        StubService svc = new StubService(telegram);
        Future<?> btc = svc.startBlocking(pool, "KRW-BTC", "H1");

        long t0 = System.currentTimeMillis();
        svc.collectBatch(List.of("KRW-BTC", "KRW-ETH"), "H1", FROM, TO);
        long elapsed = System.currentTimeMillis() - t0;

        ArgumentCaptor<List<CoinCollectResult>> captor = ArgumentCaptor.forClass(List.class);
        verify(telegram).notifyDataCollectionCompleted(eq("H1"), eq(FROM), eq(TO), captor.capture(), anyLong());
        List<CoinCollectResult> results = captor.getValue();
        assertThat(results).hasSize(2);
        assertThat(results.get(0).isSuccess()).isFalse();
        assertThat(results.get(0).getErrorMessage()).contains("이미 수집 진행 중: KRW-BTC:H1");
        assertThat(results.get(1).isSuccess()).isTrue();
        assertThat(results.get(1).getCandleCount()).isEqualTo(7);
        // 코인 간 2초 딜레이만 있고 3초 재시도 대기는 없다
        assertThat(elapsed).isLessThan(4_500L);
        assertThat(svc.count("KRW-BTC:H1")).isEqualTo(1);

        svc.release.get("KRW-BTC:H1").countDown();
        btc.get(5, TimeUnit.SECONDS);
    }

    /** 실제 조회 대신 요청 구간을 기록하고 구간별로 서로 다른 저장 건수를 반환한다. */
    static class RangeStubService extends DataCollectionService {
        record Range(String coinPair, String timeframe, Instant from, Instant to) {}

        final List<Range> ranges = new ArrayList<>();

        RangeStubService(TelegramNotificationService telegram) {
            super(mock(CandleDataRepository.class), telegram);
        }

        @Override
        protected int fetchRangeAndSave(String coinPair, String timeframe, Instant from, Instant to) {
            ranges.add(new Range(coinPair, timeframe, from, to));
            return ranges.size() * 7;
        }
    }

    @Test
    @DisplayName("75일 요청은 KST 기준 30일·30일·15일의 연속 구간으로 수집하고 저장 건수를 합산한다")
    void longRangeIsSplitIntoContinuousThirtyDayWindows() {
        RangeStubService svc = new RangeStubService(telegram);

        int total = svc.fetchAndSave("KRW-BTC", "H1", FROM, LocalDate.of(2025, 3, 17));

        assertThat(svc.ranges).containsExactly(
                new RangeStubService.Range("KRW-BTC", "H1",
                        Instant.parse("2024-12-31T15:00:00Z"), Instant.parse("2025-01-30T15:00:00Z")),
                new RangeStubService.Range("KRW-BTC", "H1",
                        Instant.parse("2025-01-30T15:00:00Z"), Instant.parse("2025-03-01T15:00:00Z")),
                new RangeStubService.Range("KRW-BTC", "H1",
                        Instant.parse("2025-03-01T15:00:00Z"), Instant.parse("2025-03-16T15:00:00Z")));
        assertThat(total).isEqualTo(7 + 14 + 21);
    }

    @Test
    @DisplayName("20일 요청은 KST 기준 한 구간만 수집한다")
    void shortRangeUsesSingleWindow() {
        RangeStubService svc = new RangeStubService(telegram);

        int total = svc.fetchAndSave("KRW-ETH", "M15", FROM, FROM.plusDays(20));

        assertThat(svc.ranges).containsExactly(new RangeStubService.Range("KRW-ETH", "M15",
                Instant.parse("2024-12-31T15:00:00Z"), Instant.parse("2025-01-20T15:00:00Z")));
        assertThat(total).isEqualTo(7);
    }

    @Test
    @DisplayName("동일 날짜 요청도 시작과 끝이 같은 KST 구간으로 한 번 수집한다")
    void sameDateUsesSingleZeroLengthWindow() {
        RangeStubService svc = new RangeStubService(telegram);

        int total = svc.fetchAndSave("KRW-BTC", "H1", FROM, FROM);

        Instant boundary = Instant.parse("2024-12-31T15:00:00Z");
        assertThat(svc.ranges).containsExactly(
                new RangeStubService.Range("KRW-BTC", "H1", boundary, boundary));
        assertThat(total).isEqualTo(7);
    }
}
