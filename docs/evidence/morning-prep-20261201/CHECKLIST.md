# 12-01 아침 실행·복구 체크리스트 — SID203 고정1 (Claude 작성, 실행 승인 아님)

작성 2026-12-01 KST(야간). 근거: [야간 지시](../overnight-order-20261130/README.md) W1, [총괄 REVIEW](../review-claude-followup-20261130/REVIEW.md)·[RESULT](../review-claude-followup-20261130/RESULT.md), main RUNBOOK blob `aa0ddef0`. **이 문서는 실행 명령이 아니다.** 명령은 아래 표의 원문 블록을 그대로 쓴다. 운영 실행은 Codex가 하고, 휴대폰 수신과 확인 파일 작성은 운영자가 한다. Claude가 맡는 실행 단계는 없다.

## 1. 순서 — 단계마다 담당·입력·통과 근거·실패 시 조치

| # | 시각(KST) | 단계 | 담당 | 입력/원문 | 통과 근거 | 실패 시 조치 |
|---|---|---|---|---|---|---|
| 0 | ~08:25 | 원문·해시 확인 | Codex | 서버 `~/work-batches/f1-203-44ab-recordsafe-20261130-lf1`의 파일 4개와 `stage.json`. 로컬 사본에는 `check_f1_package.py <폴더> --declared-path <그 경로>`를 쓴다 | 서버 `sha256sum` 4개가 F변수 `c30df7ab…`, F1 `6c71e2a7…`, F2 `6df86890…`, pins `15fbf975…`와 같다. 검사기 결과가 `MATCHES_ADOPTED_PACKAGE`이다 | 시작하지 않는다. 다른 폴더(`…-20261130` CRLF 실패본, `f1-record-safe`, `f1-source-44ab73de` 초안, RUNBOOK의 옛 F1)로 대체하지 않는다. 원인을 보고한다 |
| 1 | ~08:30 | 야간 관측 회수·판독 | Codex 회수, 판독은 파일만 | `dec-observe-20261130-r1` 회수본(07:55 샘플·final/error) → [W2 판독기](../night-observe-reader-20261201/README.md) | 판독 결과의 상태 칸과 원문 판정 칸을 따로 적는다. `OBSERVATIONS_FINISHED`는 시작 GO가 아니다 | error/해시 불일치/완료 미확인이면 그대로 보고한다. 새 배치를 만들거나 다시 실행하지 않는다 |
| 2 | 08:30~ | F 변수 → F1 | Codex | 같은 셸에서 채택 폴더의 `F-variables-44ab.sh`를 읽은 뒤 `F1-44ab.sh`를 실행한다(RUNBOOK 방식대로 새 셸마다 F 변수부터) | rc0, `$M/ok-F1` 생성(M=`~/start-sid203-44ab`), `✅ 한도 관문 … 잔여 ≥ 20050` 줄, 이미지·StartedAt·Flyway·INSX·EG/LIVE1/KEEP/BASE/sc·BTCIN·계좌 줄이 모두 기대값 | `f1-failed-2026-12-01` 표지가 남으면 오늘은 F1과 F2 모두 하지 않는다. 표지를 지우거나 재시도하지 않는다. 핀 불일치(재기동·DB 변경 등)는 새 근거로 다시 검토하기 전에는 시작하지 않는다 |
| 3 | F1 직후 | 계좌 BTC 확인 | 운영자·Codex | F1 계좌 출력의 BTC 표시와 승인된 BTC order-chance 읽기 | BTC 보유·잠금 0을 사람이 확인한다(F1은 BTC 0을 자동 조건으로 삼지 않는다) | BTC 항목을 못 읽으면 0으로 가정하지 않고 시작하지 않는다 |
| 4 | F1 뒤~08:49 | 경보 대조·실제 휴대폰 수신 | 운영자 | `MS/alerts-before.txt`, 네 갈래(기존 반복·새 경보·⚪·실행 누락), F1 텔레그램 시험 메시지의 말풍선 시각 | 운영자가 RUNBOOK 블록2로 `$M/operator-confirm.txt`를 직접 채워 만든다. 이 파일은 ok-F1보다 나중에 생성돼야 한다 | KRW-BLAST 반복 밖의 🔴·⚪·실행 누락이 있으면 `다른 것 있음`으로 적고, F2가 시작을 거절한다. 11-30 10:00 원문 🔴(N03 CryptoPanic)와 22:00 ⚪ 가능성은 🟢로 바꾸지 않는다. 이를 어떻게 처리할지는 최종 S 판단 항목이다 |
| 5 | 08:50~08:55 | F2 시작 1회 | Codex | 채택 폴더의 `F2-unchanged.sh`(=RUNBOOK 블록3) | `start-sent`·`t-start.txt`·`start.json`이 생긴다 | **다시 보내지 않는다.** 응답이 없거나 애매하면 6번 확인만 한다. 창을 놓치면 오늘은 시작하지 않는다. 다른 날짜에 시작하려면 START_DATE 핀이 다른 새 출처를 검토받아야 한다. 보호를 풀지 않는다 |
| 6 | F2 1분 뒤 | 시작 확인 조회 | Codex | RUNBOOK 블록4 | `RUNNING`, started_at 08:50 무렵, `t`, `203:RUNNING`, EG=EGS, BASEX, sc 같음 | `CREATED` 그대로면 재요청하지 않는다. 응답과 출력을 보고한다. 몇 분 뒤에는 이 조회만 다시 한다 |
| 7 | 6번 직후, 10:00 전 | F2-1 정기 점검 상태 전환 | Codex | OPS §3-1을 **검토 SHA**에서 꺼낸다(아래 §2) | `✅ cron 전환 CREATED → RUNNING`, DRY_RUN에 `SID 203: RUNNING`, 마지막 세 수 `1 0 1` | `🔴 멈춤`이면 cron은 바뀌지 않았다. 출력과 `crontab -l`을 보고하고 블록을 고쳐 다시 돌리지 않는다. `적용 뒤 대조 실패`면 안내대로 보존본으로 되돌린다. 6번이 RUNNING이 아니면 이 단계를 하지 않는다 |
| 8 | 09:15 | F3 첫 일봉 판단·정산 대조 | Codex | RUNBOOK 블록6 | ✅ 세 경우 중 하나이고 입력 판정 ✅. 정산·BTC 증감·포지션 수량이 정확히 일치한다 | ❔이면 F3 조회만 다시 한다. ⛔/🔴이면 §6-2 대응 → 필요하면 F6. 재시작·재요청하지 않는다 |
| 9 | 10:00 보고 뒤 | 첫 자동 보고·F3-2 장부 읽기 | Codex | 10:00 보고 원문, RUNBOOK 블록7 | 보고에 `SID 203: RUNNING`이 있고 `SID 203 상태` 🔴가 없다. F3-2 마지막 줄 ✅ | 🔴 왕복 비용 > 0.40%·정산 불일치·M1이면 F6(블록14→15)으로 간다. ❔이면 1분 뒤 그 블록만 다시 한다 |

공통 원칙:
- 앞 단계가 멈추면 다음 단계로 가지 않는다.
- 실패 파일과 표지는 지우지 않는다.
- 같은 POST를 다시 보내지 않는다.
- 밤 관측이 정상이었다는 것이나 출처를 준비했다는 것으로 F1이나 최종 S를 대신하지 않는다.

## 2. 원문 블록 출처 — 검토 main SHA에서 꺼낸다

운영 소스 `44ab73de`에는 `docs/LIMITED_LIVE_TEST_RUNBOOK.md`가 없다. `docs/OPS_DAILY_CHECK.md`는 있지만 옛판(blob `1f0505f6`)이어서 `### 3-1.` 절이 없다. 따라서 **`git show 44ab73de:docs/...`로 꺼내면 0바이트**가 된다. F2-1의 `SHA=`에는 아래 검토 SHA를 넣는다.

- 권장 SHA는 `62c673dfe7c50d49cd00f2268ce948fdfff0623a`다. 총괄의 최종 회귀 수용 커밋이다.
- `b78ccadd`(F1 출처를 꺼낸 커밋)와 `bcb23ffa`(야간 지시)에서도 RUNBOOK blob `aa0ddef0`과 OPS blob `e8b37853`이 같다. 세 SHA로 꺼낸 블록 해시 목록도 바이트 단위로 같다.
- 최종 선택은 root가 확인한다.
- 해시는 [blocks-62c673df.json](blocks-62c673df.json)에 있다. `runbook_blocks.py`로 다시 계산했다. 형식은 review-7fea1b89와 같다: UTF-8 본문, LF로 끝남, 울타리 제외.
- 16개 블록이 모두 [n06-blocks.json](../review-7fea1b89/n06-blocks.json)의 `new_sha256`과 같다.

| 단계 | 원문 위치(검토 SHA의 파일·절) | 블록 | sha256 | 비고 |
|---|---|---|---|---|
| F 변수 | 채택 폴더 `F-variables-44ab.sh` | — | `c30df7ab…` | RUNBOOK 블록0(`26d39269…`, 옛 핀)은 쓰지 않는다 |
| F1 | 채택 폴더 `F1-44ab.sh` | — | `6c71e2a7…` | RUNBOOK 블록1(`8fc12904…`, 0e1d2a02 핀)은 쓰지 않는다 |
| F1 운영자 확인 | RUNBOOK `F1` 절 뒤 | 2 | `b105a495…` | 운영자가 직접 채운다 |
| F2 POST | 채택 폴더 `F2-unchanged.sh` | 3 | `6df86890…` | RUNBOOK 블록3과 같은 바이트 |
| F2 확인 | RUNBOOK `F2` 절 | 4 | `2fc0a9cd…` | |
| F2-1 | RUNBOOK `F2-1` 절 → OPS `### 3-1.` | 5 / OPS | `8036c6ff…` / OPS 3-1 `d158e836…` | 꺼낸 `cron-switch.sh`의 sha256이 `d158e8361761616acd991e5c3dafa1d145a0b060a28bf36644d4ffeedf9e1607`과 같아야 한다(19줄, 첫 줄 `(`, 마지막 줄 `)`). 원문 블록은 해시를 출력하지만 다르다고 멈추지는 않는다. 그래서 꺼내기와 `bash`를 나눠 대조할지는 root가 정한다. 이 문서는 블록을 고치지 않았다 |
| F3 | RUNBOOK `F3` 절 | 6 | `bb86fb39…` | 09:15 |
| F3-2 | RUNBOOK `F3-2` 절 | 7 | `5d5b32ec…` | 매일 10:00·22:00 보고 뒤 |
| F6 중도 정지 | RUNBOOK `F6` 절 | 14 · 15 | `3c0dddd…` · `5cba2c8f…` | §6-2 조건일 때만. 정지 요청은 1회(`$E/stop-sent`) |
| F5-3v(종료·정지 뒤 완료 확인) | RUNBOOK `F5-3v` | 12 | `6f76bf6b…` | F3를 같은 SHA의 RUNBOOK에서 꺼낸다. 오늘은 쓰지 않는다 |
| 중단 조건 | RUNBOOK `## 6. 중단·종료 조건` §6-2 | — | (문서 절) | 누적 −15,000·24h −3,000·CAPITAL_LOSS −15%·MDD −20%·CB_REPEAT ≥3·왕복 > 0.40%, 구현·정산 불일치, 주문 상태 불명 |

전체 해시 값은 blocks-62c673df.json에 있다.

## 3. 아직 닫히지 않은 시작 조건 (Claude는 확인하지 않음)

당일 F1 통과, 계좌 KRW/BTC 확인, 경보 네 갈래 처리, 실제 휴대폰 수신, 운영자 확인 파일 작성이 남았다. 그 밖에 아래 항목이 남았다.

- 16:36 이후 재기동 없음(StartedAt 핀)
- final.json 해시 `363b708a…`
- EGS·LIVE1·sc 값이 그날 DB와 맞는지(11-30 17:38 읽기에서는 일치)
- 원문 🔴/⚪의 최종 S 판단

`final_S`는 미확정이다.
