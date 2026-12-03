package com.cryptoautotrader.api.service;

import java.util.List;
import java.util.Map;

/**
 * 신규 실자금 세션 생성에서 <b>서버가 채우는 전략 입력 키</b>를 거절한다 (2026-12-03 최소안A).
 *
 * <p>대상 키: {@code bidVolume}·{@code askVolume}(호가 스냅샷), {@code coinPair}·{@code timeframe}·{@code sessionStartedAt}(세션 문맥).
 * 이 키들은 엔진이 평가 때 채운다. 생성 요청에 들어오면 DYNAMIC 에서는 세션 내내 고정 '실호가'·문맥값이 되고, LIVE 에서는 호가 조회 실패 때
 * 저장 고정값이 남는다(근거 0a6fbedd).</p>
 *
 * <ul>
 *   <li>최상위 {@code strategyParams} 에 키가 <b>있으면</b> 값(null·0·문자열 포함)과 무관하게 거절한다. 조용히 지우지 않는다.</li>
 *   <li>LIVE {@code createSession} 과 DYNAMIC {@code createSession}(REAL) 이 같은 함수를 계좌 동기화·배정·거래소 조회·저장보다 먼저 부른다.</li>
 *   <li>PAPER·백테스트·기존 세션 시작/평가·저장값·지문은 바꾸지 않는다. 전역 허용 목록이 아니다 — 다른 키는 보지 않는다.</li>
 *   <li>오류에는 거절한 키 이름(고정 순서)과 고정 사유만 넣는다. 값은 넣지 않는다.</li>
 * </ul>
 */
public final class ReservedStrategyInputs {

    /** 고정 순서 — 오류 문구도 이 순서로 적는다. */
    public static final List<String> KEYS = List.of("bidVolume", "askVolume", "coinPair", "timeframe", "sessionStartedAt");

    private ReservedStrategyInputs() {
    }

    /**
     * @param engine 오류 문구의 경로 이름(예: "LIVE", "DYNAMIC REAL")
     * @throws IllegalArgumentException 최상위에 대상 키가 하나라도 있을 때
     */
    public static void rejectOnRealCreate(Map<String, Object> strategyParams, String engine) {
        if (strategyParams == null || strategyParams.isEmpty()) {
            return;
        }
        List<String> found = KEYS.stream().filter(strategyParams::containsKey).toList();
        if (!found.isEmpty()) {
            throw new IllegalArgumentException("strategyParams 에 서버가 채우는 입력 키를 넣을 수 없다: " + found
                    + ". " + engine + " 실자금 세션을 만들지 않았다");
        }
    }
}
