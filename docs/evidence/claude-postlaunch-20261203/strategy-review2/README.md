# §3 전략 정리 2차 — 호가 입력 불일치와 BREAKOUT_ICHIMOKU 중복 주장

기점은 제품 `b2da889c`와 [1차 목록 31개](../../strategy-review-20261201/README.md#2-전체-목록과-1차-판정-31개)다. 이번에 추가한 것은 **시험 파일 1개**뿐이다. 브랜치는 `claude/strategy-review2-20261203`, 커밋은 **`ed0e30f4`**이며 [차분](tests-vs-b2da889c.diff)을 함께 둔다. 전략 코드·프리셋·준비도·enum·실행 가능 목록과 #203/#94 설정은 바꾸지 않았다. 운영 DB는 읽지 않았다. 그래서 아래 어느 전략도 '미사용'이라고 판정하지 않는다.

이미 b2에 포함된 두 보완(복합 GRID 투표 성분, STRICT 신규 REAL 생성 차단)은 이번 미해결 목록에 넣지 않는다.

## 판정 요약

| 대상 | 판정 | 핵심 근거 | 미확정 / 실제 사용 확인 |
|---|---|---|---|
| ORDERBOOK_IMBALANCE — DYNAMIC·PAPER·백테스트 | **신규 운용 제외 후보**(실자금 신규 선택). PAPER·백테스트는 '캔들 근사' 표시를 붙여 관찰 | 같은 이름으로 늘 캔들 근사 규칙만 돈다. 실호가 규칙과 판정 규칙 자체가 다르다(반례 1·2) | 현재 세션 사용 여부(조회 Q1~Q3) |
| ORDERBOOK_IMBALANCE — LIVE 단독 | **신규 운용 제외 후보**(구조). 이름 문제가 아니다 | 실호가는 평가 시점의 순간값이고 기록이 남지 않는다. 그래서 백테스트·리플레이로 같은 판정을 재현할 수 없다. 조회에 실패하면 같은 세션 안에서 캔들 근사로 조용히 바뀐다(WARN 한 줄) | 실제 세션에서 두 경로가 섞인 비율(조회 Q4) |
| COMPOSITE_ETH | **신규 운용 제외 후보**. 폐기 후보 여부는 사용 확인 뒤 12-14에 결정 | 호가 성분(0.3)은 **모든 엔진에서** 캔들 근사다. LIVE 주입 조건이 전략명 `ORDERBOOK_IMBALANCE`에만 걸려 있다. 성분은 params를 그대로 받으므로, 세션 `strategy_params`에 bid/ask 키가 있으면 고정값 실호가 모드로 바뀐다(반례 3) | 서버가 `strategy_params` 키를 거르는 허용 목록을 코드 검색에서 찾지 못했다(**미확정**, 생성 DTO 검증 직접 확인 필요). 사용 여부(Q1~Q3) |
| COMPOSITE_BREAKOUT_ICHIMOKU | **BLOCKED 유지 + 폐기 후보 유지. 근거는 '동일'에서 '근사 중복·유지 비용'으로 바꾼다** | '동일 결과' 주장의 반례를 고정했다(반례 4). 넓은 합성 격자에서는 비HOLD 4,123건 중 62건(약 1.5%)을 일목이 HOLD로 바꿨다. 완만한 격자에서는 91건 중 0건이었다. 준비도 사유의 'ADX(14)<20'도 실제 코드(동적 임계 15~25)와 다르다. 최소 봉 수도 50과 78로 다르다 | 과거·현재 세션 키 사용(Q1~Q3). 퇴역할 때 과거 표시 호환 |

## 1. 호가 입력이 엔진마다 어떻게 다른가 — 직접 경로(b2da889c)

| 엔진·경로 | params 시드 | 호가 주입 | 결과 |
|---|---|---|---|
| LIVE `LiveTradingService:1181-1205` | 세션 `strategy_params` 복사 | `"ORDERBOOK_IMBALANCE".equals(strategyType)`일 때만 `upbitRestClient.getOrderbook` → `total_bid_size/total_ask_size` | 단독 세션만 실호가. 예외·빈 응답이면 WARN 뒤 **같은 세션에서 근사**로 평가한다. COMPOSITE_ETH는 전략명이 달라 주입되지 않는다 |
| DYNAMIC `DynamicTradingService:1159` | `evalParams.putAll(strategyParams)` | 없음 | 항상 근사(실자금·PAPER 모드 공통) |
| PAPER `PaperTradingService:958` | `params.putAll(strategyParams)` | 없음 | 항상 근사 |
| 백테스트 `BacktestService:877`(통일 주석)·`CompositePresets:127-139` | 요청 params | 없음 | 항상 근사. 프리셋 주석이 이미 'COMPOSITE_ETH 호가 성분은 운영에서도 캔들 근사'라고 적고 있다 |
| 전략 `OrderbookImbalanceStrategy:58-80` | — | `bidVolume`·`askVolume`이 둘 다 Number일 때만 실호가 규칙 | 실호가 규칙은 임계만 본다. 근사 규칙은 Tick-rule 분해에 일관성 할인·가속 필터까지 쓴다. **같은 이름 아래 판정 규칙이 두 개**다 |

준비도 표(`StrategyLiveStatusRegistry:92-94, 109-111`)에서 두 전략은 모두 EXPERIMENTAL이다. LIVE·DYNAMIC 생성 관문(`LiveTradingService:409-415`, `DynamicTradingService:538-545`)은 BLOCKED·DEPRECATED만 거절한다. 그래서 두 전략 모두 지금 실자금 신규 생성이 막혀 있지 않다(코드 기준이며, 실제 생성 이력은 확인하지 않았다).

**명칭 문제인가, 구조 문제인가.** DYNAMIC·PAPER·백테스트·COMPOSITE_ETH는 이름과 설명(호가)이 실제 입력(캔들)과 다르다. 이름·표시만 고치면 정직해지지만, 그것은 실호가 전략이 아니라 '캔들 근사 압력' 전략이 된다. LIVE 단독은 실호가를 쓰지만 기록·재현 경로가 없고, 조회 실패 때 규칙이 바뀐다. 이 부분은 검증 불가인 구조 문제다. 따라서 실전 신규 선택 제한이 필요한 쪽으로 판정한다. 보완 선택지는 아래 '다음 결정점'에 둔다.

## 2. BREAKOUT_ICHIMOKU 중복 주장 — 기존 사유·프리셋·결합

- 프리셋(`CompositePresets:160-164`)은 `IchimokuFilteredStrategy("…ICHIMOKU", breakoutCore("COMPOSITE_BREAKOUT_ICHIMOKU_RSI"))`다. BREAKOUT은 `breakoutCore("COMPOSITE_BREAKOUT")`다. 코어 구성(ATR 0.5·VolumeDelta 0.3·MACD 0.2, EMA·ADX 필터, RSI veto)은 같고 이름만 다르다. `CompositeStrategy.evaluate`는 이름을 쓰지 않는다.
- 일목 래퍼는 비HOLD 신호를 HOLD로만 바꾼다. 쓰는 필터는 구름 내부, Chikou(26봉 전 종가), Tenkan/Kijun 세 가지다. 이 조건들은 ADX(추세 강도)와 다른 축이어서 ADX를 통과한 신호도 막을 수 있다. 시험에서도 '그 밖의 차이 0'(HOLD 이외로 바꾸는 경우 없음)이 확인됐다.
- 기존 BLOCKED 사유는 'ADX(14)<20 선차단'이다. 그러나 실제 ADX 임계는 params에 `adxThreshold`가 없으면 60봉 분포 30백분위를 15~25로 자른 동적 값이다(`CompositeStrategy:171-199`). 최소 봉 수도 BREAKOUT 50, ICHIMOKU 78로 달라서, 엔진의 '캔들부족' 건너뛰기 경계가 서로 다르다.

## 3. 직접 반례 — [시험](tests-vs-b2da889c.diff) `StrategyReview2CounterexampleTest` 7/7

| # | 시험 | 결과(합성 입력) |
|---|---|---|
| 1 | `orderbook_sameCandles_differentDecisionSource` | 종가가 저가에 붙는 매도 압력 캔들 30개, bid 900/ask 100. 실호가 경로는 BUY('호가 매수 우세')이고 근사 경로는 BUY가 아니다 |
| 2 | `orderbook_realtimeIgnoresCandles` | 서로 다른 캔들 두 벌에서 실호가 경로의 사유 문자열은 같고 근사 경로는 다르다 |
| 3 | `compositeEth_componentInputDecidedByParams` | 20 시드 × 580 평가 중 1건(seed15·185봉)에서 params의 bid/ask만으로 복합 결과가 바뀌었다(근사 HOLD, 매도호가 SELL). 빈도는 시장 근거가 아니며 가중치 0.3이라 드물다. 경로 존재만 증명한다 |
| 4 | `breakoutIchimoku_fixedCounterexample` | seed16·8봉 국면·140봉: BREAKOUT=SELL(ATR SELL 74, 점수 0.37, ADX 통과)인데 ICHIMOKU=HOLD(`Ichimoku[구름내부]`) |
| 5 | `breakoutIchimoku_gridScan` | 격자 72,900 평가, BREAKOUT 비HOLD 4,123건, 일목 차단 62건(구름 28·Chikou 27·TK 7), 그 밖의 차이 0 |
| 6 | `breakoutIchimoku_notIdentical`(완만 격자) | 5,430 평가, 비HOLD 91건, 차이 0. 이것은 이 표본의 서술일 뿐 동일성 증명이 아니다 |
| 7 | `breakoutIchimoku_minimumCandlesDiffer` | 최소 봉 수 50과 78 |

**실패 회차 원문.** 1회차([run1-fail.log](run1-fail.log))에서는 완만 격자만으로 일목 차단 반례를 단정했다가 실패했다(91건 중 0건). 이 결과를 받아 넓은 탐색을 했다([탐색 원문](explore-grid.log), [탐색 시험 원문](explore-grid-test.java.txt), 제품 브랜치에는 넣지 않음). 거기서 찾은 첫 사례를 고정 반례로 옮겼다. 완만 격자의 0건은 그대로 서술 시험으로 남겼다. 2회차는 [run2-pass.log](run2-pass.log)·[결과 XML](run2-results/)이다.

## 4. 운영자 원천이 필요한 최소 식별 조회안(Codex, 읽기 전용)

```sql
-- Q1 LIVE
SELECT id, status, strategy_type, strategy_params ?| array['bidVolume','askVolume'] AS has_book_params
FROM live_trading_session WHERE strategy_type IN ('ORDERBOOK_IMBALANCE','COMPOSITE_ETH','COMPOSITE_BREAKOUT_ICHIMOKU');
-- Q2 DYNAMIC
SELECT id, status, trading_mode, strategy_type, strategy_params ?| array['bidVolume','askVolume'] AS has_book_params
FROM dynamic_session WHERE strategy_type IN ('ORDERBOOK_IMBALANCE','COMPOSITE_ETH','COMPOSITE_BREAKOUT_ICHIMOKU');
-- Q3 PAPER
SELECT id, status, strategy_name, strategy_params ?| array['bidVolume','askVolume'] AS has_book_params
FROM paper_trading.virtual_balance WHERE strategy_name IN ('ORDERBOOK_IMBALANCE','COMPOSITE_ETH','COMPOSITE_BREAKOUT_ICHIMOKU');
-- Q4 (Q1에 LIVE ORDERBOOK_IMBALANCE 세션이 있을 때만) 실호가/근사 경로 비율 — 실호가 사유는 '호가 '로 시작
SELECT session_id, count(*) FILTER (WHERE reason LIKE '호가 %') AS realtime_rows, count(*) FILTER (WHERE reason NOT LIKE '호가 %') AS other_rows
FROM strategy_log WHERE session_type = 'LIVE' AND strategy_name = 'ORDERBOOK_IMBALANCE' GROUP BY session_id;
```

행이 없으면 그 범위에서 현재 행이 없다는 뜻일 뿐이다. 과거 삭제나 다른 테이블 사용까지 '미사용'으로 확정하지 않는다. COMPOSITE_ETH의 성분 경로는 strategy_log 사유로 구분할 수 없다(항상 근사이거나, params 키가 있으면 고정값이다).

## 다음 결정점

1. 두 호가 전략의 실자금 신규 선택 제한 방식: 준비도 BLOCKED로 하면 PAPER는 허용으로 남는다. 다른 선택지는 엔진별 허용 목록이다. Q1~Q3 결과를 본 뒤 12-07 검토에서 정한다.
2. 이름·표시 보완('캔들 근사 압력') 대 폐기: 보완하면 규칙 지문·과거 키 호환을 같이 설계해야 한다.
3. `strategy_params`의 엔진 주입 키(bidVolume/askVolume 등) 거절: 별도 후보로 할지 정한다(생성 검증 확인이 먼저).
4. BREAKOUT_ICHIMOKU 퇴역: 사용 확인 → 신규 선택 차단 유지 → 과거 키 표시 호환 → 코드 삭제 후보(계획 §3 조건). 준비도 사유 문구 정정을 함께 할지도 정한다.
