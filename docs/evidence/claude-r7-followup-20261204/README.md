# 12-04 Claude 최소 후속 — 집계 r8·복구 검사기 r10·스캔 읽기 어댑터 (운영 0, 검토 대기)

지시: [review-cause-r7 CLAUDE_NEXT](../review-cause-r7-20261204/CLAUDE_NEXT.md). 제출 c98e4876 원본(r7·r9)·monitor-bf·기존 근거·read.py는 바꾸지 않았다(체크섬 재대조 일치). 모두 이 폴더의 새 사본이다. 서버·DB·계좌·임대·세션·주문·배포·알림 호출 0, Java/FE 변경·회귀·jar·PG·FE 빌드 0.

## 1. 로그 창 사이 공백 — [cause-r8](cause-r8/) (r7 사본, 바뀐 파일은 `segments.py`·새 시험 `test_segments_r8.py`)

| r7 | r8 |
|---|---|
| 로그 창들의 min(first)~max(last)만 봤다 → 13:20~13:35 + 13:55~14:16 사이 20분 공백에서도 HOLD8/SELL0 **'일치'** | 유효 창만 정렬해 겹침·경계 접촉(앞 last = 뒤 first)을 잇는 **실제 합집합**으로 [분할, 상세 읽기]의 연속 포함을 확인. 1초라도 떨어지면 공백 → `미확정(부분합 8, 로그 창 사이 공백 12-03 13:35:00~12-03 13:55:00)`, 판정 안 함 |
| 시각 결함 창 구분 없음(역전 창은 min/max에 섞임) | FIRST/LAST_`MISSING`·`NULL`·`INVALID`(시간대 없음 포함)·`LOG_WINDOW_NOT_OBJECT`·`REVERSED`를 합집합에서 빼고 사유를 적는다. 다른 유효 창이 다 덮으면 판정하되 `scan_defects`에 남긴다 |
| 구간 표 `scans_span`: 덮은 초 = min~max 교집합, 두 창 사이 구간도 '전체 덮음 회차 0' | 덮은 초 = 합집합 길이, 공백 안에만 있는 구간은 `미수집`, 창 사이 공백은 `log_gaps_kst`·표에 `일부 N초(공백 …)` |
| 개요 `scan_overview`: 처음~끝만 | 창이 끊기면 `log_window_gaps_kst`, 제외 창은 `scan_defects`, 머리말에 `창 사이 공백` |

연속 창이면 출력은 r7과 바이트 동일([차분](runs/segments.py.r7-to-r8.diff), 244줄).

## 2. 최초 부여 파일 손상 — [recovery-r10](recovery-r10/) (r9 사본, 바뀐 파일은 `classify.py`·`RECOVERY.md`·새 시험 `test_classify_r10.py`)

- `lease-granted.json`은 읽기·JSON(중복 키·NaN/Infinity 거절)·객체·필수 5칸(그 밖 키 거절)·null·타입·정책값(target `DYNAMIC:94`, `ttl_seconds` 정수 90, `first_grant` true, `product_boot_id` = 감시기 설정 `lease.accepted_product_boot_id`, `at` 유한 양수)이 모두 확정될 때만 부여 근거다. 기준은 원문 `lease_keeper.Keeper.tick`의 기록·`lease_api.TARGET`·`TTL_SECONDS`·`cont_runner.run`의 `mcfg['lease']`. 하나라도 아니면 새 상태 `GRANT_EVIDENCE_INVALID`이며, 보류·종료 기록이 있어도 '전환 성공 뒤' 상태가 되지 않는다.
- `TRANSITION_ADMITTED_OBSERVING`은 러너 `phase.json`이 `OBSERVING`일 때만이다. 유효한 부여 근거가 있어도 phase가 `ADMITTING`·다른 값·없음·손상이면 새 상태 `TRANSITION_GRANTED_RUNNER_PHASE_NOT_OBSERVING`이 된다. 현재 임대 유효·프로세스 생존은 모든 상태에서 `unconfirmed_by_design`에 남긴다.
- **운영 14:26 phase ADMITTING(문서로만 확인, [RECOVERY §4](recovery-r10/RECOVERY.md#4-운영-12-04-1426-phase-admitting-잔존--원문-코드로만-확인-r10-실행수정-없음))**: 러너는 부여 파일을 본 **다음 줄**에서 OBSERVING을 쓴다. `__main__`은 `except Exception`만 잡는다. 그래서 SIGINT(KeyboardInterrupt)·SIGHUP·SIGTERM·SIGKILL로 끝나면 `error.json`·러너 차단 없이 phase가 ADMITTING에 남는다. 헬퍼는 `os.execv`로 러너를 사용자 터미널의 전경 프로세스로 바꾸므로, Ctrl+C나 창·SSH 종료가 이 모양을 만들 수 있다. 감시기·보조 감시는 `start_new_session`으로 떠서 계속 돈다. 실제 신호·시점은 미확정이다. 이것을 오류나 현재 OBSERVING으로 추정하지 않았고, phase 수정·안내 후보 구현도 하지 않았다.

## 3. 다음 스캔 읽기 어댑터 — [scan-read11](scan-read11/)

- [scan11.py](scan-read11/scan11.py): 운영 source bf2514f5a `DynamicTradingService.java` 1366~1370행 줄의 11칸 정확한 이름을 쓴다. 칸 값은 정상(0 포함)·`MISSING`(중간 결측)·`TRUNCATED`(끝에서 잘린 한 줄)·`NULL`·`INVALID`·`DUPLICATE`로 구분하고, 줄 상태는 `COMPLETE`/`PARTIAL_LINE`/`DEFECT`다. 다른 세션 줄과 세션 번호가 확정 안 된 잘린 줄은 회차로 세지 않고 건수만 낸다.
- [read11.py](scan-read11/read11.py): read.py의 새 사본으로, 스캔 줄 수집만 바꿨다([차분](runs/read.py-to-read11.diff)). 원격 코드는 scan11 원문 + 원격 본문이다. 출력에는 `scan_collection`(11칸 목록·건수·범위·이전 원천 5칸 한계)과 `scan_parser_sha256`이 붙는다. **원격 HEAD 고정값을 b2da889c→bf2514f5a로 바꿨다. 실행 전에 총괄이 이 값을 확인해야 한다.** 서버 실행은 Codex 몫이다.
- 기존 5칸 역사 원천과 출력은 그대로다. 추가 6칸(RANGE차단·블랙스완차단·BTC급락차단·손실쿨다운차단·동일코인차단·WF미검증차단)은 과거 원천에서 미수집으로 둔다. 원본 read.py 정규식이 실제 줄에서 5칸만 잡는다는 것은 시험으로 고정했다.
- 한계: BUY 진입 회차는 이 줄을 찍지 않아 회차에 없다. 서버 로그 자체의 회차 누락은 잡지 못한다.

## 시험 ([실행기](runs/run_tests.py) · [결과](runs/tests.json))

| 묶음 | 결과 | 구분 |
|---|---|---|
| r8 신규(공백·1초 공백·접촉·중첩·포함·역전·누락/형식불명·순서·공백 안 구간·표/개요/md) | **17/17** · 수정 전 r7: 15실패·2오류(probe 그대로 '일치' 재현) | [r8](runs/test_segments_r8-on-r8.log) · [r7 전](runs/test_segments_r8-on-r7-before.log) |
| r7·r6·r4·r3 시험 on r8 | 24/24(완전 원천 r5·확장 출력 **바이트 동일**)·16/16·19/19·22/22 | [r7](runs/test_segments_r7-on-r8.log) |
| r5 시험 on r8 | 31/32: r7과 같은 의도된 1건(합성 문서 EMA200차단 결측을 0으로 보지 않음) | [로그](runs/test_segments_r5-on-r8.log) |
| r10 신규(총괄 반례 3·칸별 누락/null·타입·정책 불일치·boot 기준 없음·중복키/NaN/Infinity/1e999·비객체/추가키·보류/종료 차단·phase 5종) | **16/16** · 수정 전 r9: 44실패·1오류 | [r10](runs/test_classify_r10-on-r10.log) · [r9 전](runs/test_classify_r10-on-r9-before.log) |
| r9 합성 시험 on r10 | 22성공·1건너뜀(링크 권한), **기대 변경 6건**: 옛 합성 부여 파일(target `x`·boot `boot`·설정 lease 없음)이 이제 `GRANT_EVIDENCE_INVALID`. 시험 파일은 고치지 않았다 | [로그](runs/test_classify-on-r10.log) |
| r9 실제 시뮬레이터 파일 on r10 | **4/4**, 수용 경우 이상 0: 실제 lease_keeper 기록이 엄격 검증을 통과 | [로그](runs/test_classify_r9sim-on-r10.log) |
| scan11·read11(보존 제품 로그 4줄 체크섬 고정, 값·잘림·중복·다른 세션, r8 집계 연결, read11.CODE를 가짜 서버로 실행·HEAD 고정 거절) | **18/18**. 돌연변이 3종(잘림 끄기·0 채우기·중복 허용) 모두 실패로 잡힘 | [로그](runs/test_scan11.log) |
| 총괄 probe 4건 재실행 | 잘못된 '일치'·성공 분류 0 | [결과](runs/counterexamples-after.json) |

사본 차이: `recovery-r10/test_classify_r9sim.py`는 폴더가 한 단계 깊어져 r9 시뮬레이터 경로 한 줄만 바꿨다. `RECOVERY.md`는 링크 경로·새 상태·§4를 더했다. 나머지 사본 파일은 원본과 바이트 동일하다.

## 미확인

- 운영 phase ADMITTING의 실제 원인(신호·시점)은 원문만으로 확정할 수 없다. 좁히는 읽기 후보(`phase.json.uncommitted` 유무·수정 시각)만 적었고, 그 읽기는 하지 않았다.
- read11은 서버에서 실행하지 않았다. 원격 HEAD 고정값의 대상 폴더 뜻, 실제 줄 형식 일치는 Codex 실행 때 확인해야 한다.
- 검사기는 여전히 체인 의미 검증·서버 임대·생존을 보지 않는다. 결과를 전환 가능 판정이나 재시도 근거로 쓰지 않는다.
