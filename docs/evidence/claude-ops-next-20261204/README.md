# 12-04 Claude 운영 후속 — 11칸 원천 집계 r9·읽기 진입점 시험·러너 phase 경계 후보 (운영 0, 검토 대기)

지시: [ops-next CLAUDE_NEXT](../ops-next-20261204/CLAUDE_NEXT.md). 서버·SSH·DB·임대·세션·주문·배포·알림 호출 0, 운영 bf2514f5a/감시 c9cf1cfe 변경 0. Java/FE 빌드·회귀 0. 기존 원천·r8 원문·monitor-bf·read11·read11_checked·역사 출력은 바꾸지 않았다(사본만 수정, 사본 대조는 아래). 결과는 모두 이 폴더의 새 파일이다.

## 1. 11칸 실제 원천을 집계에 연결 — [cause-r9](cause-r9/) (수용된 r8 사본)

바뀐 파일은 [segments.py](cause-r9/segments.py)([차분](runs/segments.py.r8-to-r9.diff))와 새 [sources-20261204.json](cause-r9/sources-20261204.json)·[test_segments_r9.py](cause-r9/test_segments_r9.py)다. 나머지 사본 11개는 r8과 바이트 동일하다.

- **새 원천 모양 `scan_read11`**: 기동·DB·health·입력 경보는 기존 `scan_read`와 같게 읽고, 회차만 11칸으로 검증한다. 수집 머리(`scan11/1`·session 94·원문 11칸 순서·원천 목록에 고정한 파서 해시 373fc882)와 건수(줄 수 = COMPLETE+PARTIAL+DEFECT+다른 세션+UNPARSED, 행 수·행 상태 집계)가 맞지 않으면 그 원천 스캔은 `미수집(사유)`다. UNPARSED 줄은 시각 불명 행처럼 겹치는 구간의 회차·모든 지표를 미확정으로 만든다.
- **행 결함 전파**: 파서의 `metric_defects`(TRUNCATED·MISSING·NULL·INVALID·DUPLICATE)를 그대로 결측 사유로 쓴다. 칸이 값·결함 어디에도 없으면 MISSING. 값과 결함이 동시에 있거나, 줄 상태와 결함이 모순이거나, 모르는 칸·사유·상태, 11칸 합 > 감시 수면 그 행 전체 결측이다. 같은 시각 행은 r7 규칙대로 전체 미확정.
- **단위·분모** (원문 bf2514f5a `processScanningTick` 1061~1371행 확인): 감시 코인 하나는 캔들부족·캔들미갱신(건너뜀) 또는 HOLD·SELL·BUY 중 하나다. BUY는 7개 관문 칸 중 최대 하나에 더해지거나 칸 없이 후보가 된다. '진입 조건 없음' 줄은 후보가 없을 때만 찍힌다. 따라서 출력은 회차를 '진입 조건 없음 로그 회차'로만 쓰고, **전체 스캔 회차·BUY 신호 수·전략 평가 분모는 `미확정`**이다(BUY=0 칸을 만들지 않는다, strategy_log 원천 없음). 감시 수 − 11칸 합(완전 행)은 '칸 없는 코인 사건'으로 따로 적는다(실제 33행 모두 0).
- **평가 회차(11칸 행)**: HOLD·SELL·7개 관문 칸 중 양수가 있거나 칸 없는 사건 > 0이면 평가, 감시 수 = 캔들부족+캔들미갱신이면 평가 없음, 그 밖은 판정 불가. 5칸 행은 r7 규칙 그대로다(12-03 실제 69행에서 두 규칙의 판정 차이 0).
- **과거 5칸 원천과 섞일 때**: 한 구간에 11칸 행이 있으면 추가 6칸 합은 `미수집(5칸 원천 N회차, 11칸 부분합 M)`이다. 6칸을 채우지 않는다.
- **범위 구분**(`scan.ranges`, 11칸 원천이 있을 때만): 컨테이너별 [기동, 마지막 읽기] 안에서 실제 로그 창의 합과 창 밖 `미수집`을 나누고, 하루 창은 로그 창이 다 덮지 않으면 회차·합을 `미확정(부분합 …)`과 미수집 구간으로 쓴다.
- **r8에서 물려받은 결함 1건 수정**: 같은 시각 중복 행의 결측 회차를 칸마다 두 번 셌다(2행 → '결측 4회차', [탐침](runs/probe-dup-count.txt)). 한 칸을 한 번만 센다. 과거 원천 출력에는 영향 없다.

**실제 결과** ([요약 md](out/summary-20261204.md) · [JSON](out/summary-20261204.json)): 원천은 같은 총괄 검토의 14:50:12 운영 읽기·14:51:44 read11_checked 실제 수집, ops-next 14:58:49 읽기(세 파일 모두 기존 SHA256SUMS 값과 일치, 인증값 문자열 없음).

| 범위 | 결과 |
|---|---|
| 현 컨테이너 14:16:51 기동 ~ 14:51:44 읽기, 로그 창 14:16:52~14:51:23 | 로그 회차 33 · 평가 회차 2 · HOLD8 SELL0 7개 관문 0 · 캔들부족33 캔들미갱신223 · 칸 없는 사건 0 (총괄 검토 수치와 같음) |
| 같은 컨테이너 창 밖 | 14:16:51~14:16:52, 14:51:23~14:51:44 미수집 |
| 하루 12-04 00:00~24:00 | 전부 `미확정(부분합 …)`, 미수집 00:00~14:16:52·14:51:23~24:00 |
| 분모 | 전체 스캔 회차·BUY 신호·전략 평가 분모 모두 미확정 |

r8에 같은 원천을 기존 `scan_read` 모양으로 넣으면, 끝에서 잘린 줄의 RANGE차단이 **0으로 합산**되고 파서 해시가 바뀌어도 그대로 33회차로 집계된다. r9는 각각 `미확정(부분합 0, 결측 1회차)`·`미수집(PARSER_SHA256_UNVERIFIED)`이다([r8](runs/probe-r8.json) · [r9](runs/probe-r9.json)).

## 2. 읽기 실제 파일 진입점 시험 — [entry-test](entry-test/)

[guard_boot.py](entry-test/guard_boot.py)가 실제 파일을 `python -I`로 `__main__` 실행한다(3.13 safe_path라 대상 폴더가 sys.path에 들어가지 않는다). 감사 훅이 subprocess·os.system·exec·spawn·socket을 막고 기록한다. 함수를 미리 붙잡아 둔 경우도 막히는지 시험했다. 결함·변조 시험은 임시 폴더에 같은 상대 배치(read11·scan11·read11_checked·control)로 복사한 사본에서만 하고, 실제 파일은 시험 앞뒤 해시를 비교한다. 같은 수정·운영 읽기는 다시 하지 않았다.

| 시험 ([test_entry.py](entry-test/test_entry.py), 12/12) | 결과 |
|---|---|
| 제출 원문 read11.py (사본·실제 위치 모두) | SSH 전에 `ModuleNotFoundError: control`, 막힌 호출 0, 새 파일 0 |
| read11_checked `--check-only` (사본·실제 위치) | import·해시·HEAD bf2514f5a 확인, remote_calls 0, control은 올바른 공용 폴더에서 import되고 출력 ROOT는 검토 폴더 |
| read11_checked 인자 없음 | 실제로 `ssh.exe … cat-prod "python3 -c …readonly-input-sl…"`를 부르려 하고 대역이 막는다. 원격 본문은 명령 줄이 아니라 stdin. 결과·전송 파일 0 |
| read11 또는 scan11 1바이트 변경 | `READ_SOURCE_CHANGED:read11.py` / `:scan11.py`, SSH 0 |
| HEAD 고정값 변경(해시 고정값까지 맞춰 줌) | `HEAD_PIN_CHANGED`, SSH 0 |
| `--check`·`--check-only x`·`status`·`--CHECK-ONLY` | `UNKNOWN_ARGUMENT`, SSH 0 |
| 공용 control 없음 | SSH 전 ModuleNotFoundError |

## 3. 러너 phase와 부모 종료 — 현재 원문 동작과 최소 보완 후보 — [runner-phase](runner-phase/)

### 현재 원문(monitor-bf, 핀 c9cf1cfe)에서 확인한 순서

사용자 도우미 `approve_and_run.py`가 승인 파일 기록 → 안내 한 줄 출력 → `os.execv`로 러너 전환. 러너는 감시기·보조 감시를 `start_new_session`으로 띄운 뒤 `ADMITTING` 기록 → 부여 파일 대기(1초 SLEEP) → `OBSERVING` 기록 → `child.wait()`로 감시가 끝날 때까지 출력 없이 전경에 머문다. 러너에는 신호 처리기가 없고 `__main__`은 `except Exception`만 잡는다. 감시기는 실행 중 BLOCKED 표지를 읽지 않는다(표지는 다음 시작·승계만 막는다).

[test_phase_boundary.py](runner-phase/test_phase_boundary.py)는 실제 `cont_runner.run`과 실제 `__main__` 블록(AST 그대로)을 돌리고 프로세스 생성·SLEEP·시계·phase 기록만 대역으로 바꾼다(원문 14/14).

| 중단 지점·종류 | 남는 파일 (원문) | 운영 14:58 관측과 |
|---|---|---|
| 부여 뒤 1초 대기 중 Ctrl+C | phase ADMITTING, 임시 파일 없음, error.json·BLOCKED-RUNNER 없음 | **같다** |
| 부여 전 Ctrl+C | 위와 같음 (부여 파일은 감시기가 나중에 만들 수 있어 순서를 가를 수 없음) | 같다 |
| SIGHUP(터미널·SSH 종료)·SIGTERM·SIGKILL | 처리기 없음 → 기록 없이 종료, 위와 같은 모양 | 같다 |
| OBSERVING 기록 도중(임시 파일 생성 뒤) 중단 | ADMITTING + `phase.json.uncommitted` | 다르다(운영에 없음) |
| OBSERVING 기록 실패(OSError·이전 임시 파일 FileExistsError) | error.json(category) + BLOCKED-RUNNER-pid | 다르다(runner_error null) |
| OBSERVING 뒤 대기 중 Ctrl+C | phase OBSERVING 유지 | 다르다 |
| 도우미 안내 출력 실패(stdout EIO) | 승인 파일만, execv 전 예외 → 러너·phase 없음, 재실행은 ALREADY_REQUESTED | 다르다(phase 존재) |

모든 경우 가짜 감시기·보조 감시에 신호·정지·hold·cancel을 보내지 않았다. 부모 부재는 감시 사망이 아니다. 운영 phase 수정 시각(14:24:52.765)은 부여 기록 `at`(14:24:52.712)보다 53ms 뒤다. 따라서 원문상 남는 설명은 'ADMITTING 기록 뒤 약 1초 대기 안에서 Ctrl+C·SIGHUP·SIGTERM·SIGKILL로 종료'다. 다만 `at`은 파일 기록 전 시각이고 error.json 기록 자체가 실패한 경우는 배제하지 못하므로 신호 종류와 시점은 여전히 미확정이다. 현재 ADMITTING 파일은 고치지 않았고 같은 명령도 실행하지 않았다.

### 최소 보완 후보 r11 — [monitor-bf-r11](runner-phase/monitor-bf-r11/) (검토 전, 배포 안 함)

바뀐 원문은 `cont_runner.py` 하나다([차분](runner-phase/cont_runner.py.bf-to-r11.diff), 68줄). 나머지 10개는 monitor-bf와 바이트 동일하다. 새 manifest 핀은 `a048390680e0dae0cf0cfed20826bf3810c98bd30ff524534df5ced9a08d9125`이고 옛 핀 c9cf1cfe는 거절된다([확인](runner-phase/manifest-check.json)).

1. Ctrl+C·SIGHUP·SIGTERM 종료 시 `runner-exit.json`에 종류, 그때 phase 파일 값, 부여 파일 유무, 임시 파일 유무를 남긴다. error.json·BLOCKED는 만들지 않는다. phase를 OBSERVING으로 고치거나 임대를 다시 부여하거나 재시도하지 않는다.
2. OBSERVING 기록 뒤 안내 한 줄을 출력한다: 창을 닫거나 Ctrl+C로 대기를 끝내도 감시·임대는 계속되며, 같은 명령을 다시 실행하지 않는다. 출력이 실패해도 `notice-failed.json`만 남고 phase·대기는 그대로다(안내 실패를 러너 오류·차단으로 바꾸지 않는다).
3. Exception 경로(phase 기록 실패 포함)는 원문 그대로다.

같은 경계 시험은 후보에서도 14/14다. 위 표의 Ctrl+C 두 경우는 `runner-exit.json`의 부여 파일 유무로 갈린다. 기존 monitor-r9 시험 10묶음 334건도 원문·후보 모두 통과했다([회귀](runs/regress-monitor.json), 총괄 r9 검토의 transition58·handover78·adopt84·cont34·admission25·lease_keeper13·existing5·start_pregrant3·r1_quiescent7·expected27과 같은 수. 그 검토의 record4는 이 묶음에 없음).

### 설계 결정점 (후보에서 바꾸지 않음)

- **부여 뒤 phase 기록 실패 → BLOCKED-RUNNER**: 감시기는 계속 임대를 갱신하지만 새 차단 표지가 다음 시작·승계를 막는다. 러너 기록 실패를 감시 실패처럼 다룰지는 정책 결정이다.
- **SIGKILL·전원 차단**: 기록할 수 없다. `runner-exit.json`이 없으면 여전히 원인 미확정이다.
- **적용 경로**: 후보는 manifest 핀을 바꾼다. 도우미 PIN·run-config `lease.review_pin`·정책 manifest가 함께 바뀌어야 하고, 지금 돌고 있는 감시(c9cf1cfe)에는 적용되지 않는다(이미 끝난 러너는 다시 돌지 않는다). 다음 승계에서만 쓸 수 있다.
- **다음 승계 자체**: transition.py `MAX_LINKS=2`(원점 adopt 뒤 handover 1 + transition 1)를 12-04 전환으로 이미 다 썼고 transition 출신 재전환은 거절된다. 따라서 이 후보를 적용할 다음 기동·승계 경로(새 원점 등)부터 결정해야 한다.

## 시험 ([실행기](runs/run_tests.py) · [결과](runs/tests.json))

| 묶음 | 결과 |
|---|---|
| r9 신규(실제 원천·컨테이너/하루·분모·창 밖 미수집·해시 고정 6, 수집 머리 10, 행 결함 9, 평가 판정 4, 혼합/중복/창 공백 4) | **33/33** · 수정 전 r8: 32오류(모양 없음)·1성공(해시 불일치가 먼저 걸림) |
| r8·r7·r6·r4·r3 시험 on r9 | 17·24·16·19·22 모두 통과 |
| r5 시험 on r9 | 31/32. r7·r8과 같은 의도된 1건(`test_outside_log_window…`, EMA200차단 결측을 0으로 보지 않음) |
| 과거 원천 4개(12-01·12-02·12-03·12-03-r5) r8 대 r9 출력 | JSON·md **바이트 동일**. 12-04 출력 재생성 일치 |
| 진입점 | **12/12** |
| phase 경계 원문 / 후보 | **14/14** / **14/14** |
| 기존 감시 시험 원문 / 후보 | **334/334** / **334/334** |

사본 대조: cause-r9의 segments.py 외 사본 11개는 r8과 같다. monitor-bf-r11의 cont_runner.py·policy-manifest.json 외 10개는 monitor-bf와 같다. `.gitattributes`(`* -text`)는 이전 제출과 같다. `out/`은 cause_summary가 쓰는 그대로다(Windows에서 줄바꿈 CRLF). 독립 재현([기록](runs/independent-checkout.json)): 커밋 33e06b07을 `git archive`로 D:/tmp에 풀어(작업 사본 생성은 긴 경로·특수 파일명으로 실패) 체크섬 56개 일치, 전체 시험·과거 출력 비교·감시 회귀 334/334×2를 다시 돌려 같은 결과를 얻었다. tests.json·회귀 JSON·out/은 바이트 동일하고 로그 10개는 실행 시간·절대 경로만 다르다. 커밋 블롭·작업 트리·체크섬 56/56 일치.

## 남은 한계

- 원천 범위: 12-04 14:16:51 이전 컨테이너와 14:51:23 이후의 스캔 로그, strategy_log·order 집계, lease.jsonl 행은 이 원천 목록에 없다. 세션 단계표(inputs)는 비어 있다. 최소 갱신 간격 30초는 r5 근거를 승계했고 c9cf1cfe 원문으로 다시 확인하지 않았다. 주문 행 보존 근거는 bf2514f5a에서 확인하지 않아 '관측 사이 새 주문'은 미확정이다.
- 로그 창은 r8 규칙대로 첫 줄~마지막 줄 시각이다. 수집 명령의 `--since` 시작과 읽기 시각 사이는 미수집으로 둔다(보수적).
- r8의 구간 표(segment별 스캔)는 부분 덮음 구간에서 `일부 N초`와 함께 정수 합을 그대로 보인다. 하루·컨테이너 판정은 `scan.ranges`를 쓴다.
- 진입점 시험은 Windows 3.13의 `python -I`다. 서버 python3 실행 환경은 시험하지 않았다.
- 러너 후보는 검토 전이다. 신호 처리기는 메인 스레드에서 다음 바이트코드에 실행되므로, `except Exception` 처리 중에 들어온 신호는 기록 없이 올라간다.
