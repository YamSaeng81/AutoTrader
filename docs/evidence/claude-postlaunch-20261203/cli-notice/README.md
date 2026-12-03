# §4 (후순위) 승계 러너 OBSERVING 안내 — 독립 후보, 운영 r8a 미변경

기점은 운영 실행 원문 [monitor-r8a](../../handover-legacy-r3-20261203/monitor-r8a)(핀 `2aa3670e…`)다. 이를 [monitor-r8a-cli/](monitor-r8a-cli/)로 복사했다. 복사 직후 원본과 바이트가 일치했다([목록](r8a-source.sha256)). 바뀐 실행 파일은 `cont_runner.py` 하나다([차분](cont_runner.py.diff)). 시험 `test_cli_notice.py`를 추가했다. manifest는 이전 회차와 같은 방식으로 다시 만들었다([생성기](make_manifest.py)). 후보 핀은 **`d2d37f8624638b067e216f0a35f530c9c8fe1388b56f34619543bba815f705ae`**다. 운영 r8a·핀·서버 파일은 그대로다. 출력 변경만을 위해 운영 핀 교체·재기동을 하지 않는다.

## 변경

- `run()`에서 `phase.json`에 OBSERVING을 기록한 **직후**, `child.wait()` 전에 한 번만 출력한다. 인수 실패·미인수·사전 거절은 모두 그 전에 예외로 끝나므로 안내가 나오지 않는다.
- 내용(6줄): 상태·모드·배치, 주감시와 보조감시 각각의 PID·로그·heartbeat 경로, `phase.json`·`lease-state.json` 경로, 'Ctrl+C는 이 대기(부모 러너)만 끝내며 주·보조 감시와 임대 갱신은 계속된다', '같은 명령을 다시 실행하지 않는다. 감시 중단은 별도 승인된 절차로만 한다'.
- 명시 중단(CANCEL 표지) 방법은 넣지 않았다. 그 절차는 보유 청산을 일으키므로, 화면 안내로 쉽게 실행되게 하지 않는다. 실제 절차 문구를 넣을지는 결정점이다.
- 출력이 실패해도(닫힌 터미널 등) 예외를 삼킨다. 그래서 러너 흐름·예외·종료·POST가 바뀌지 않는다. 제어 흐름·API·임대·프로세스 수명은 바꾸지 않았다.
- adopt·takeover·start·handover 어느 모드든 OBSERVING에 도달하면 같은 안내가 나온다(시험 준비 단계의 adopt 실행에서도 1회 출력됨을 로그로 확인).

## 검증

| 시험 | 결과 |
|---|---|
| 새 [test_cli_notice](monitor-r8a-cli/test_cli_notice.py) 5개 | **5/5**([원문](run2-test_cli_notice.log)). 실제 인수 뒤 정확히 1회이고 그 뒤 200초 동안 추가 출력 0이다. PID·경로·Ctrl+C 문구가 있고 CANCEL은 없다. POST는 기존과 같다(최초 부여·제어 0). 최초 부여 전 보류(HANDOVER_NOT_ADMITTED)와 사전 거절에서는 안내가 없다. 출력 실패 때도 OBSERVING·러너 대기·예외 없음·hold 없음이 유지된다 |
| 기존 러너 관련 | test_handover **78/78**, test_adopt **84/84**, test_cont **34/34**([원문](existing-test_handover.log)·[adopt](existing-test_adopt.log)·[cont](existing-test_cont.log)) |
| 1회차 | 격리 실행(-I)에서 시험 모듈 경로를 못 찾아 수집 단계에서 실패했다([원문](run1-test_cli_notice.log)). 시험 파일에 경로 지정만 더했다 |

## 다음 결정점

1. 이 후보를 다음 감시 사본(차기 계획 배포)에 합칠지 정한다. 지금 운영 r8a에는 합치지 않는다.
2. 명시 중단 절차 안내 문구를 넣을지, 넣는다면 실제 승인 절차의 어느 원문을 옮길지 정한다.
