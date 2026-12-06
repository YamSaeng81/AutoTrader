# 12-07 Claude 월요일 후속 — 같은 봉 재평가의 매수 의도 도달, 입력 경보 6종 최소 조회 항목

지시: [CLAUDE_NEXT](../monday-resume-20261207/CLAUDE_NEXT.md). 서버·SSH·DB·계좌·임대·세션·주문·배포·Telegram 호출 0. 제품 코드 변경 0. 전체 회귀·jar·FE 빌드 0. 기존 A3 2건은 다시 실행하지 않았다. Codex 소유 영속 평가 식별자·C1 승계 구현은 건드리지 않았다.

## 1. 같은 봉 재평가 → 매수 의도·외부 제출까지 (로컬 대역 시험)

- 기준: `D:/tmp/a3-bf2514f5a`(bf2514f5a `git archive`, A3와 같은 사본)에 시험 파일 2개만 추가했다. 원문은 [a1/](a1/)에 있다.
- 조건: H2, DYNAMIC **REAL** 세션, 즉시 진입 경로(회차 접수 꺼짐), 항상 BUY를 내는 시험 전략 `A3B_ALWAYS_BUY`. 대역은 캔들 조회·Upbit REST/WS·**주문 클라이언트(`UpbitOrderClient`)**·Telegram·계좌 동기화. 실자금 손실 관문 `checkRealLossGuard`는 기존 H2 관례대로 승인으로 고정했다(PG 전용 구문). 예약·차감·의도 저장·커밋 뒤 제출 경로는 제품 그대로다.
- 세 숫자를 따로 센다: **신호** = `strategy_log` BUY 행, **의도** = `order` BUY 행, **제출** = 주문 클라이언트 대역의 `createOrder` 호출 수(비동기라 1초간 변화가 없을 때까지 최대 5초 기다림).

### 결과 — [RestartBuyIntentReevalTest](a1/RestartBuyIntentReevalTest.java) 5/5, 실패·skip 0 ([run3 XML](a1/run3-PASS-TEST-RestartBuyIntentReevalTest.xml))

| 시나리오 | 1회차 뒤 (신호·의도·제출) | 2회차 뒤 (신호·의도·제출) | 2회차 차단 사유 |
|---|---|---|---|
| G 관문 거절 · 같은 프로세스 | 1·0·0 (BTC_MARKET_GUARD 판정 불가) | **1·0·0** (같은 봉 건너뜀) | — |
| G 관문 거절 · 메모리 비움 | 1·0·0 | **2·1·1** (두 행 closedCandleTime 같음) | 없음 |
| P 이익 청산 · 같은 프로세스 | 1·1·1 | **1·1·1** | — |
| P 이익 청산 · 메모리 비움 | 1·1·1 | **2·2·2** (같은 봉) | 없음 |
| L 손실 청산 · 메모리 비움 (대조) | 1·1·1 | **2·1·1** | 손실 청산 쿨다운(DB 기반) |

### 실제 새 실행(별도 JVM) 대조군 — [RestartBuyIntentFreshJvmTest](a1/RestartBuyIntentFreshJvmTest.java)

반사로 메모리를 비우지 않는다. 파일 H2(`A3B_DIR=D:/tmp/a3b-fresh`)를 두 번의 `gradlew --no-daemon` 실행이 공유한다. 각 1/1 통과.

| 실행 | JVM pid | 신호·의도·제출(그 JVM) | 근거 |
|---|---|---|---|
| 1회차: BTC 없음 | 20744 | 1·0·0, BTC_MARKET_GUARD 판정 불가 | [handoff.properties](a1/handoff.properties) |
| 2회차: 새 JVM·새 Spring 문맥, 같은 코인 봉 + 최신 BTC | 7104 | **누적 신호 2(같은 closedCandleTime 22:11:34Z)·의도 1·제출 1** | [phase2.txt](a1/phase2.txt), [XML](a1/fresh-phase2-TEST.xml) |

**판정:** 가설 재현. 임시 관문에 막힌 BUY와 이익 청산 뒤의 같은 봉은, 메모리가 비면(반사 흉내와 실제 새 JVM 모두) 다시 평가되어 **예약 의도와 외부 제출 호출까지 간다**. 같은 프로세스에서는 둘 다 0건 추가다. DB에 남는 손실 쿨다운만 재진입을 막았다(L). A3의 "진입이 생길 수 있다"는 정적 추정을 G·P 두 경우에서 의도·제출 숫자로 확인한 것이다.

### 실패·한계 보존

- **1차 실행 실패(그대로 보존):** P 메모리 비움에서 2회차 의도 1(기대 2). 차단 사유는 `연속 손실 판정 불가 — … 확정 비용을 구하지 못했다`. 원인은 시험이 청산을 DB에 직접 만들면서 체결·확정 매도 원천을 두지 않은 것이다(v1.191 §2 비용 기준 관문이 정상 작동). 단언은 바꾸지 않고, 청산 재료를 실제 청산과 같게(체결 매수 8개·원가 8004, 확정 매도 순대금 8004±100) 보완했다. [XML](a1/run1-FAILED-TEST-RestartBuyIntentReevalTest.xml) · [콘솔 요약](a1/run1-FAILED-console.txt).
- **재실행 1회:** 보완 뒤 run2가 5/5였지만 그 XML은 새 JVM 실행의 `--rerun-tasks`가 결과 폴더를 지워 남지 않았다. 통과 원문 보존을 위해 같은 시험을 1회 더 실행했다(run3, 5/5, 숫자 동일).
- 네트워크 격리 요약은 run3·새 JVM 2회차만 남았다: 외부 시도 0건([run3](a1/NET-GUARD-summary-run3.txt), [fresh2](a1/NET-GUARD-summary-fresh-phase2.txt)). run1·run2·fresh1 요약은 덮어써져 없다.
- 재현하지 않은 것: 실제 청산 경로(매도 체결·정산)는 DB 직접 작성으로 대체. 공유 풀 회차 접수 경로(`entryPriorityRounds` 활성) 미시험. LIVE·PAPER 엔진 미시험(A3 정적 확인으로는 같은 구조). 실제 PG·실제 거래소 없음. BTC 관문 외 임시 관문(승인·임대·한도)은 미시험.

## 2. 입력 경보 6종 — 현재 영향 판정에 필요한 최소 조회 항목 (실행하지 않음)

입력: [weekend-saved.json](../monday-resume-20261207/weekend-saved.json) `last_input_records` — 6개 모두 `OPEN_AT_LAST_LOG`, 저장 시각 12-06 22:59:43Z. **현재도 차단이라는 뜻이 아니다.** 원문 사실(bf2514f5a `CandleFreshnessGuard`·`DynamicTradingService`):

- 판정 불가 표는 메모리 `stale` Map(코인:주기, LIVE·DYNAMIC 공유)이다. 열릴 때 ERROR `[캔들 최신성] {key} 판정 불가 ({engine})` 1줄, 닫힐 때 WARN `[캔들 최신성] {key} 판정 재개 ({engine}): 종전 …` 1줄.
- 닫힘(재개) 줄은 **그 코인을 다시 평가할 때만** 찍힌다. 감시목록에서 빠진 코인은 영영 재개 줄이 없다 → "마지막 로그상 열림"은 ① 지금도 차단, ② 감시목록 이탈로 평가 자체가 없음, 두 경우를 구분하지 못한다.
- 판정 불가 회차는 평가 전에 빠지므로 `strategy_log` 행이 없다. 재개 뒤 평가는 행이 생긴다(`indicators_json.closedCandleTime`).

| 코인(H1) | 마지막 열림 로그(UTC) | ① 현재 감시목록 포함 | ② 최근 실제 평가 | ③ 닫힌 봉 수집 | ④ 판정 재개 |
|---|---|---|---|---|---|
| WLFI | 12-04 05:18:06 | | | | |
| BREV | 12-04 20:30:34 | | | | |
| COMP | 12-06 08:01:07 | | | | |
| BSV | 12-06 10:30:55 | | | | |
| XCN | 12-06 15:02:38 | | | | |
| EUL | 12-06 18:30:36 | | | | |

칸은 비워 둔다(실제 읽기 전). 칸별 최소 읽기:

| 칸 | 최소 필드 | 구간 | 판정 |
|---|---|---|---|
| ① 감시목록 | `dynamic_session` id=94 `watchlist_json`, `watchlist_refreshed_at` (공용 유니버스가 켜져 있으면 docker 로그 `[Universe] 공용 유니버스 구성 … tf=H1` 마지막 1줄도) + 로그 `[Dynamic] SCANNING 시작: id=94 감시목록(n)=[…]` 마지막 1줄 | 읽기 시각의 현재값 1건 | 포함/미포함. LIVE203 대상 코인이면 LIVE 쪽도 같은 키를 연다 — `live_trading_session` id=203 `coin_pair` 1필드 |
| ② 최근 평가 | `strategy_log` (`session_type='DYNAMIC'`, `session_id=94`, `coin_pair`) 의 `created_at`, `indicators_json->>'closedCandleTime'` 최대 1행 | 각 코인 마지막 열림 로그 시각 이후 | 행 있음 = 그 시각 뒤 실제 평가됨(입력 통과). 없음 + ① 포함 = 계속 차단 후보 |
| ③ 닫힌 봉 수집 | `market_data_cache` (`coin_pair`, `timeframe='H1'`) `MAX(time)` + 마지막 열림 로그 이후 시간 수(결측 칸 수) | 마지막 열림 로그 ~ 읽기 시각 | 최신 닫힌 봉이 읽기 시각 기준 1봉 이내인지 |
| ④ 판정 재개 | docker 로그에서 `[캔들 최신성] KRW-{coin}:H1 판정 재개` / `판정 불가` 줄 (엔진 표기 포함) | 마지막 열림 로그 ~ 읽기 시각. 같은 구간에 백엔드 재시작이 있으면 메모리 표가 비므로 `StartedAt`·RestartCount도 | 재개 줄 있음 = 닫힘. 없음이면 ①②로 갈라 판정 |
| (보조) 회차 요약 | 로그 `[Dynamic] 캔들부족 내역: … id=94 …` 의 `입력차단=` 세부에 그 코인 포함 여부 | 최근 1줄 | 포함이면 그 회차 기준 현재 차단 |

판정 조합: ①미포함 → 진입 영향 없음(평가 대상 아님, 경보는 닫힘 줄 부재일 뿐). ①포함·②행 있음 또는 ④재개 → 회복. ①포함·②없음·④없음·보조 포함 → 현재 차단. 그 밖은 미확정. 과거 집계 재생성은 하지 않았다.

## 커밋·전송

결과는 이 폴더에만 있다. 공용 관리 문서(PROGRESS·현재 계획)는 Codex 작업과 겹치지 않게 고치지 않았다. 체크섬은 [SHA256SUMS](SHA256SUMS).
