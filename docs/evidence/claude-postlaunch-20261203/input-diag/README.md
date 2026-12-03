# §2 입력 때문에 평가되지 않는 경우 — 최소 진단 후보(운영 미반영)

기점은 제품 `b2da889c`다. 후보는 브랜치 `claude/input-diag-20261203`의 **`87f9aaad`**이며 [차분](candidate-vs-b2da889c.diff)을 함께 둔다. 제품 변경은 `DynamicTradingService` +13/−1과 새 package-private 클래스 `InsufficientCandleTally` 하나다. 시험 2파일을 추가했다. 운영 합치기·배포는 하지 않는다.

## 원래 코드의 혼동

DYNAMIC 스캔(`processScanningTick`)은 `candles = freshCandles(fetchCandles(...))`이고, `candles.size() < 전략 최소`이면 `캔들부족++`한 뒤 건너뛴다. 이 칸 하나에 세 경우가 섞인다.

| 경우 | 조회 목록 | 최신성 검사 뒤 | 원래 표시 |
|---|---|---|---|
| 이력 부족 | 있음(봉 수 미달) | 그대로 | `캔들부족=1` |
| 입력 최신성·결측 차단(BLEND 사례) | 있음 | `CandleFreshnessGuard.filter`가 빈 목록 | `캔들부족=1` |
| 조회 결과 없음(캐시 미적재·조회 예외·클라이언트 없음) | 빈 목록 | 빈 목록 | `캔들부족=1` |

시험 `sameOldLine_distinctBreakdown`은 세 경우의 기존 SCANNING 완료 줄이 id를 빼면 **글자까지 같다**는 것을 먼저 단정한다. 이 단정은 보완 뒤에도 그대로 통과한다(기존 줄 불변).

## 보완 — 기록 전용 한 줄

- 같은 회차에 이미 계산한 두 목록, 즉 `fetchedCandles`(검사 전)와 `candles`(검사 뒤)만으로 분류한다. `fetchCandles`는 원래 호출을 변수에 담기만 했다. 틱 캐시도 같으며, 추가 조회·재수집·재판정·전략 평가는 없다.
- 분류(배타): **이력부족**(조회 있음·검사 통과·봉 수 < 요구), **입력차단**(조회 있음·검사 뒤 빈 목록), **원인미확인**(조회부터 빈 목록). **세 칸의 합 = 기존 `캔들부족`**이다. 한 코인은 한 회차에 하나로만 센다. 기존 칸 `캔들미갱신`(닫힌 봉 미갱신)과는 겹치지 않는다. 캔들부족으로 건너뛴 코인은 그 검사까지 가지 않기 때문이다.
- 루프 뒤 `캔들부족 > 0`일 때만 INFO 한 줄을 남긴다. 내용은 `[Dynamic] 캔들부족 내역: kind={DYNAMIC|DYN_PAPER} id= timeframe= 평가시각={회차 시작 판단 시각} — 이력부족=a 입력차단=b 원인미확인=c (합 n = 캔들부족) | 코인=분류(조회/사용/요구[, 판정불가 시작기록])`이다. 기존 SCANNING 완료 줄은 진입 후보가 있으면 원래 찍히지 않지만, 새 줄은 후보가 있는 회차에도 찍힌다.
- 입력차단의 세부는 검사기가 **판정 불가가 시작될 때** 남긴 기록(`staleKeys`)을 그대로 붙인 것이다. 이 회차의 재판정이 아니다. 키(코인:주기)는 LIVE와 공유하므로, 그 사이 회복이나 재시작이 있었으면 '기록 없음'으로 남는다.

바꾸지 않은 것: 보호 기준·필터·전략 신호·매수/매도 흐름·규칙 지문·기존 로그 줄·응답 필드·API·DB 열. 새 API·DB 열·화면은 만들지 않았다.

## 검증 — 관련 시험만 실행(전체 회귀·jar 반복 없음)

| 회차 | 결과 |
|---|---|
| 1 [원문](run1-fail.log)·[XML](run1-fail.xml) | 실패. 시험 프로필이 `com.cryptoautotrader`를 WARN으로 둬서 INFO 줄이 수집되지 않았다(시험 결함). 시험 클래스 안에서만 INFO로 올렸다가 되돌리게 고쳤다 |
| 2 [원문](run2-fail.log)·[XML](run2-fail.xml) | 실패. 이때 '기존 줄 3개 동일' 단정은 이미 통과했다. 실패 원인은 전략 최소 봉 수를 200으로 가정한 시험 쪽 오류였다(실제 201). `StrategyRegistry`에서 읽게 고쳤다 |
| 3 [원문](run3-pass.log)·[XML](run3-results/) | **26/26 통과.** 새 시험: InsufficientCandleTallyTest 3, DynamicInsufficientCandleBreakdownTest 2. 인접 시험: DynamicMinimumCandleGuard 5, CandleFreshnessGuard 8, DynamicJudgeClock 5, BtcGateUnknownEntry 3 |

대조 단정: 세 경우 모두 평가(strategy_log) 0·포지션 0이다. 이 코인의 `fetchWithCache` 호출은 회차당 정확히 1회다. 정상 회차에서는 내역 줄이 없고 평가는 1행이다.

## 남은 한계·최소 계약

- LIVE 경로(`LiveTradingService`)는 이번 범위가 아니다. 같은 혼동이 있다면 같은 방식(두 목록 재사용)으로 옮길 수 있지만, 직접 확인은 하지 않았다.
- '원인미확인'을 더 나누려면 `loadCandles`가 삼키는 예외와 '캐시에 행 없음'을 회차 결과로 돌려받는 계약이 필요하다(현재는 둘 다 `List.of()`). 추정으로 나누지 않았다.
- 입력차단 세부(최신 완료 봉 없음 / 결측 초과)를 회차 단위로 정확히 내려면 `CandleFreshnessGuard.filter`가 사유를 함께 돌려주는 계약이 필요하다. 이번에는 재판정 금지 지시에 따라 시작 기록만 썼다.
- 운영 로그 양: 차단이 지속되면 회차마다 INFO 한 줄이 더 생긴다(기존 SCANNING 완료 줄과 같은 빈도).
