# 12-03 Claude 후속 — 집계 재현성 봉인 · 호가 입력 생성 계약 · 진단 후보 계약 (운영 0, 검토 대기)

지시: [CLAUDE_NEXT.md](../review-postlaunch-20261203/CLAUDE_NEXT.md). 운영 조회(서버·계좌·DB), 배포·재기동·임대·세션 제어·주문·삭제는 하지 않았다. 감시 표지와 과거 근거 파일은 바꾸지 않았다. 원천 4개는 원래 경로에 새로 추적만 했고, 각 폴더의 SHA256SUMS는 그대로 두었다.

| # | 결과 | 정확한 SHA | 직접 검증 |
|---|---|---|---|
| 1 | **완료.** 미추적 원천 4개와 13:06 실제 읽기 1개를 원본 바이트 그대로 추적했다 | main **`e03cc398`** | 독립 체크아웃에서 소켓·하위 프로세스·PATH를 막고 실행: 경계 시험 5/5 통과, 12-03 출력 JSON·MD 바이트 일치. 대조로 이전 커밋 `1afec8f2`에서 실행하면 파일 없음으로 실패한다 |
| 2 | **완료(시험만, 제품 코드 변경 0).** 생성 요청의 bid/ask가 **저장되고 평가까지 도달한다** | `claude/orderbook-input-contract-20261203` **`0a6fbedd`**(b2da889c 위) | 7/7 통과 2회(1회차는 사유 출력 줄 추가 전 판) |
| 3 | **완료(코드 변경 0).** freshCandles는 넘겨받은 목록을 제자리에서 바꾸지 않는다. 조회·사용 수는 실제 검사 전·후 값이다 | 후보 `87f9aaad` 그대로 | 코드 확인(§3). 문제가 없어서 반례 시험은 추가하지 않았다 |

반복하지 않은 것: backend 전체 회귀·jar·FE 빌드·r4 전체 시험(19+22). CLI 후보에는 추가 작업이 없다.

## §1 집계 재현성

**민감정보 검사.** 대상은 4개 원천(`adopt-user-execution-20261203/read-233913785198Z.json`, `execguard-final-20261203/runtime-final-014802844596Z.json`, `execguard-resume-20261203/read-040259618107Z.json`·`read-040409052024Z.json`)과 13:06 실제 읽기 `handover-user-execution-20261203/user-handover-read-050638383595Z.json`이다. 다섯 파일 전문을 읽었다. 인증값·토큰·계좌 원문·개인정보는 없었다. 들어 있는 것은 이미지 해시, boot·PID, 임대·한도 집계값, 서버 작업 폴더 경로다. 이 경로 표기는 이미 추적 중인 같은 모양의 파일(`read-232417411402Z.json` 등)에도 있다. 그래서 파생 사본을 만들지 않고 원본을 추가했다. transport 파일과 그 밖의 미추적 파일은 넣지 않았다.

| 파일 | 기대 SHA256(= 커밋 blob) |
|---|---|
| read-233913785198Z.json | 3c6dab47b363084f998b8edab93355c8c5a7c18a788492457e986953fa5ee6f9 |
| runtime-final-014802844596Z.json | e753f7b4d4677c0000a0fb7e75c1fef4da6c499cca3b76933b4c7a39a3d0e52f |
| read-040259618107Z.json | eb34ba5f90123cfad968a206a4f14931b6b9557ae9dd1709c42383d6ba5a31ec |
| read-040409052024Z.json | 057e458bd1493d5e008df67c8ce201e08521909ddce6afb9959d03720cb0e1c0 |
| user-handover-read-050638383595Z.json | 67a18953b0391d304ad6a95be27d9017142e2281e3d3c835987e2485331ff046 |

13:06 읽기는 근거로만 연결했다. `sources-20261203.json`에는 넣지 않았으므로 r4 출력과 마지막 관측 뒤 구간은 그대로다(지시: 원천만으로 운용 시간을 늘리지 않음).

**재현.** [repro_check.py](repro/repro_check.py)를 `git worktree add --detach <임시> e03cc398`로 만든 사본에서 실행했다. 이 스크립트는 원천 목록 3개의 path·해시를 대조하고, R3Parity·RealFiles만 실행하고, cause_summary로 12-03 출력을 다시 만든다. 결과: [report.json](repro/out-e03cc398/report.json) `REPRODUCED` — 원천 1/1/10 일치, 시험 5/5([로그](repro/out-e03cc398/tests.log)), JSON `4a351fcbb52a…`·MD `3f8a09cc2b38…` 출력이 커밋된 [cause-r4-out](../claude-postlaunch-20261203/cause-r4-out/)과 바이트 단위로 같다. 대조 실행 [1afec8f2](repro/out-1afec8f2-control/stdout-stderr.txt)은 `FileNotFoundError …read-233913785198Z.json`, exit 1이다. 임시 사본은 삭제했다.

## §2 호가 입력 생성 계약 (b2da889c 기준 직접 시험)

[시험 차분](orderbook-contract/tests-vs-b2da889c.diff) `OrderbookInputContractTest`, [결과 XML](orderbook-contract/run2-result.xml)(`[OBK]` 줄에 실제 사유). 생성은 HTTP(`POST /api/v1/trading/sessions`, `/api/v1/dynamic-sessions`)로 했다. 거래소 REST·주문·웹소켓은 대역이고 시험 기반의 네트워크 격리 장치가 켜져 있다. SELL 쪽 입력이고 포지션이 없으므로 주문은 0이다(단언함).

**저장.** LIVE·DYNAMIC REAL·DYNAMIC PAPER 모두 `{"bidVolume":100,"askVolume":900.5}`가 거절이나 제거 없이 `strategy_params`에 Number로 남는다. 생성 검증은 LIVE `LiveEntryLimit.validateForCreate`(maxEntries만), DYNAMIC `DynamicEntryLimits.normalizeForCreate`(maxOrderKrw·excludeCoins만)이고, 키 허용 목록은 없다. 1차 검토에서 '미확정'이던 부분이 이제 확정이다.

**입력 출처가 바뀌는 지점(같은 고정 캔들 300봉, 근사 규칙이면 HOLD '캔들 매수 우세이나 Delta 감속')**

| 엔진 | 저장 bid/ask | 호가 조회 | 평가에 쓰인 입력 | 실제 사유(요약) |
|---|---|---|---|---|
| DYNAMIC REAL | 있음 | 호출 0회 | **사용자 고정값** | SELL 호가 매도 우세 10%(100/900.50) |
| DYNAMIC REAL | 없음 | 호출 0회 | 캔들 근사 | HOLD 캔들… |
| LIVE | 있음/없음 | 성공 200/800 | 실호가(저장값을 덮음) | SELL 호가 20%(200/800) |
| LIVE | **있음** | **예외** | **사용자 고정값**. WARN 문구 '캔들 근사 방식으로 대체'와 다르다 | SELL 호가 10%(100/900.50) |
| LIVE | 없음 | 예외 | 캔들 근사 | HOLD 캔들… |
| LIVE | 있음 | 빈 목록 | 사용자 고정값(경고 없음) | SELL 호가 10% |
| LIVE | 없음 | 빈 목록 | 캔들 근사(경고 없음) | HOLD 캔들… |
| LIVE | 있음 | 합계 칸 null | null이 덮어 **캔들 근사**(경고 없음) | HOLD 캔들… |
| PAPER·백테스트(코드) | 있음 | 없음 | 사용자 고정값 | `PaperTradingService:958` putAll, `BacktestEngine:277` 요청 params 복사 |

결론: DYNAMIC·PAPER·백테스트에서 사용자가 넣은 bid/ask는 **세션 내내 같은 '실호가' 판정**이 된다. LIVE에서는 조회 결과에 따라 실호가·고정값·근사 세 출처가 한 세션 안에서 섞이고, 무엇을 썼는지 남는 기록은 사유 문자열뿐이다. COMPOSITE_ETH 성분도 같은 키를 받는다(1차 반례 3).

**서버 취득 입력과 사용자 파라미터의 경계(제안).**
- 서버만 채운다: `bidVolume`·`askVolume`(호가 스냅샷), `coinPair`·`timeframe`·`sessionStartedAt`(세션 문맥).
- 사용자가 정한다: 임계·기간 등 전략 파라미터(`imbalanceThreshold`·`lookback`·V74 A/B 키 `weakThreshold`·`strongThreshold`·`emaFilterDampenFactor`). 엔진 설정 키 `maxEntries`·`maxOrderKrw`·`excludeCoins`는 지금처럼 따로 검증한다.
- 코드 관찰(**시험하지 않음**): LIVE와 백테스트는 저장 params를 복사한 뒤 `coinPair`·`timeframe`을 엔진 값으로 덮는다. DYNAMIC(`:1150-1159`)과 PAPER(`:948-958`)는 엔진 값을 먼저 넣고 `putAll`한다. 그래서 저장된 `coinPair`가 있으면 엔진 값을 이긴다. `MacdStrategy.coinDefaults`, `RegimeAdaptiveStrategy`, `CompositeRegimeRouter`가 이 키를 읽는다. 엔진 간 순서 차이다.

**최소안 추천: 신규 생성 제한 후보(A).** LIVE·DYNAMIC(REAL) 생성 요청에서 서버 전용 키(최소 bid/ask, 가능하면 위 다섯 개)가 있으면 저장 전에 거절한다. 검사는 `LiveEntryLimit.validateForCreate`와 같은 정적 검사 하나로 두 생성 경로에서 부른다.
- 기존 세션의 저장값·평가·지문은 그대로다(생성 때만 검사). 키가 없는 요청의 동작도 바뀌지 않는다.
- A가 들어가면 새 세션에서는 LIVE 조회 실패가 언제나 근사로 가므로, 현재 WARN 문구가 사실과 맞게 된다.
- 입력 출처 명시안(B: 실호가/고정/근사를 strategy_log에 기록)은 사유·지표 JSON과 세 엔진 기록 경로를 건드린다. 그래서 ORDERBOOK LIVE를 계속 쓸 때만 따로 검토한다.
- [Codex 추가 입력](../postlaunch-diagnosis-20261203/CLAUDE_ADDENDUM.md) §3에 따르면 사용 조회 결과는 LIVE/DYNAMIC 0이고, 보호 범위를 뺀 PAPER도 0이다. 따라서 A가 현재 세션에 주는 영향은 0으로 보인다. 다만 보호 범위 522~587을 포함한 전체 미사용으로 넓혀 판단하지는 않는다.
- 이번에는 구현하지 않았다.

## §3 진단 후보 87f9aaad 계약 (변경 없이 명시)

**제자리 변경 확인(코드, 87f9aaad).**
- `fetchCandles`→`loadCandles`가 돌려주는 값은 `Stream.toList()` 또는 `List.of()`다. 둘 다 수정할 수 없는 목록이다. 같은 틱의 공유 캐시(`TickCandleCache`)도 같은 객체를 돌려준다.
- `CandleFreshnessGuard.filter`·`problem`은 목록을 순회만 한다. 통과하면 같은 참조를, 차단하면 새 `List.of()`를 돌려준다.
- `InsufficientCandleTally.classify`는 크기만 본다.
- 따라서 `조회 n`은 검사 전, `사용 m`은 검사 후의 실제 값이다. 입력차단(n>0, m=0)과 원인미확인(n=0)의 구분도 이 회차 값이다.

**계약에 적을 한계.**
1. 범위는 DYNAMIC **SCANNING** 회차의 캔들부족 칸뿐이다. 보유 평가(`:1441`)·LIVE·BTC 관문은 진단하지 않는다.
2. `조회`는 원시 행 수가 아니다. 판단 시각 뒤 봉을 잘라낸 뒤의 수이고, 형성 중인 봉을 포함한다. 같은 틱에서는 다른 세션과 같은 캐시 결과일 수 있다(새 조회 횟수가 아님).
3. 입력차단의 세부는 `staleKeys`의 **판정 불가 시작 기록**이다. 이 회차의 재판정이 아니다. 코인:주기 키를 LIVE와 공유하고, 회복·재기동 뒤에는 '기록 없음'이 된다.
4. 원인미확인은 캐시 미적재·조회 예외·REST 클라이언트 없음을 나누지 않는다.

## 체크섬

[SHA256SUMS](SHA256SUMS). 이 폴더는 `* -text`다.
