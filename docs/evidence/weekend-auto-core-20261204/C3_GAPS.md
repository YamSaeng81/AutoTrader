# C3 파일 원인 집계 연결

C3_SOURCE_INDEX.json의 고정 main 커밋/블롭 해시로 최신 segments_checked_v2와 Claude A2 결과를 읽었다. 새 스캔 원천이 없어 동일 집계·시험·결과를 재생성하지 않았다. Claude A2~A4에 중복 작업을 시키지 않았다.

| 단계 | 보존 근거와 한계 | 필요한 필드 |
|---|---|---|
| 기간·세션 | 하루·컨테이너·최초임대 뒤 창, #203/#94 분리.14:51:44 뒤 스캔 줄 없음 | 관측시각·started_epoch·boot/image·감시PID·목록/해시/누락창 |
| 입력 | 캔들부족/미갱신은 평가횟수와 다름. WLFI 일대일 원인 연결 미확정 | 코인·timeframe·closedCandleTime·차단원인·누락칸 |
| 판단 | A2 해당35분 실제평가8건은33회차·264코인사건과 다름 | strategy_log signal/created_at/closedCandleTime·저장실패 로그 |
| 승인 | 주문수만으로 승인 여부 추론 금지 | was_executed/blocked_reason·임대시각/boot/pin/target·한도결정 |
| 제출 | 주문행 생성과 거래소 제출 분리.행수불변은 삭제없음 전제 | order id/intent/claim/dispatch/external uuid/status/time |
| 체결 | 특정 창의 주문0을 모든 기간 체결0으로 확대하지 않음 | order/trade id·fill size/fee/time·부분체결 |
| 정산 | 체결과 포지션·자금 반영 시각 분리 | sell_applied_at·position id/status·realized PnL·누적매수+수수료 |

하루전체·16:23 이후·주말전체를0으로 채우지 않는다. #203/#94·자연/강제청산의 분모, 가격수신/실제SL점검시각을 분리한다. read11_checked·Codex v2의 기존 판정을 덮어쓰지 않는다. A2 원문은 과거 파생근거이며 서버 현재상태가 아니다.

별도 읽기 담당에게 필요한 요청(미실행): 기존 승인 배치 보존파일의 위 필드·원문해시 회수. DB가 필요하면 고정 bf2514f5a/감시c9cf1cfe/#203/#94·started_epoch 확인 후 최소 기간만 읽는다. 사용자 직접 최초임대·5만원·상한2·기존표지는 유지한다. 누락 자료 수집을 위해 세션·주문·새 승인·임대를 생성하지 않는다.

## 추가로 확인한 보존 스냅샷

`origin/main` 커밋 `c4bbc4981710b29ed07c96a22fbed626f85ba9a1`의 `weekend-status-20261204-1852/final-runtime-101045065045Z.json`은 2026-12-04 19:10:44.999 KST 단일점의 source/image/boot, #203/#94 상태, order/position/pending/cleanup 수, lease/프로세스 일치 여부와 누적한도 관측을 제공한다. SHA-256 `c361e57816f0c616f2d5a98cab70eb5f1ed181e58c655470c621f9eeb0cbe502`는 같은 커밋의 `SHA256SUMS`와 일치한다.

이 자료는 해당 시각의 상태 표본이다. 기간 전체의 입력→판단→승인→제출→체결→정산 연결이나 세션별 체결/수수료 원장을 제공하지 않으므로 위 표의 누락 필드를 채우거나 전체 결과를 재생성하는 데 사용할 수 없다. C3 집계·시험은 재생성하지 않았고, 현재 상태로 해석하지 않는다.
