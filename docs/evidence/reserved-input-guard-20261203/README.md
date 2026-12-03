# 12-03 최소안A — 신규 실자금 생성의 서버 입력 키 거절 (개발 후보, 운영 0, 검토 대기)

지시: [CLAUDE_NEXT.md](../review-repro-contract-20261203/CLAUDE_NEXT.md). 운영 조회·배포·재기동·설정·임대·세션 제어·주문·삭제는 하지 않았다. 운영 b2da889c와 감시r8a 핀은 그대로다. 관측진단후보 87f9aaad와 합치지 않았다. 통합 대상은 Codex가 정한다.

| 항목 | 값 |
|---|---|
| 후보 | 브랜치 `claude/reserved-input-guard-20261203` **`b8957b9a`** (b2da889c 위 2커밋) |
| 실패 근거 커밋 | `b7abcc51` — 시험만 추가. b2da889c 제품 코드에서 18건 중 13건 실패, 대조 5건 통과 |
| 변경 경로 | `ReservedStrategyInputs.java`(신규 42줄), `LiveTradingService.createSession` 2줄, `DynamicTradingService.createSession` 7줄 |
| 차분 | [candidate-vs-b2da889c.diff](candidate-vs-b2da889c.diff), 제품 코드만은 [main-vs-b2da889c.diff](main-vs-b2da889c.diff) |
| 0a6fbedd | 결함 재현 근거로 그대로 보존했다. 그 특성 시험(OrderbookInputContractTest)은 이 후보로 가져오지 않았다. 이 후보 위에서는 REAL 생성 단계가 거절되므로 그 시험은 성공으로 바뀌지 않고 생성에서 실패한다. 거짓 성공으로 고치지 않았다 |

## 오류 계약

- 검사 대상은 최상위 `strategyParams`의 키 `bidVolume`, `askVolume`, `coinPair`, `timeframe`, `sessionStartedAt` 다섯 개다. **키가 있으면** 값이 null·0·문자열이어도 거절한다. 조용히 지우지 않는다. 중첩 맵 안의 같은 이름은 보지 않는다(시험으로 고정).
- 예외는 `IllegalArgumentException`이다. 문구는 `strategyParams 에 서버가 채우는 입력 키를 넣을 수 없다: [<찾은 키, 위 고정 순서>]. <LIVE|DYNAMIC REAL> 실자금 세션을 만들지 않았다`이다. 값은 넣지 않는다(표지 값이 응답에 없음을 단언).
- HTTP 응답은 기존 처리 체계 그대로다. LIVE `POST /api/v1/trading/sessions`는 전역 처리기의 400 `BAD_REQUEST`이고, DYNAMIC `POST /api/v1/dynamic-sessions`는 컨트롤러의 200 + `success:false`, `INVALID_REQUEST`다. 예외 체계는 고치지 않았다.
- 순서:
  - LIVE는 `createSession`의 첫 줄이다. maxEntries 검사·전략 활성 검사·동기화·배정·저장보다 앞선다. 다중 생성(`/sessions/multi`)은 요청에 strategyParams가 없고 같은 `createSession`을 부른다.
  - DYNAMIC은 모드 정확값 검사(REAL/PAPER만, 기본값 없음 — v1.185) 바로 뒤다. REAL일 때만 검사하며, 금액 정규화·동기화·배정·저장보다 앞선다. 모드가 누락되거나 틀린 요청은 앞선 모드 검사에서 이미 거절되므로, REAL로 저장되면서 이 검사를 건너뛰는 경로는 없다.
- 그대로 두는 것: PAPER(DYNAMIC PAPER·PaperTradingService), 백테스트, 기존 세션의 시작·평가·재기동 복원, 저장값, 지문. 사용자 임계·기간과 maxEntries·maxOrderKrw·excludeCoins 계약도 그대로다. 전역 허용 목록이 아니다. `createSession`을 부르는 곳은 두 컨트롤러와 LIVE 다중 생성뿐이고, 재시작·복원 경로는 부르지 않는다(grep).

## 직접 경계 검증 — `ReservedInputCreateGuardTest` 18건

| 묶음 | 건수 | b2da889c (b7abcc51) | 후보 b8957b9a |
|---|---|---|---|
| LIVE × 5키 거절 (HTTP) | 5 | **실패** — `success:true`로 생성됨 | 통과 |
| DYNAMIC REAL × 5키 거절 (HTTP) | 5 | **실패** — 생성됨 | 통과 |
| null·0 값 거절 (두 경로) | 1 | **실패** | 통과 |
| 키 여러 개 + 정상 옵션 혼합, 오류에 키 5개를 고정 순서로 적고 옵션·값은 적지 않음 | 1 | **실패** | 통과 |
| 서비스 직접 호출 (두 경로) | 1 | **실패** — 예외 없음 | 통과 |
| 대조: 키 없는 정상 REAL(임계·기간·maxEntries 1, 키 없는 DYNAMIC REAL)은 생성되고 배정 검사를 지남 | 1 | 통과 | 통과 |
| 대조: 중첩 키는 범위 밖 | 1 | 통과 | 통과 |
| 대조: DYNAMIC PAPER는 bid/ask·문맥 키 5개를 그대로 저장, 배정 호출 0 | 1 | 통과 | 통과 |
| 문맥 키 경로: DYNAMIC(PAPER 생성) 저장 `coinPair=KRW-BTC`·`timeframe=M1`이 스캔 코인 KRW-XRP·H1을 **이긴다** | 1 | 통과 | 통과 |
| 문맥 키 경로: 저장값이 있는 기존 LIVE 세션(직접 적재)은 엔진 `coinPair`·`timeframe`·`sessionStartedAt`이 이긴다 | 1 | 통과 | 통과 |

- 거절 단언은 매번 확인한다: LIVE·DYNAMIC 행 수 불변, `PortfolioSyncService`(계좌 동기화)·`CapitalReservationService`(배정)·`UpbitRestClient`·`UpbitOrderClient` 상호작용 0. 거절된 요청은 세션·배정·주문을 만들지 않는다.
- 문맥 키 두 건은 등록된 호가 전략을 같은 이름의 감시 사본으로 잠시 바꿔 실제 평가 입력을 붙잡았다. 끝나면 원래 인스턴스로 되돌린다. 처음 문서에 '시험하지 않음'으로 적었던 엔진 간 순서 차이가 이제 직접 확인됐다. 이 후보는 그 경로를 고치지 않는다. 신규 REAL 생성에서만 문맥 키가 들어오지 못하게 막는다.
- 결과: [이전 XML](before-b2da889c-result.xml)(tests 18, failures 13), [이후 XML](after-ReservedInputCreateGuardTest.xml)(18/0), [이전](before-gradle.txt)·[이후](after-gradle.txt) Gradle 출력. 이후 실행은 exit 0이다. 응답 원문은 XML의 `[RIG]` 줄에 있다.
- 직접 영향 기존 시험(같은 실행, 전부 통과): `DynamicTradingModeInputTest` 15, `DynamicEntryLimitsTest` 23, `StrategyEnablementGateTest` 4, `WalkForwardGateDisabledSessionCreationTest` 1, `WalkForwardGateEnabledSessionCreationTest` 4. 각 `after-*.xml`에 있다. LIVE maxEntries 생성 검증은 PG 시험(`LiveOneEntryLimitPgTest`)에만 있어 돌리지 않았다. 대신 `maxEntries:1` 생성 대조를 이 시험에 넣었다.
- 하지 않은 것: 전체 회귀·jar·FE·대규모 PG, 기존 보호 22시험·CLI 시험의 반복.

## 현재 #203·#94에 영향이 없는 이유

- 검사는 **새 생성 요청**에서만 돈다. 이미 있는 세션의 시작·평가·재기동 복원·청산은 `createSession`을 지나지 않는다. 그래서 저장된 strategy_params가 무엇이든 다시 검사되지 않고, 값·지문도 바뀌지 않는다.
- 운영은 b2da889c 그대로이고 이 후보는 배포되지 않았다.
- #203·#94의 저장 키는 이번에 조회하지 않았다(운영 조회 0). 따라서 "두 세션에 대상 키가 없다"고 주장하지 않는다.

## 이 후보가 해결하지 않는 것

- 기존 세션(PAPER 포함)에 이미 저장된 bid/ask 고정값과 문맥 키는 그대로 평가에 쓰인다.
- LIVE의 실호가/저장값/근사 출처 혼용은 이 검사를 통과한 **새 실자금 세션**에서만 실호가/근사 둘로 줄어든다. 출처 기록은 여전히 없다(B안 미구현). 합계 칸 null → 근사(경고 없음)는 그대로다.
- DYNAMIC·PAPER의 문맥 키 우선순위(저장값이 엔진 값을 이김)는 PAPER와 기존 세션에 남는다.
- 호가 전략을 신규 실자금에서 제외할지는 별도 정책이다.

## 체크섬

[SHA256SUMS](SHA256SUMS). 이 폴더는 `* -text`다.
