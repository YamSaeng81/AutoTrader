# 12-04 Claude 제출 — r9 전환 실패·보류 인계 절차와 파일 전용 검사기 (운영 0, 검토 대기)

지시: [review-transition-r9 CLAUDE_NEXT §2](../review-transition-r9-20261204/CLAUDE_NEXT.md). 운영 실행기는 추가하지 않았다. 서버·DB·거래소 읽기/변경, 임대 요청, 세션 제어, 배포 0. r9(`transition-r9-20261203`)·monitor-bf·운영 r8a 원문 불변(체크섬 재대조 일치).

| 산출 | 내용 |
|---|---|
| [RECOVERY.md](RECOVERY.md) | r9 원문 파일 순서, 상태별(소비 전 실패/첫 표지 뒤 실패/최초 임대 전 보류/전환 성공/성공 뒤 다음 계획 배포) 남는 근거·금지 재시도·보고 값·다음 결정 경계, 보조 상태, B안 결정 때 적을 사항(실행 없음) |
| [classify.py](classify.py) | 배치·표지 폴더만 읽어 상태·보고 값·금지·다음 결정을 JSON으로 낸다. 입력을 쓰지 않고 외부 호출 0. 없는 파일은 `미확인`, 링크·중복 키·NaN은 값으로 쓰지 않음. 프로세스 생존·DB·서버 임대·체인 의미 검증은 언제나 미확인 |

## 시험

| 묶음 | 결과 | 로그 |
|---|---|---|
| 합성 정상/실패 파일(12상태, 단계별 하위 경우, 불일치 9종, 설정 오류, 미확인 값, 입력 바이트 불변, CLI, 문서 상태 목록 대조) | **28/28 + 1 건너뜀**(심볼릭 링크 — 이 Windows 계정 권한 없음) | [로그](runs/test_classify.log) |
| r9 실제 러너·감시기·임대 갱신기 시뮬레이터가 남긴 파일 분류 | **4/4**, 이상 0: 실제 거절(유효 임대)→`PRE_CONSUME_FAILURE`, 승인 표지 ENOSPC→`POST_MARKER_FAILURE`, 부여 직전 새 차단→`PREGRANT_HOLD`, 수용→`TRANSITION_ADMITTED_OBSERVING`→다음 boot 변경→`NEXT_PLANNED_DEPLOY_HOLD` | [로그](runs/test_classify_r9sim.log) |

r9 시뮬레이터 시험은 [monitor-r9/test_transition.py](../transition-r9-20261203/monitor-r9/test_transition.py)를 읽기만 하고 쓴다. 시험은 `cr.main`을 직접 부르므로 운영 `__main__`의 `BLOCKED-RUNNER`·`error.json` 기록은 같은 내용의 6줄로 대신 남겼다(원문 cont_runner.py 698~705행).

## 미확인

- **운영 r9 전환은 실행 전이라 어느 상태의 실제 파일도 관측하지 않았다.** 표의 '남는 근거'는 원문 코드와 합성/시뮬레이터 파일 기준이다.
- 검사기는 체인 의미 검증을 하지 않는다. 결과를 전환 가능 판정이나 재시도 근거로 쓰지 않는다.
- 러너가 강제 종료되면 `error.json`·`BLOCKED-RUNNER`가 없을 수 있다 → `*_IN_PROGRESS_OR_UNKNOWN` 또는 이상 항목으로만 낸다.
