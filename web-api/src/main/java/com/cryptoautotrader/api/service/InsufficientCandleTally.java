package com.cryptoautotrader.api.service;

import com.cryptoautotrader.strategy.Candle;

import java.util.ArrayList;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;

/**
 * <b>캔들부족 진단 내역</b> (2026-12-03 독립 후보, claude-postlaunch-20261203 §2) — DYNAMIC 스캔 루프의 기존 {@code 캔들부족} 칸은
 * 그대로 두고, 같은 회차에 <b>이미 계산한</b> 두 목록(캔들 조회 결과 · 최신성 검사 뒤 목록)만으로 원인을 나눈다.
 * 새 조회·재수집·최신성 재판정·전략 평가를 하지 않는다. 신호·차단·예약 흐름에 관여하지 않는 기록 전용이다.
 *
 * <pre>
 * 분류(서로 배타 — 한 코인은 한 회차에 하나로만 센다. 세 칸의 합 = 기존 캔들부족)
 *   HISTORY_SHORT  이력 부족      조회 목록이 있고 최신성·결측 검사도 통과했다(검사기 없음 포함). 봉 수 &lt; 전략 요구
 *   INPUT_BLOCKED  입력 차단      조회 목록은 있었으나 최신성·결측 검사({@link CandleFreshnessGuard#filter})가 빈 목록을 돌려줬다
 *   UNKNOWN        원인 미확인    조회 목록부터 비었다 — 캐시 미적재·조회 실패·REST 클라이언트 없음을 이 회차 값으로는 구분할 수 없다
 * </pre>
 *
 * <p>한계: INPUT_BLOCKED 의 세부(최신 완료 봉 없음 / 결측 초과)는 검사기가 <b>판정 불가가 시작될 때</b> 남긴 기록
 * ({@link CandleFreshnessGuard#staleKeys})을 그대로 붙인다 — 현재 회차의 재판정이 아니다. 그 기록은 코인:주기 단위라 LIVE 와 공유되며,
 * 그 사이 회복·재시작이 있었으면 '기록 없음' 으로 남는다. HISTORY_SHORT 는 정의상 '검사 통과 뒤 봉 수 미달' 이지 상장 기간 부족의 단정이 아니다.</p>
 */
final class InsufficientCandleTally {

    enum Cause {
        HISTORY_SHORT("이력부족"), INPUT_BLOCKED("입력차단"), UNKNOWN("원인미확인");

        final String label;

        Cause(String label) {
            this.label = label;
        }
    }

    /**
     * @param fetched 이번 회차의 캔들 조회 결과(최신성 검사 전)
     * @param usable  같은 목록에 최신성 검사를 적용한 결과(검사기가 없으면 {@code fetched} 그대로)
     */
    static Cause classify(List<Candle> fetched, List<Candle> usable) {
        if (fetched == null || fetched.isEmpty()) return Cause.UNKNOWN;
        if (usable == null || usable.isEmpty()) return Cause.INPUT_BLOCKED;
        return Cause.HISTORY_SHORT;
    }

    private final Map<Cause, Integer> counts = new EnumMap<>(Cause.class);
    private final List<String> details = new ArrayList<>();

    void add(String coinPair, Cause cause, int fetchedSize, int usableSize, int required, String guardRecord) {
        counts.merge(cause, 1, Integer::sum);
        StringBuilder d = new StringBuilder(coinPair).append('=').append(cause.label)
                .append("(조회").append(fetchedSize).append("/사용").append(usableSize).append("/요구").append(required);
        if (cause == Cause.INPUT_BLOCKED) {
            d.append(", 판정불가 시작기록: ").append(guardRecord == null ? "기록 없음" : guardRecord);
        }
        details.add(d.append(')').toString());
    }

    int total() {
        return counts.values().stream().mapToInt(Integer::intValue).sum();
    }

    int count(Cause c) {
        return counts.getOrDefault(c, 0);
    }

    /** 로그 본문 — "이력부족=a 입력차단=b 원인미확인=c (합 n = 캔들부족) | 코인별 …". */
    String describe() {
        return String.format("이력부족=%d 입력차단=%d 원인미확인=%d (합 %d = 캔들부족) | %s",
                count(Cause.HISTORY_SHORT), count(Cause.INPUT_BLOCKED), count(Cause.UNKNOWN), total(), String.join("; ", details));
    }
}
