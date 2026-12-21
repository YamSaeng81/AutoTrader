package com.cryptoautotrader.exchange.upbit;

import java.time.Instant;

/**
 * 업비트 공개 시세 REST(캔들·ticker·호가·마켓 목록)가 마지막으로 200 응답을 준 시각 (2026-12-21).
 *
 * <p>{@code UpbitRestClient} 인스턴스가 여러 개(설정 빈·수집기·컨트롤러)라 프로세스 전체 공용 값으로 둔다.
 * 거래소 상태 점검({@code ExchangeHealthMonitor})이 자기 요청만 연속 실패했을 때, 같은 시각 다른 시세 경로가
 * 살아 있는지 교차 확인하는 데만 쓴다. 상태 점검 자신의 요청은 이 값을 갱신하지 않는다(독립 근거).</p>
 */
public final class UpbitQuotationLiveness {
    private static volatile long lastSuccessEpochMs = 0L;

    private UpbitQuotationLiveness() {}

    public static void markSuccess() {
        lastSuccessEpochMs = System.currentTimeMillis();
    }

    /** 성공 기록이 없으면 {@code null}. */
    public static Instant lastSuccessAt() {
        long v = lastSuccessEpochMs;
        return v == 0L ? null : Instant.ofEpochMilli(v);
    }
}
