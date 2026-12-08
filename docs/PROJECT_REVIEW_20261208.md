# Crypto Auto Trader 종합 프로젝트 검토 보고서 (2026-12-08 · 교차 검토 반영본)

> **문서 성격:** 기준 시점의 종합 검토·진단 기록이며, 운영 실행·배포·자본 변경·작업 규칙 변경 승인이 아니다. 현재 운영 상태와 허용 범위는 [현재 계획](LIMITED_LIVE_TEST_PLAN.md)을 따른다.  
> **검토 관점:** 가상화폐 퀀트 트레이더 + 시니어 프로젝트 매니저(PM) / 시스템 아키텍트  
> **기준 커밋:** `cbba056c` (작업 사본 `nerite` 기준 · 2026-12-08)  
> **개정 이력:** 초안(`v1`) 작성 후 타 에이전트 교차 검토를 거쳐 과장된 처방·미검증 수치·운영 제약 충돌·백테스트 함정을 전면 보정함 (`v2`). **2026-12-08 13:13 선행 정리(문서 아카이브 분리 + `.rgignore` 검색 제외) 완료 상태를 반영함 — 해당 항목 재작업 금지.**

---

## 1. 한눈에 보는 진단 요약 (Executive Summary)

> [!IMPORTANT]
> **핵심 진단:** 이 프로젝트의 병목은 안전장치 부족이 아니라 **수익 근거(알파)가 아직 입증되지 않았다는 점**입니다. 금융권 수준의 주문 방어 체계를 구축하는 데 대부분의 개발·검증 비용이 투입된 반면, 실제 전략의 기대값과 청산 구조가 수익을 낼 수 있는지에 대한 검증은 뒤로 밀려 1~5만 원 소액 테스트 단계에 고착돼 있습니다.

| 지표 | 실측 현황 (`cbba056c`) | 평가 |
|---|---|---|
| **코드 규모** | Java `main` 439파일 / `test` 236파일 (회귀 2,140건), FE 67파일(32페이지) | 개인 프로젝트 상위권 수준의 엔지니어링 밀도 |
| **DB / Git 이력** | Flyway 마이그레이션 95개(V97), Git 커밋 1,208건 | 잦은 시행착오와 장애 대응 이력이 고스란히 축적 |
| **핵심 대형 클래스** | `DynamicTradingService` 3,674줄, `LiveTradingService` 3,626줄, `OrderExecutionEngine` 2,560줄, `PaperTradingService` 1,178줄 | 구조 부채 심화 (4개 파일 합계 11,038줄) |
| **증거 저장소 비대화** | `docs/evidence/` **598폴더 · 34,836파일** (`nerite` 사본 932.92MB / 타 사본 약 1,008MB) | 약 1GB 누적 (2026-12-08 [`.rgignore`](../.rgignore)로 **기본 검색 제외 완료** · 물리 이관은 별도) |
| **문서 분량 팽창** | 검토 당시 `LIMITED_LIVE_TEST_PLAN.md` 431줄, `CURRENT_HANDOFF.md` 353줄 | **✅ 2026-12-08 정리 완료** (각 111줄 · 33줄로 축소, 원문 `*_ARCHIVE_20261208.md` 보존) |
| **현재 실거래 상태** | 누적 매수 5만 원(비복원) 한도 내 `#203`(BTC SMA20, 거래 0) + `#95`(CMI_V2, 12-07 첫 평가 5종 전부 HOLD) | 월 수 건 수준의 극소 표본으로는 수익성·체결 품질 판정 불가 |
| **전략 엣지(Alpha)** | 실전 BUY 24h 기대값 음수 관측(`BacktestConfig`), SELL 청산 적자 전액 차지(`.env.example`), 청산 47%가 24h TIME_STOP | **안전장치만 다듬으면 "안전하게 잃는" 구조가 될 위험** |

---

## 2. 프로젝트의 강점 (유지해야 할 핵심 자산)

1. **주문 안전성·상태 머신·장애 방어 설계**
   - [OrderExecutionEngine.java](../web-api/src/main/java/com/cryptoautotrader/api/service/OrderExecutionEngine.java#L42-L120)의 6단계 상태 머신(`INTENT_READY → SUBMITTING → UNKNOWN → SUBMITTED → FILLED`)과 `INSTANCE_ID`/`DISPATCHING` 기반 소유권 철회는 중복 주문·고아 포지션·응답 유실 사고를 보수적으로 방어합니다.
   - [UpbitOrderClient.java](../exchange-adapter/src/main/java/com/cryptoautotrader/exchange/upbit/UpbitOrderClient.java#L96-L108)에서 업비트 `identifier`가 멱등 키가 아님을 명시하고 응답 유실 추적 단서로만 활용하며, `TestHooks`로 실서버 API 주소 오염을 기동 단계에서 차단합니다.
2. **과학적 검증 의식과 표본 오염 방지**
   - [CompositeStrategy.java](../core-engine/src/main/java/com/cryptoautotrader/core/selector/CompositeStrategy.java#L68-L93)와 [SignalQualityDampenGate.java](../core-engine/src/main/java/com/cryptoautotrader/core/selector/SignalQualityDampenGate.java#L40-L56)에서 코드 상수까지 규칙 지문(`RulesetFingerprint`)에 등록해 변경 전후 표본이 섞이지 않게 통제합니다.
   - [WalkForwardTestRunner.java](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/WalkForwardTestRunner.java#L44-L92)의 `PER_BAR_LOG_V1`(평가 봉당 로그 성장률), 구간 예열(`runSegment`), Hold-out 분리, 그리고 [STRATEGY_LIBRARY_REVIEW.md](../STRATEGY_LIBRARY_REVIEW.md)의 자기비판적 재검토 문화는 큰 강점입니다.
3. **모듈 계층 분리와 운영 인프라 완성도**
   - [settings.gradle](../settings.gradle)의 `strategy-lib → core-engine → web-api` / `exchange-adapter` 의존 방향이 명확합니다.
   - [docker-compose.prod.yml](../docker-compose.prod.yml)에 TimescaleDB·Redis·자동 백업(실패 시 텔레그램 경보)·Prometheus·Grafana·호스트 로그 마운트가 완비되어 있습니다.

---

## 3. 아키텍처 및 코드 구조 검토

### 3.1 시스템 구조와 병목

```mermaid
flowchart TD
    subgraph Core["도메인 모듈 (비교적 깔끔)"]
        SL["strategy-lib (39파일 / 단일 전략 16종)"]
        CE["core-engine (44파일 / 복합 전략 15종 · 백테스트 · ExitRuleChecker)"]
        EA["exchange-adapter (13파일 / Upbit REST · WS · Order)"]
        SL --> CE
        CE --> EA
    end

    subgraph Monolith["web-api 모놀리스 (343파일 / 비대화)"]
        LIVE["LiveTradingService (3,626줄)"]
        DYN["DynamicTradingService (3,674줄)"]
        PAPER["PaperTradingService (1,178줄)"]
        OEE["OrderExecutionEngine (2,560줄)"]
        EXTRA["LLM · 뉴스 · 리포트 · Discord · Telegram · 32개 화면 API"]
    end

    subgraph OpsWrapper["외부 Python 감시 래퍼 (운영 복잡도 집중)"]
        MON["pair_monitor / cont_monitor / adopt / handover / pin / lease"]
        EVID["docs/evidence (598폴더 · 34,836파일 · 약 1GB)"]
    end

    CE --> LIVE
    CE --> DYN
    CE --> PAPER
    LIVE --> OEE
    DYN --> OEE
    EA --> OEE
    MON -. "외부 폴링 · 임대 · 재기동 경계" .-> Monolith
```

### 3.2 확인된 구조적 약점

1. **4중 엔진 중복과 대형 클래스 비대화**
   - [README.md](../README.md#L15-L43)와 [ENGINE_PARITY.md](ENGINE_PARITY.md#L11-L42)에 기록돼 있듯, 청산·리스크 규칙 호출이 `LiveTradingService`(3,626줄), `DynamicTradingService`(3,674줄), `PaperTradingService`(1,178줄), `BacktestEngine`(592줄) 네 곳에 분산돼 있습니다.
   - 과거 "손실 구간 SL 0.3% 조임 버그"가 PAPER 경로에만 한 달 넘게 남아 96세션 청산 534건 중 456건(85.4%) 손절, 승률 13%, 누적 -1,270만 원을 기록한 사례([ExitRuleChecker.java](../core-engine/src/main/java/com/cryptoautotrader/core/risk/ExitRuleChecker.java#L301-L314))가 이 구조의 위험을 보여줍니다.
   - 단, 실자금이 걸린 대형 서비스 통합 리팩터링은 **남길 전략이 확정된 뒤 가장 마지막 단계**에서 수행해야 안전합니다.
2. **인프라·네트워크 노출 및 이미지 버전 미고정**
   - [SecurityConfig.java](../web-api/src/main/java/com/cryptoautotrader/api/config/SecurityConfig.java#L46-L51)에서 `/actuator/prometheus`, `/actuator/health`가 무인증(`permitAll`)이며, [docker-compose.prod.yml](../docker-compose.prod.yml#L11-L12) 및 [L65-L66](../docker-compose.prod.yml#L65-L66)에서 DB(`5432:5432`)와 Backend(`8080:8080`)가 모든 인터페이스에 열려 있습니다.
   - **운영 제약 반영:** 현재 외부(iptime `8432` 포트)에서 운영 DB에 직접 접속하는 운영 방식이 사용 중이므로, 단순히 `127.0.0.1`로 묶으면 기존 접속이 끊깁니다. 반드시 **SSH 터널 방식 전환 및 접속 검증을 선행한 뒤** 포트 노출을 닫아야 합니다.
   - `timescaledb:latest-pg15`, `prometheus:latest`, `grafana:latest`의 `latest` 태그는 재현성과 보안을 위해 명시적 버전으로 고정할 가치가 큽니다.
3. **리포지토리 비대화 (`docs/evidence/` 약 1GB)**
   - Java 소스 복사본(`merged-source` 등)과 로그 34,836개 파일이 본 코드 저장소에 함께 커밋되어 검색 오염과 저장소 관리 비용을 키웁니다.
   - **2026-12-08 1차 완화 완료:** 루트 [`.rgignore`](../.rgignore)에 `docs/evidence/`·`graphify-out/`을 추가해 기본 전체 검색 오염은 차단했습니다(파일·체크섬 무변경, 직접 경로 지정 검색은 유지). 저장소 물리 용량 축소(아카이브 분리)는 별도 후속 항목으로 남습니다.

---

## 4. 트레이딩 전략 및 퀀트 관점 심층 검토

> [!WARNING]
> **트레이딩 관점 핵심 결론:** 현재 시스템은 추세추종 계열 진입 전략에 **고정 상한처럼 작동하는 익절(≤8%)과 24시간 강제 시간 청산**을 결합해 두어, 추세추종의 핵심 수익원인 큰 추세(Right-tail)를 스스로 잘라내는 구조입니다.

### 4.1 코드와 운영 기록에 드러난 '알파 미입증' 근거

1. **진입 신호의 음(-)의 기대값 관측:** [BacktestConfig.java](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestConfig.java#L65-L76)에 실전 신호 기대값이 체계적으로 음수(**BUY 후 24h -4.81%, SELL 후 +1.06%**)로 관측되어 신호 반전(`invertSignals`) 실험 플래그가 추가되었습니다.
2. **전략 SELL 청산의 구조적 손실:** [.env.example](../.env.example#L84-L87)에 DYN_PAPER 청산 335건 중 전략 SELL 경로 110건이 **-10,298원으로 적자 전액**을 차지해 `STRATEGY_SIGNAL_EXIT_ENABLED=false`로 비활성화되어 있습니다.
3. **Walk-Forward 게이트 비활성화:** [.env.example](../.env.example#L78-L82)에서 `REQUIRE_WALK_FORWARD_GATE=false`로, OOS 전진 검증 통과가 아직 실전 생성 요건으로 잠기지 않았습니다.
4. **구버전 백테스트 수치의 신뢰 한계:** [StrategyLiveStatusRegistry.java](../web-api/src/main/java/com/cryptoautotrader/api/service/StrategyLiveStatusRegistry.java#L37-L58)의 과거 고수익 주석(`SOL +131.1%`, `BTC +104.2%` 등)은 [STRATEGY_LIBRARY_REVIEW.md](../STRATEGY_LIBRARY_REVIEW.md#L8-L25)와 [ENGINE_PARITY.md](ENGINE_PARITY.md#L64-L90)에서 확인됐듯 백테스트↔운영 구성 불일치, TIME_STOP 누락, SELL 게이트 누락 시기의 수치입니다.

### 4.2 핵심 전략·청산 구조 문제점

#### ① 추세추종과 정면 충돌하는 청산 규칙 + 사실상 작동하지 않는 트레일링 TP
- [ENGINE_PARITY.md](ENGINE_PARITY.md#L70-L75) 기준 현재 청산 구조:
  - **손절(SL):** `clamp(ATR(14)/가격 × 1.5, floor, 8%)` → **5% ~ 8%**
  - **익절(TP):** `min(SL × 2, 8%)` → **상한 8% 캡**
  - **시간 청산(TIME_STOP):** 기본 **24시간** (운영 동적 세션 청산 83건 중 **39건, 47%**가 시간 만료 종료 — [BacktestConfig.java](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestConfig.java#L47-L50))
- **트레일링 TP의 구조적 불발 (교차 검토 추가 확인):**
  - [ExitRuleChecker.java](../core-engine/src/main/java/com/cryptoautotrader/core/risk/ExitRuleChecker.java#L345-L352)는 `고점 × (1 - 0.005) > 현재 TP`일 때만 TP를 상향합니다.
  - 그러나 가격이 `현재 TP`에 도달하면 보통 그 시점에 **이미 익절이 체결**되므로, 갭 상승 등 예외 상황을 제외하면 **추적 익절이 사실상 작동하지 않고 고정 익절 상한(≤8%)처럼 굳어 있을 가능성**이 매우 높습니다.
- **결론:** 추세추종으로 진입해 놓고 손절은 5~8%로 열어둔 채, 익절은 사실상 8% 고정 천장과 24시간 강제청산으로 막고 있어 수학적 손익비(R:R)가 훼손됩니다.

#### ② 전략 31개 난립 및 일부 조건의 인샘플 편향·구조 결함
- [strategy-review-20261201/README.md](evidence/strategy-review-20261201/README.md#L22-L71) 기준 31개 전략이 등록돼 있으나 구조 결함·불일치가 혼재합니다.
  - `COMPOSITE_MOMENTUM_ICHIMOKU_V2` 내부 `GRID` 성분은 관문에 막혀도 메모리 레벨을 잠가 재기동 전까지 침묵하는 D1 결함 보유, `Ichimoku`는 선행 이동 없는 비표준 단순화.
  - `COMPOSITE_ETH`·`ORDERBOOK_IMBALANCE`는 실호가 없이 캔들 근사로 동작하면서 호가 전략명을 사용.
  - `COMPOSITE_MTF_BTC_STRICT`는 구조적으로 무효임에도 차단 표에서 누락, 반대로 실운용 중인 `DAILY_SMA20`은 목록 API에서 `SKELETON`으로 노출.
- **필터와 과적합의 정확한 구분:** 과적합은 필터 '개수' 자체가 아니라 **표본 안에서 조건·상수를 맞춘 정도**의 문제입니다. 다만 코드 주석상 확인되는 일부 감쇠·보정 규칙 — 예컨대 [SignalQualityDampenGate.java](../core-engine/src/main/java/com/cryptoautotrader/core/selector/SignalQualityDampenGate.java#L18-L27)의 "노이즈가 섞인 30일 신호 집계 기반 야간·TRANSITIONAL 감쇠"나 [CompositeStrategy.java](../core-engine/src/main/java/com/cryptoautotrader/core/selector/CompositeStrategy.java#L52-L54)의 단기 운영 로그 기반 EMA 데드밴드(0.05%) — 는 **인샘플 편향 여부를 OOS로 재검증**할 필요가 있습니다. (참고: 12-07 첫 평가 5종 전부 HOLD 결과는 단일 시점 관측이므로 이것만으로 "항상 관망"이라 일반화하지 않습니다.)

#### ③ 비용 구조와 지정가·유니버스에 대한 보정된 시각
- [OrderExecutionEngine.java](../web-api/src/main/java/com/cryptoautotrader/api/service/OrderExecutionEngine.java#L120) 기준 실자금 공유 풀 세션은 지정가 정산 미구현으로 시장가만 사용합니다.
- **확인 필요 항목(단정 금지):** 업비트 KRW 마켓의 지정가/시장가 실제 수수료율과 종목별 실제 슬리피지는 추정치로 두지 않고, **실제 체결 기록(`broker-smoke`, `pair94` 등)과 업비트 주문 가능 정보 API 원문**으로 확인해 백테스트 비용 가정에 반영해야 합니다.
- **지정가 도입 판단 보정:** 지정가/시장가 수수료 차이가 없다면 메이저 코인에서의 지정가 절감 이득은 제한적이며, 유동성 낮은 알트코인 외에는 **미체결·불리한 체결(역선택)·정산 복잡도 증가**라는 새 위험이 더 클 수 있어 후순위로 둡니다.
- **유니버스 축소는 별도 실험 변수:** 코인 대상을 대형 코인(BTC·ETH·SOL·XRP 등)으로 좁히는 것은 단순 비용 절감이 아니라 **전략 조건 자체를 바꾸는 결정**이므로, 청산 실험에서는 코인 목록을 통제변수로 고정하고 필요 시 별도 변수로 비교해야 합니다.

#### ④ 5만 원 비복원 한도와 '목적 혼선'
- 현재 누적 매수+수수료 5만 원(매도 후 비복원) 한도의 잔여액은 34,532원([DECEMBER_SMALL_LIVE_PLAN.md](DECEMBER_SMALL_LIVE_PLAN.md#L94))으로, 월간 실매수 표본이 약 3건 안팎에 불과합니다.
- 3건으로는 수익성은 물론 체결 품질도 판정할 수 없습니다. **소액 실거래의 목적을 "주문·체결·정산 검증"으로 명확히 한정하고, "수익성 검증"은 오프라인 백테스트에서 먼저 끝내는 분리**가 필수입니다.
- 향후 회전을 허용하는 손실 한도 방식(예: 운용 원금 + 최대 손실 하드 컷)으로 바꾸려면 금액은 사용자가 결정하되, **엔진 코드 수정 및 별도 검증 대상**임을 전제로 계획해야 합니다.

---

## 5. PM 관점 진단: 통제 비용과 위험의 불균형

```mermaid
flowchart LR
    A["원래 목표: 수익 내는 자동매매"] --> B["실거래 경계 사고 경험"]
    B --> C["외부 Python 감시기 추가<br>(pair_monitor · lease · pin · handover)"]
    C --> D["감시기 경계 조건 수정 및<br>AI 교차검증 · 598개 evidence 누적"]
    D --> E["본업(수익성·청산 구조 검증) 정체<br>5만원 소액 테스트 장기 고착"]
    E -. "통제 비용 과잉" .-> C
```

1. **통제 비용과 위험 크기의 비례성 상실:** [LIMITED_LIVE_TEST_PLAN.md](LIMITED_LIVE_TEST_PLAN.md#L1-L105)의 최근 기록 대부분이 외부 Python 감시기(`adopt`/`handover`/`lease`/`pin`/`scan12`)의 경계 조건 보완에 투입되었습니다. 최대 손실 가능액이 수천 원~5만 원인 시험에 과도한 운영 공수가 들어가고 있습니다.
2. **외부 감시기 축소는 '점진적 증명'으로 접근 (v1 처방 보정):** 다만 외부 감시기는 실제 사고 대응으로 도입됐으며, 직전 커밋(`02d5ef79`)에서도 "오래된 활성 매도가 LIVE 손절을 막는" 내부 결함이 발견되었습니다. 따라서 Java 내부 가드를 과신해 한 번에 폐기하지 말고, **감시기 기능별 ↔ Java 내부 가드 1:1 대응표로 대체를 증명한 항목부터 하나씩 줄여야** 안전합니다.
3. **작업 거버넌스 충돌 해소 필요:** 현재 작업 규칙("새 작업은 `LIVE_READINESS` 필수 항목을 닫을 때만")으로는 정작 가장 중요한 **청산 구조 비교 백테스트 연구가 범위 밖으로 차단**됩니다. 운영·실거래·엔진 코드를 건드리지 않는 조건으로 오프라인 백테스트 예외 범위를 열어주는 PM 의사결정이 선행되어야 합니다.

---

## 6. 장단점 종합 비교표 (v2 보정)

| 영역 | 강점 (Pros) | 약점 / 리스크 (Cons) |
|---|---|---|
| **주문·안정성** | 6단계 주문 상태 머신, `UNKNOWN` 보수 처리, `identifier` 추적, 소유권 기반 철회, 계좌 잠금·누적 한도 가드 | 최근까지도 내부 경계 결함(`02d5ef79`) 발견, 외부 Python 감시기(`lease`/`pin`/`handover`) 유지비 과다 |
| **아키텍처·인프라** | 4모듈 계층 분리, TimescaleDB+Redis+Grafana+자동백업+호스트 로그 마운트 완비 | 4중 엔진 중복과 대형 클래스(3,600줄대 2개), `docs/evidence` 약 1GB 누적, `5432`/`8080` 전체 바인딩 및 `latest` 태그 |
| **전략·퀀트** | `RulesetFingerprint`, Walk-Forward `PER_BAR_LOG_V1` + Hold-out 분리, 정직한 결함 기록 문화 | 수익 알파 미입증, 31개 전략 난립·불일치, 추세추종 진입 vs 사실상 고정 8% TP 상한·24h TIME_STOP 충돌, 5만 원 비복원 한도의 극소 표본 |
| **PM·운영** | 엄격한 증거 기반 의사결정과 변경 통제 | 통제 비용 > 손실 위험의 불균형, 문서 150줄 목표 붕괴, 작업 규칙이 핵심 수익성 검증을 막는 구조 |

---

## 7. 합의된 실행 우선순위 및 사전 검증 조건

### 7.0 완료된 선행 정리 작업 (2026-12-08 · 재작업 금지)

| 완료 항목 | 조치 결과 (로컬 작업 트리 반영 · 커밋 전) | 비고 |
|---|---|---|
| **계획 문서 다이어트** | [LIMITED_LIVE_TEST_PLAN.md](LIMITED_LIVE_TEST_PLAN.md) **431줄 → 111줄** (`START_HERE.md` 목표 150줄 이내 복귀) | 과거 원문 [LIMITED_LIVE_TEST_PLAN_ARCHIVE_20261208.md](LIMITED_LIVE_TEST_PLAN_ARCHIVE_20261208.md) 보존, `§1~§6` 앵커·고정 계약 유지 |
| **인계 문서 다이어트** | [CURRENT_HANDOFF.md](CURRENT_HANDOFF.md) **353줄 → 33줄** | 과거 원문 [CURRENT_HANDOFF_ARCHIVE_20261208.md](CURRENT_HANDOFF_ARCHIVE_20261208.md) 보존 |
| **증적 검색 제외 설정** | [`.rgignore`](../.rgignore) 생성 (`docs/evidence/`, `graphify-out/` 기본 전체 검색 제외) | 기존 파일·체크섬 무변경, 물리 저장소 이관은 미진행 |
| **실체결 비용 팩트 체크** | [EXECUTION_COST_FACTCHECK_20261208.md](EXECUTION_COST_FACTCHECK_20261208.md) 작성 | 시장가 수수료 편도 `0.05%` 실측 확정(BTC·SOL 4체결), 지정가 수수료·슬리피지 분포 미확정 구분, 백테스트 2축 비용(`0.30%`/`0.50%`) 고정 |
| **백테스트↔운영 청산 대조** | [BACKTEST_EXIT_PARITY_CHECK_20261208.md](BACKTEST_EXIT_PARITY_CHECK_20261208.md) 작성 | P0 비동등성 2건(`STRATEGY_SIGNAL_EXIT_ENABLED=false` 백테스트 누락, 트레일링 TP 3중 불일치·백테스트 미래 고가 Look-Ahead) + P1 4건 확인 |
| **감시기↔Java 가드 1:1 감사** | `docs/MONITOR_VS_JAVA_GUARD_AUDIT_20261208.md` 작성 (Claude 별도 작업 사본 · 본 사본 통합 대기) | 운영 `581994e6` 기준 대조 완료. 감시기(정지·청산) vs Java(매수 거절) 비대칭, `SupervisionLease` 의존성, DYNAMIC 오래된 활성 SELL 손절 차단 빈틈 확인 |
| **청산 비교 실험 사전 등록** | **[EXIT_EXPERIMENT_PREREG_20261208.md](EXIT_EXPERIMENT_PREREG_20261208.md) 🔒 FREEZE 확정** (13:43 KST) | Claude Blocker 7건 + Minor 11건 전량 반영, 사용자 확정(업비트 공개 API 수집 · `k=3.0` · `A1_L` SL `5%` · B4 `(b)`안 · B7 기술 보고 전용). 다음: 새 Gemini 세션에서 수집·실행 |
| **운영 인프라 정비 절차 초안** | `docs/INFRA_HARDENING_PLAN_20261208.md` 작성 (Claude 별도 작업 사본 · 본 사본 통합 대기) | `latest` digest 고정 + SSH 터널 4단계(A~D)·롤백 절차 정리. 서버 compose 복사 금지(`581994e6` 보호 env 유실 방지)·감시 중 단계 B 이상 금지 명시 |

### 7.1 남은 실행 우선순위

현실적이지 않은 단기 통합 일정 대신, **위험이 0이고 가치가 가장 큰 작업부터** 아래 5단계 순서로 진행합니다.

| 우선순위 | 작업 내용 | 성격 / 선행 조건 |
|---|---|---|
| **1순위** | **목적 확정 & 작업 규칙 범위 예외 승인**<br>① 소액 실거래 목적을 '체결/정산 검증'으로 한정할지, 추후 한도 방식을 바꿀지 결정<br>② **"운영 서버·실거래 설정·엔진 코드 변경 없이 오프라인 백테스트와 분석만"** 수행하는 좁은 범위 예외 승인 | 코드 변경 0 · **사용자 의사결정만 필요** |
| **2순위** | **청산 구조 비교 백테스트 실험 (사전 등록 후 실행)**<br>현행 청산(TP 8% 캡 + 24h TIME_STOP) vs 익절 상한·시간 청산을 제거한 추세 이탈/ATR 트레일링 청산을 하락·횡보·상승 전 구간에서 보수적 비용으로 비교 | **실거래 위험 0 · 가치 최대**<br>*(아래 7.2의 3대 함정 사전 차단 필수)* |
| **3순위** | **운영 인프라 소작업 정비**<br>① `docker-compose.prod.yml` 이미지 버전 고정(`timescaledb`, `prometheus`, `grafana`)<br>② 외부 DB 접속(iptime `8432`)을 **SSH 터널로 전환·검증한 뒤** `5432`/`8080` 포트 노출 축소 | 저비용 · 보안/재현성 즉시 개선 |
| **4순위** | **외부 감시기 단계적 축소**<br>감시기 기능 목록 ↔ Java 내부 가드 1:1 대응표 작성 → 검증 완료된 기능부터 하나씩 외부 감시기에서 제거 | 운영 피로도 점진적 축소 |
| **5순위** | **전략 확정 후 엔진 통합 리팩터링**<br>2순위 실험을 통해 남길 전략이 정해진 뒤, 축소된 범위로 `Live/Dynamic/PaperTradingService` 중복 제거 | 실거래 코드 리스크 최소화 |

### 7.2 2순위 청산 구조 백테스트 실행 전 반드시 막아야 할 3대 함정

2순위 실험은 실행 전 **사전 등록(Pre-registration)** 문서에 아래 항목을 먼저 고정해야 신뢰할 수 있는 결론이 나옵니다.

1. **다중 비교 과적합 방지:**
   - 비교할 청산 방식을 사전에 **기준선(현행) 1개 + 대안 1~2개(총 2~3개)**로 고정하고, 결과를 보며 방식을 늘리지 않습니다.
   - 전체 기간의 **마지막 구간은 판정 전용(Hold-out)**으로 분리해 두고 튜닝·비교에 사용하지 않습니다.
   - 대상 전략, 코인 목록(통제변수 고정), 기간(상승·횡보·하락 국면 포함), 판정 기준(현금·BTC Buy&Hold 기준선 대비 비교 지표)을 실행 전에 문서화합니다.
2. **백테스트↔운영 청산 규칙 동등성 선검증:**
   - 과거 PAPER 경로에만 손절 버그가 남았던 전례가 있으므로, 실험 전에 `BacktestEngine`이 현재 운영(`ExitRuleFormula` V2, `STRATEGY_SIGNAL_EXIT_ENABLED=false`, `maxHoldHours=24`, `updateTrailingStops`)과 정확히 동일한 청산 경로를 타는지 코드로 먼저 대조합니다.
3. **데이터 및 비용 출처 확정:**
   - **캔들 데이터:** 로컬 Docker DB는 오래된 사본이므로 쓰지 않고, 운영 DB 읽기 전용 추출 또는 업비트 공개 API 신규 수집 등 **확정된 데이터 출처와 구간**을 먼저 고정합니다.
   - **비용 가정:** 수수료율·슬리피지는 추측하지 않고, 실제 체결 기록 및 업비트 주문 가능 정보 API 원문을 확인한 근거 값(및 보수적 스트레스 값)으로 고정합니다.
