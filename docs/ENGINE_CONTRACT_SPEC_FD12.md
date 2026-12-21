# FD12 엔진 판단·손익 계약

검토 입력: `cccf1e8611a6c8fdbaae8f2f6b42f94981441d56` 및 이번 제출의 테스트/게이트 변경. 운영 코드 변경 없음. 이 문서는 구현 계약이며 운영 실행·전략 승격 승인이 아니다.

## 1. 비교 전제

같은 전략·규칙 버전·세션 오버라이드·완료 캔들·판단 시각·보유 상태·비용 입력을 맞춘 뒤 공통 함수의 결정을 비교한다. REAL은 실자금 실행 구분이고 LIVE_ALIGNED는 PAPER 실행 모드다. 서로 다른 체결 원천의 최종 손익 숫자가 항상 같다는 계약은 없다. `ExitRuleFormula.BACKTEST_RULESET_VERSION=6`은 과거 결과를 현재 결과와 분리하는 식별자다.

## 2. 공통 계약과 의도된 차이

| 경계 | 공통 계약 | BACKTEST | LIVE / DYNAMIC REAL | PAPER / LIVE_ALIGNED |
|---|---|---|---|---|
| F1/F2 | `EntryFilterGate.check`: 켜진 필터의 데이터 부족은 차단. F1은 BTC 완료 H1 종가가 SMA480·168 모두 미만일 때 차단하고 최신성을 검사. F2는 정확히 24시간 전 완료 봉 대비 수익률 하한 | 완료 봉 창과 다음 체결 봉 시각 전달 | 완료 봉과 판단 시계 전달 | 완료 봉과 모드별 판단 시각 전달 |
| F3/VT | F3은 신호 봉을 제외한 직전 20봉 거래량 평균 대비 비율. VT는 별도 `VolTargetSizing`: 168개 수익률(169개 완료 봉)의 일환산 변동성으로 규모 조절. 둘을 같은 필터로 부르지 않음 | 공통 함수로 크기 조절 | 공통 함수·최소 주문 경계 적용 | 공통 함수·최소 주문 경계 적용 |
| VT 결측 | VT null/비활성, 워밍업 부족·변동성 계산 불가·극소 변동성에서는 scale=1. 활성 EntryFilter의 데이터 부족 차단과 구분 | 목표/실현 변동성 비율을 minScale~1로 제한 | 같은 함수 | 같은 함수 |
| 옵트인 | `EntryFilterProfile` null/비활성은 통과. 생성 시 검증과 런타임 파싱은 별개 | 잘못된 profile map은 null로 정규화될 수 있음 | 동일 파서 계약 | 동일 파서 계약 |
| 전략 SELL | `SignalExitGate` 최소 보유·본전 구간 판정. 명시 오버라이드 > DAILY_SMA20 기본 활성 > 전역값. 기본 180분은 3봉 환산(M15=45분) | TIME_STOP → 신호 봉 SELL → 다음 봉 장중 SL/TP 순서 | 판단 주기와 실시간 가격 청산이 존재 | 일반 경로 공통, H4 예외는 아래 참조 |
| SL/TP v6 | `ExitRuleFormula`: ATR14/가격×1.5, 세션 하한과 8% 상한. ATR 불가 시 하한 반환. TP는 SL폭×2, 최대 8%; 제안 TP도 상한 적용 | 다음 봉 시가 체결·장중 고저 및 경로 판정 | 실제 관측 가격·체결 확정 기준 | 모의 체결 가격과 모드별 청산 경로 |
| 시간·트레일링 | `shouldTimeStop`은 maxHoldHours 경계 포함, null/0/음수 비활성. `ExitRuleChecker` 기본 트레일링 TP는 상향 래칫, 손실 중 SL 조임 없음. 옵트인 profit trailing SL은 별도 | 다음 봉 고가로 현재 TP를 미리 올리지 않음 | 실시간 관측에 따른 갱신 | 일반 경로 공유, H4는 실시간 가격 청산 우회 |
| 수수료·슬리피지 | 순손익은 비용을 포함해야 하며 표시가·가격 SL 입력과 구분 | 설정 feePct는 퍼센트 단위. BUY 가격 상승/SELL 가격 하락 슬리피지. SELL 손익에서 진입·청산 수수료 차감 | `OrderSettlementService.SellAmounts.of`: 양수 보고 대금 우선, 해당 보고 수수료(0 포함) 우선. 미보고는 수량×체결가·요율 추정 후 출처 기록, 후속 정산은 차분 반영 | `buyFillPrice`/`sellFillPrice`에 비율 단위 슬리피지. 매수 HALF_UP/매도 HALF_DOWN 8자리. LIVE_ALIGNED 원가는 investedKrw, 종전 PAPER는 size×수수료 포함 avgPrice |
| 위험 한도와 가격 손절 | 가격 SL은 가격 도달 조건이고 비용 포함 손실 한도와 정의가 다름 | 실자금 공유 풀을 재현한다고 보장하지 않음 | `PoolLossGuard`: 반영 주문 현금흐름 + 매도수수료 차감 보유평가. 고정 등록 자본 분모, 시세 불명은 신규 진입 차단. 청산·정산은 계속 | 실자금 공유 풀과 동일 범위라는 계약 없음 |
| H4_TREND_EXPANSION | 일반 엔진 공통 계약으로 예외를 덮지 않음 | 이번 검증에서 해당 전략의 완전 동등성 주장 안 함 | PAPER 격리 전략, 실자금 허용 근거 아님 | `isH4Trend` 분기로 자체 EMA/BTC 레짐, LL24/Chandelier SELL 사용. 일반 진입 4게이트·SELL 최소보유/본전·실시간 가격 청산을 우회하는 의도된 연구 경로 |
| ENTRY_REJECTED | 주문·체결 없는 예약 거절 슬롯은 감사 행을 남기되 거래 수·승률/손실 분모에서 제외 | 해당 실주문 슬롯 의미 없음 | DYNAMIC 예약 거절 시 CLOSED+ENTRY_REJECTED. `ExitReason.isTrade`가 유일하게 이 사유를 제외 | 집계 시 같은 enum 계약 적용; FORCED_STOP은 거래지만 전략 성과 제외, null 사유는 종전 거래 분류 유지 |

## 3. 코드 근거와 회귀 분담

- `core-engine/.../backtest/BacktestEngine.java`: `run`, `applySlippage`, 비용 차감과 순서. `core-engine/.../risk/ExitRuleFormula.java`, `ExitRuleChecker.java`, `EntryFilterGate.java`, `SignalExitGate.java`, `VolTargetSizing.java`: 공통 공식·판정.
- `web-api/.../service/LiveTradingService.java`, `DynamicTradingService.java`: 공통 게이트 호출과 실주문 경계. `PaperTradingService.java`: `buyFillPrice`, `sellFillPrice`, `isH4Trend`, `closePosition`의 모드별 원가.
- `web-api/.../service/PoolLossGuard.java`: `checkForEntry`, `valuate`와 반영 현금흐름. `OrderSettlementService.java`: `SellAmounts.of`, `balanceCredit`. `web-api/.../entity/ExitReason.java`: 거래/전략 성과 분류.
- `EngineParityTest`: 공유 모듈 연결·소스 중복·입력 계약. `EngineBehaviorParityTest`: F1 최신성, VT, SELL·SL/TP·트레일링, 백테스트 F2/VT와 서비스 최소 주문 경계.
- 신규 `Fd12EngineContractParityTest`: 보고 정산값/보고 수수료 0, 유효 대금 없는 수수료의 추정 폴백, 원 단위 입금 반올림, 무거래/전략 성과 분류 차이, 시간 경계 및 ATR 결측/TP 상한. 기존 행위 스위트의 시나리오는 반복하지 않는다.

## 4. 알려진 한계·미확정

실제 체결 지연·부분 체결·가격 경로·외부 시세가 모의와 같다는 증명은 없다. 소스 연결 검사 통과만으로 모든 엔진의 완전한 end-to-end 동등성을 주장하지 않는다. H4 격리의 기존 별도 테스트는 이번 지정 Gradle 선택 범위에 포함하지 않았으며 새 수용 판단을 내리지 않는다. 모든 집계 소비자가 ENTRY_REJECTED를 빠짐없이 제외하는지는 이번 enum 경계 시험만으로 증명하지 않는다. 운영 설정·잔액·월 한도 적용 상태는 조회하지 않았다.
