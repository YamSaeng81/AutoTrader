# 전략 목록·구조 1차 검토 — Claude 제출 (정적 검토 + 재현 시험 1, 운영 0)

[전략 검토 지시](../strategy-review-order-20261201/CLAUDE.md)(체크섬 2/2 일치)와 [계획](../../STRATEGY_REVIEW_PLAN.md) §4의 "12-02 아침 첫 제출"에 해당한다.

- 기준: 고정 `46e78907` 소스. 이 문서의 모든 근거는 코드와 기존 기록에서 가져왔다.
- 실제 운용 세션 수·성과: 조회하지 않았다(**미확정**).
- 하지 않은 것: 운영 SSH·DB·거래소 호출, 전략 코드 삭제·등록 해제·설정 변경, 전 전략 백테스트·회귀·빌드.
- **수익성 순위는 만들지 않았다.** 아래 "근거"에 인용된 백테스트 수치는 코드 주석·준비도 표에 적힌 과거 주장이고, 이번에 재현하지 않았다.

## 1. 전략 목록의 출처와 실행 진입점

| 출처 | 내용 |
|---|---|
| `strategy-lib/.../StrategyRegistry.java` static | 단일 16개. `GRID`·`MACD_STOCH_BB`는 팩토리 등록(상태 보유) |
| `core-engine/.../selector/CompositePresets.java` | 복합 15개. 전부 팩토리 등록이라 실행·세션마다 새 트리를 만든다 |
| `web-api/src/restartHarness/.../RestartHarnessController.java` | `HarnessSignal`. 재기동 시험 전용 소스셋이며 운영 jar에 들어가지 않는 것으로 보인다(빌드 설정 미확인) |
| 목록 API `StrategyController.getStrategies` | 레지스트리 전체 + `status`(AVAILABLE/SKELETON, 하드코딩 switch) + `isActive`(DB `strategy_type_enabled`) + `liveReadiness`(준비도 표) |
| 서버 생성 검증 (LIVE `LiveTradingService:405-415`, DYNAMIC `DynamicTradingService:517-545`) | 레지스트리에 이름이 있는지 + 준비도 `BLOCKED`·`DEPRECATED`면 거절. **EXPERIMENTAL 제한은 쓰지 않는다**(`isExperimental` 호출 0). PAPER는 준비도 거절을 **의도적으로** 하지 않는다(미검증 전략을 검증하는 도구, `PaperTradingService:827-830`) |
| 프런트 선택지 (LIVE·DYNAMIC·모의·백테스트·워크포워드 생성 화면) | 모두 `status === 'AVAILABLE' && isActive`만 보인다 |
| 실행 엔진 | LIVE·PAPER·DYNAMIC·백테스트가 같은 레지스트리 이름으로 전략을 만든다. LIVE는 상태 보유 전략을 세션별로, DYNAMIC은 (세션, 코인)별로 만든다(`resolveStrategy`, `DynamicTradingService:2384-2390`) |

## 2. 전체 목록과 1차 판정 (31개)

판정 범주: **유지 / 관찰 / 제외후보 / 보완후보 / 폐기후보**. 표의 "API status"는 목록 API가 내보내는 값이고, "준비도"는 `StrategyLiveStatusRegistry` 표의 값이다(`미등록`이면 기본 EXPERIMENTAL).

### 2-1. 시험 도구

| 이름 | API status | 준비도 | 판정 | 이유·근거 | 미확정 |
|---|---|---|---|---|---|
| TEST_TIMED | **SKELETON** | DEPRECATED(생성 거절) | 유지(시험 도구) | 실전매매 동작 확인용. 수익 전략과 분리해 둔다. LIVE 생성 시 코인·주기·원금을 강제 고정(`LiveTradingService:428`) | 실제 사용 빈도 |

### 2-2. 현재 운용 중

| 이름 | API status | 준비도 | 판정 | 이유·근거 | 미확정 |
|---|---|---|---|---|---|
| DAILY_SMA20 | **SKELETON** | 미등록 | **유지** | #203 제한시험 전용(`LIMITED_TEST_STRATEGIES`). 구조 검토 결과는 §3. 목록 API가 "구현 예정"으로 내보내는 것은 메타데이터 누락이다(보완후보 M1) | 성과 표본 |
| COMPOSITE_MOMENTUM_ICHIMOKU_V2 | AVAILABLE | ENABLED | **보완후보** | #94 구성. 구성은 Ichimoku 필터(MACD .5 + SUPERTREND .3 + GRID .2, EMA 필터). GRID 투표 상태가 재기동에 따라 달라짐을 재현했다(§4 D1). Ichimoku 구름은 기본이 비표준(선행 이동 없음, §3-2) | D1이 최종 BUY/HOLD를 얼마나 바꾸는지 |

### 2-3. 복합 전략 (운용 중 외)

| 이름 | API status | 준비도 | 판정 | 이유·근거 | 미확정 |
|---|---|---|---|---|---|
| COMPOSITE_MOMENTUM_ICHIMOKU | AVAILABLE | ENABLED | 관찰 | V2의 이전판(MACD+VWAP+GRID). 주석에 V1 상충 문제가 적혀 있다. 같은 GRID 상태 문제(D1) | V2 대비 유지 이유 |
| COMPOSITE_MOMENTUM | AVAILABLE | ENABLED | 관찰 | MACD+VWAP+GRID. D1 동일 | — |
| COMPOSITE_BREAKOUT | AVAILABLE | ENABLED | 관찰 | ATR+VD+MACD, RSI veto, EMA·ADX 필터. VOLUME_DELTA는 캔들 tick-rule 근사 | — |
| COMPOSITE_REGIME_ROUTER | AVAILABLE | ENABLED | 관찰 | 레짐별로 BREAKOUT 또는 CMI_V1에 위임. D1이 간접 적용된다 | 레짐 분류 정확도 |
| COMPOSITE_MTF_BTC | AVAILABLE | ENABLED | 관찰 | CB(H1) + Supertrend(H4). H4는 형성 중 봉 포함(아래 MTF 주석 참고) | — |
| COMPOSITE_MTF_MOMENTUM | AVAILABLE | ENABLED | 관찰 | CMI_V2(H1) + Supertrend(H4). D1 동일. H4 형성 중 봉 사용. 완결 봉 변형(CLOSED)은 우위 미재현 | — |
| COMPOSITE | AVAILABLE | EXPERIMENTAL | 관찰 | 레짐 적응형(`RegimeAdaptiveStrategy`) | 분류기 정확도 |
| COMPOSITE_ETH | AVAILABLE | EXPERIMENTAL | **제외후보** | ORDERBOOK 성분(0.3)이 운영에서도 **캔들 근사**다. 실호가는 LIVE 단독 ORDERBOOK 세션에만 주입된다(`LiveTradingService:1152`, 프리셋 주석 §3.2). 이름의 입력과 실제 입력이 다르다 | — |
| COMPOSITE_MTF_CONFIRMED | AVAILABLE | EXPERIMENTAL | 관찰 | CRR(H1) + Supertrend(H4) | — |
| COMPOSITE_PULLBACK_MTF | AVAILABLE | EXPERIMENTAL | 관찰 | A/B 검증 대기(거래수 ≥ 20·PF ≥ 1.2 전 실전 미권장) | — |
| COMPOSITE_MEANREV_BB | AVAILABLE | 미등록 | 관찰 | 평균회귀 직교 구성. 준비도 표에 없다(M2) | — |
| COMPOSITE_MTF_MOMENTUM_CLOSED | **SKELETON** | 미등록 | 관찰 | 전향 검증 팔 A. 채택 보류. 목록·`isComposite`·준비도 모두 누락(M1·M2) | 전향 검증 종료일 |
| **COMPOSITE_MTF_BTC_STRICT** | AVAILABLE | **미등록**(차단 안 됨) | **폐기후보** | 코드 주석: `strictHtf`가 구조적으로 무효라 MTF_BTC와 같다. 증명 시험 `SupertrendStrictHtfNoOpTest`가 있고, 운영 실측 청산 43건이 동일했다. 그런데 준비도 표에 없어 기본 EXPERIMENTAL이고 **신규 생성이 막히지 않는다**(M2) | 현재 참조 세션 |
| **COMPOSITE_BREAKOUT_ICHIMOKU** | AVAILABLE | BLOCKED | **폐기후보** | ADX 필터가 먼저 차단해 Ichimoku가 추가로 막는 신호가 없다는 주장(준비도·프리셋 주석). 신규 생성은 이미 거절된다 | 동일성을 증명하는 전용 시험이 없다(`StrategyBehaviourFingerprintTest`의 지문만) |

MTF 주석: "H4 형성 중 봉 포함"은 H1 닫힌 봉으로 만든 진행 중 H4 값을 쓴다는 뜻이다. 미래 참조는 아니지만 H4 마감 전후로 판단이 바뀔 수 있다.

### 2-4. 단일 전략

| 이름 | API status | 준비도 | 판정 | 이유·근거 | 미확정 |
|---|---|---|---|---|---|
| MACD | AVAILABLE | BLOCKED | 관찰(성분 유지) | 단독은 차단, 여러 복합의 성분이다 | — |
| STOCHASTIC_RSI | AVAILABLE | BLOCKED | **폐기후보** | 단독 BLOCKED이고, 다른 클래스가 참조하지 않는다(레지스트리만) | 과거 세션 키 |
| MACD_STOCH_BB | AVAILABLE | BLOCKED | **폐기후보** | 단독 BLOCKED(신호 극희소). `HeikinAshiStochStrategy`·파라미터 스키마와 서로 참조한다 → 제거 범위가 넓다 | 참조 분리 범위 |
| ORDERBOOK_IMBALANCE | AVAILABLE | EXPERIMENTAL | **제외후보**(LIVE 단독 외) | 실호가는 LIVE 단독만. DYNAMIC·PAPER·백테스트에서는 캔들 근사인데 같은 이름이다 | — |
| VWAP, EMA_CROSS, BOLLINGER, GRID, RSI, SUPERTREND, ATR_BREAKOUT, VOLUME_DELTA | AVAILABLE | EXPERIMENTAL | 관찰(성분 유지) | 주로 복합 성분이다. GRID는 D1. VOLUME_DELTA는 tick-rule 근사 | 단독 사용 여부 |
| FAIR_VALUE_GAP | AVAILABLE | EXPERIMENTAL | 관찰 | A단계만 구현. 다른 클래스 참조 없음 | 다음 판단 자료 |
| HEIKIN_ASHI_STOCH | AVAILABLE | EXPERIMENTAL | 관찰 | 소표본 백테스트만 있음(준비도 사유) | — |

## 3. 운용 중 두 전략 직접 검토 (정적)

### 3-1. LIVE203 `DAILY_SMA20` (`strategy-lib/.../dailysma/DailySmaTrendStrategy.java`, 무상태)

**유효 봉·마감 구간**
- 하루 경계는 UTC 00:00이다. 일봉 종가는 **23:00 UTC에 시작하는 H1 봉의 종가**이고, 이 봉은 **09:00 KST**에 닫힌다.
- 신호는 그 봉이 "마지막 닫힌 봉"일 때만 낸다. 나머지 23개 H1 평가는 `HOLD(일봉 마감 봉 아님)`이다. 따라서 H1 세션이지만 **유효 평가는 하루 1회**다.

**닫힌 봉만 쓰는지**
- LIVE는 형성 중인 마지막 봉을 빼고 평가한다(`LiveTradingService:1183-1188`).
- 새 닫힌 봉이 생겼을 때만 전략을 부른다(`lastEvaluatedClosedCandle`).
- 미래 참조는 코드 경로에서 찾지 못했다.

**캐시 종가**
- 캐시의 마지막 봉은 다음 수집 때 몇 봉을 겹쳐 다시 받아 덮어쓴다(`MarketDataSyncService:211-233`).
- 단, REST 수집이 실패하면 캐시로 대신한다. 이때 마감 직전의 부분 종가로 판정될 수 있다. 로그는 남는다(`:248`).

**warm-up·누락**
- 최소 `19 × 24 + 1 = 457`봉이 필요하다(운영 조회 한도 H1 500 안).
- 20일 중 하루라도 마감 봉이 없으면 `HOLD(일봉 종가 누락)`이다. 메우지 않는다.

**평가 누락 경계 (구조 특성, 결함 확정 아님)**
- backend가 **09:00~10:00 KST 사이 내내 내려가 있다가** 10시 이후에 뜨면, 그때 마지막 닫힌 봉은 00:00 UTC 봉이다. 그래서 **그날 판단은 영원히 HOLD**가 된다(다음 날 09시까지).
- 원인 집계에서는 이를 "전략 무신호"가 아니라 **평가 누락**으로 세야 한다.
- 09:00~10:00 사이에 재기동하면 마감 봉을 다시 평가한다(메모리 표지가 비어 있으므로). 이미 그날 주문했다면 BUY는 보유 중이라 엔진이 무시한다.

**진입·청산**
- BUY/SELL은 "그 상태여야 한다"는 뜻이다. 보유 중 BUY와 무보유 SELL은 엔진이 무시한다.
- EMA200·RANGE·급락·BTC 관문, 손절·익절·시간 청산은 전략 밖에서 적용된다. 따라서 **실제 매매 = SMA20 신호 + 운영 규칙의 결합**이다(클래스 주석과 같다).
- 제한시험 전략이라 정지 뒤 다시 시작할 수 없고 자동 복구도 없다(`LiveTradingService:186-192`).

**상태·비용**
- 무상태라 공유 인스턴스로도 오염이 없다.
- 주문 상한 20,000원 × (1 + 0.0025) = 보수 20,050원. 실제 수수료는 체결 응답 기준이다.

**H1과 일봉의 차이**: 세션 주기는 H1(입력 봉), 판단 주기는 일봉 마감 1회다. #94의 코인별 H1 판단 수와 같은 분모로 비교하지 않는다(원인 집계기에서 이미 분리).

### 3-2. DYNAMIC94 `COMPOSITE_MOMENTUM_ICHIMOKU_V2`

구성: `IchimokuFilteredStrategy(CompositeStrategy[MACD 0.5, SUPERTREND 0.3, GRID 0.2], emaFilter=ON)`

- **유효 봉**
  - 코인마다 형성 중 봉을 빼고(`closedCandleSlice`, `DynamicTradingService:2556-2562`), 새 닫힌 봉일 때만 평가한다(`:1103-1111`).
  - 최소 봉 수는 100(GRID 100, Ichimoku 78, EMA 50, MACD 36)이다. 부족하면 평가를 건너뛴다(`insufficientCandles`).
- **Ichimoku**
  - 기본(`ichimokuDisplaced` 없음)은 구름을 **현재 시점 값으로 계산하는 비표준 단순화**다. 미래 참조는 아니지만 "일목 구름"이라는 이름과 표준 정의가 다르다.
  - #94 `strategy_params`는 `maxOrderKrw`·`excludeCoins`뿐이라 비표준 쪽으로 돈다. A/B 실행기(`StrategyReviewAbBacktestRunner`)에 표준 선행 이동 비교 항목이 이미 있다.
- **상태 격리**
  - (세션, 코인)별로 인스턴스를 만든다 → 코인 간 오염은 없다.
  - 다만 인스턴스를 **프로세스가 살아 있는 동안 지우지 않는다**(제거 코드 없음). 그래서 세션 정지·재시작 사이에는 GRID 상태가 이어지고, backend 재기동 때만 사라진다.
- **GRID 투표 상태(D1)**: §4 참조.
- **진입·청산**
  - BUY 신호 뒤 진입 관문(BLACK_SWAN·BTC·EMA200·RANGE·누적 한도·주문 상한 5,500원·제외 코인)이 실행만 막고 신호는 BUY로 남긴다(`:1133-` 주석).
  - 12-01 실제 판단 BUY 3 중 2가 BLACK_SWAN으로 차단된 것과 맞는다(원인 집계 요약).
  - 청산은 손절 5%, 엔진 TP/트레일링, 전략 SELL, 정지 강제 청산이다.
- **비용**: 주문 상한 5,500 × 1.0025 = 5,513.75원. 12-01 실제 비용은 원인 집계 요약에 있다. 결과를 보고 규칙을 튜닝하지 않았다.

## 4. 결함 후보와 재현

**D1 — GRID 투표 상태의 재기동 의존**

- 브랜치·시험: `test/strategy-review-46e78907` = `7ec8ec6c`, `GridVoteStateRestartReproTest`.
- 결과: [r1](runs/grid-repro-r1.txt) · [xml](runs/TEST-GridVoteStateRestartReproTest.xml). **기대한 실패 1 / 대조 통과 1.**
  - 같은 닫힌 봉 창(한 시간 뒤, 같은 레벨 1)에서 계속 돈 인스턴스는 `HOLD — 그리드 레벨 1 이미 진입됨`이다.
  - 재기동 직후 인스턴스는 `BUY — 그리드 하단: 레벨 1.0/10`이다.
  - `levelDedupEnabled=false`면 둘이 같다.
- 의미: GRID는 BUY를 **낸 것만으로**(실매수와 무관하게, 관문에 막혀도) 레벨을 잡는다. 이것은 소스 주석에도 "상태 오염"으로 적혀 있다.
  - 그 결과 #94처럼 BUY가 BLACK_SWAN에 막힌 뒤에도 같은 레벨에서 GRID 기여(0.2)가 침묵한다.
  - backend를 재기동하면 다시 살아난다. 즉 신호가 입력이 아니라 프로세스 수명에 달린다.
  - 기존 `GridStrategyLevelReleaseTest`는 단일 인스턴스 차단을 "의도"로 고정하므로 이 성질을 잡지 못한다.
- 영향 범위: GRID를 성분으로 쓰는 CMI_V1·CMI_V2(#94)·MTF_MOMENTUM(_CLOSED)·REGIME_ROUTER(간접).
- **미확정**: 최종 복합 신호를 얼마나 자주 바꾸는지(가중 0.2 vs 임계 0.19~0.20 근처). 기존 A/B 실행기로 잴 수 있지만 이번에는 대규모 실행을 하지 않았다.
- 보완 방향(후보, 미구현):
  - (a) 성분으로 쓸 때 `levelDedupEnabled=false`
  - (b) 실보유 기반 dedup
  - 어느 쪽이든 전략 지문이 바뀌므로 별도 구간으로 관측한다.

**메타데이터 결함 (보완후보, 안전 영향 낮음)**

- **M1. 목록 API 상태 누락**: `StrategyController.isStrategyImplemented`에 `DAILY_SMA20`·`TEST_TIMED`·`COMPOSITE_MTF_MOMENTUM_CLOSED`가 없어 `SKELETON`("구현 예정")으로 나간다.
  - 결과: 프런트 모든 생성 화면에서 선택할 수 없다. 운용 중인 #203의 전략이 전략 화면에서 "구현 예정"으로 보인다.
  - `isCompositeStrategy`에도 `_CLOSED`가 빠져 있다.
- **M2. 준비도 표 누락**: `DAILY_SMA20`·`COMPOSITE_MEANREV_BB`·`COMPOSITE_MTF_MOMENTUM_CLOSED`·**`COMPOSITE_MTF_BTC_STRICT`**가 표에 없다.
  - 특히 STRICT는 주석이 DEPRECATED인데 기본 EXPERIMENTAL이 되어 **LIVE·DYNAMIC 신규 생성이 막히지 않는다.**
  - BLOCKED 전략(MACD 등)은 반대로 프런트에서는 보이고, 고르면 서버가 거절한다.
- 셋 다 수익과 무관한 목록·검증 불일치다. 고칠 때는 서버 생성 검증과 선택지를 함께 바꿔야 한다(계획 §3).

## 5. 폐기후보의 영향과 최소 제거 범위 (이번에 삭제하지 않음)

공통 원칙(계획 §3):

- 운영 DB의 현재 참조 세션·보유는 **Codex가 최소 식별 조회로 확인**한다. 코드 검색만으로 미사용이라고 단정하지 않는다.
- 과거 세션 상세·지문이 전략 키를 읽을 수 있게 **"신규 실행 가능 목록"과 "과거 표시용 키"를 분리**한 뒤 실행 코드를 뺀다.

| 후보 | 1단계 (안전, 작은 diff) | 2단계 (코드 제거) | 호환성·위험 |
|---|---|---|---|
| COMPOSITE_MTF_BTC_STRICT | 준비도 표에 `DEPRECATED` 추가 → LIVE·DYNAMIC 생성 거절(1줄). PAPER는 설계상 준비도를 쓰지 않으므로, PAPER 신규 생성까지 막을지는 별도 결정 | `CompositePresets`의 `m.put` 1개, `StrategyController` switch 3곳, 추천 코인 1줄 | 주석대로 "과거 세션 조회·재활성화 경로" 때문에 등록을 남겼다. 과거 키 표시용 분리가 먼저다. 현재 RUNNING 세션이 있으면 MTF_BTC로 바꿀지 사람이 결정 |
| COMPOSITE_BREAKOUT_ICHIMOKU | 이미 BLOCKED. 동일성 시험(같은 입력 → 같은 신호)을 먼저 추가 | 프리셋 1개 + switch 3곳 | 동일성 증명이 주석·백테스트뿐이라 시험이 선행 조건 |
| STOCHASTIC_RSI | 이미 BLOCKED | 패키지 `stochasticrsi/`(2파일) + 레지스트리 1줄 + switch 2곳 + 시험 | 다른 클래스 참조 없음. 과거 세션 키 표시 처리 필요 |
| MACD_STOCH_BB | 이미 BLOCKED | `macdstochbb/` + 레지스트리 1줄. 단 `HeikinAshiStochStrategy`·`StrategyParamSchema`·`StrategyParamUtils`와의 상호 참조를 먼저 분리해야 함 | 제거 범위가 넓다 — 2순위 |
| COMPOSITE_ETH / ORDERBOOK_IMBALANCE(LIVE 단독 외) | 신규 생성 제외(준비도 또는 엔진별 허용 목록) | 폐기 대신 이름·입력 일치 보완도 가능 | DYNAMIC·PAPER에서 실호가 없이 같은 이름으로 도는 것이 문제의 핵심 |

## 6. 실제 관측과 정적 검토의 구분

- 이 문서의 판정은 모두 **정적 코드 검토 + 합성 시험 1**이다. 운영 세션 수, 실제 사용 여부, 성과는 **미확정**이다.
- 12-01 #94의 판단 25·차단 2·강제 청산 1은 [원인 집계 요약](../cause-summary-20261201/summary-20261201.md)의 보존 원천에서 인용했다.

**다음 파일 (12-07 첫 주 검토 전)**

- Codex: 각 전략의 현재 REAL·PAPER 세션 참조 수(최소 식별 조회)
- A/B 실행기로 D1 영향 측정(GRID dedup on/off, CMI_V2 · #94 코인 범위, 기준 고정 뒤 1회)
- M1·M2와 STRICT 1단계를 묶은 작은 backend·frontend 후보
