# FD08 운영 도구 실행 경계와 공통 기록 계약

2026-12-21 로컬 구현·검증. 운영 SSH·배포·commit·push 실행 없음.

11-23 사고([원인과 재발 방지 §3](../a1-incident-20261123-1307/README.md))는 Windows TEMP 경로의 콜론으로 PATH가 분단되어 실제 `/usr/bin/ssh`가 `cat-prod`에 접속한 사례다. 공용 가드는 경로 변환, 가짜 실행파일 확인, 시험 중 운영 호스트 차단을 제공한다.

## 구현 파일

- `scripts/ops/lib/ops_exec_guard.ps1` 신규: PS 5.1, UTF-8 BOM. 대상 형식/운영 호스트 차단, 시험 바이너리 Application·디렉터리 allowlist 및 시스템 경로 차단, 1-SSH 실행, DryRun 메타데이터, KST 시각, no-BOM UTF-8 저장.
- `scripts/ops/lib/ops_exec_guard.sh` 신규: LF. Windows 경로 cygpath 변환 실패 시 거절, fake ssh 디렉터리 확인(심볼릭 링크 거절), 시험 운영 호스트 차단.
- `scripts/ops/report_forward_weekly_prod.ps1` 수정: 공용 함수 적용·DryRun 추가, UTF-8 BOM 유지. 기존 원격 본문(SQL·READ ONLY·ROLLBACK·보호 522..587 이중 제외·출력 헤더 포함) 불변.
- `scripts/ops/test_ops_exec_guard.ps1` 신규: UTF-8 BOM, 단위·회귀 및 전체 PS 5.1 파서/BOM 검사.
- 본 증적 신규. 그 외 파일은 수정하지 않았다.

## 검증 결과

실행: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ops/test_ops_exec_guard.ps1`

최종 **23 PASS / 0 FAIL**, 종료코드 0, Windows PowerShell **5.1.26100.10248**. 실제 SSH 0회, fake ssh 호출도 0회(호출 시 marker를 남기는 임시 ssh.cmd로 DryRun/거절 경로 검증). Git Bash에서 호스트 차단·시스템 ssh 거절·가짜 PATH·Windows 경로 변환 성공/실패 시험 통과.

`scripts/ops/*.ps1` 및 `scripts/ops/lib/*.ps1` 총 **47개**, 한글 포함 **47개**, 최종 BOM 누락 **0개**, PS 5.1 파서 오류 **0개**. 첫 실행에서 기존/병렬 파일 `check_strategy_usage_readonly.ps1` BOM 누락 1개를 분리 보고했으나, 최종 실행에서는 병렬 파일 갱신으로 누락 0개였다. 이 작업은 해당 파일을 수정하지 않았다.

`git show HEAD:scripts/ops/report_forward_weekly_prod.ps1`의 원격 here-string과 현재 원문을 LF 기준으로 비교하여 동일함을 확인했다. 본문(끝 개행 제외) SHA-256:

`7fc383d1c805ee842063950b65caf49baaab19ed2e5b111bdcd97e51525d8643`

동일 해시를 회귀 테스트에도 고정하여 SQL·출력 본문 변경을 검출한다.

## 한계

- `ReadOnly=$true`는 호출 계약이며 임의 Bash 코드의 읽기 전용 의미를 증명하지 않는다. 이번 연동은 기존 READ ONLY/ROLLBACK SQL을 그대로 보존했다.
- 실제 SSH 실행·원격 UTF-8 출력·원격 임시파일 동작은 운영 접속 금지 범위에 따라 미검증이다. DryRun과 실행 전 거절 경로만 검증했다.
- PowerShell 시험 호출 시 `CAT_OPS_TEST_MODE=1`, `CAT_OPS_TEST_BIN_DIR`를 가짜 바이너리 디렉터리로 지정한다. `-TestMode`도 같은 호스트/바이너리 검사를 강제한다. Bash 호출자는 세 공용 함수를 실행 전에 모두 적용해야 한다.
- 기존 다른 운영 스크립트는 변경하지 않아 이 가드가 자동 적용되지 않는다. 운영 반영/실행 승인은 이 로컬 구현 결과와 별도다.