# FD16 3차 — V103 격리 복구 훈련 + FD08 백업 무결성 연동 (2026-12-21)

상태: **오프라인 자체 시험 66/66 PASS (제출)**. 실제 SSH 0회, 실제 Docker 0회. 실제 컨테이너 복원은 아직 운영자가 수행해야 한다.

## 1. 변경 요약

- `scripts/ops/run_isolated_restore_drill.ps1`(신규): 서버 밖 PC에 둔 평문 SQL gzip 백업 사본을 `--network none`·포트 비공개·일회용 비밀번호 TimescaleDB 컨테이너에 복원하고 다음을 검증한다. SHA-256·.NET GZip 무결성·종료 마커 → TimescaleDB 버전 일치 → `ON_ERROR_STOP=1` 복원 → 단일 `BEGIN TRANSACTION READ ONLY … ROLLBACK` 안에서 V103 필수 14테이블·3컬럼, Flyway ≥103·실패 0, 보호 66세션(#522..587 `id|coin_pair`)이 `forward_config.json`과 일치하는지, FD07 exit_reason 미지값 0, 행 수 집계(성과·금액 열은 조회하지 않음). 컨테이너는 `finally`의 `docker rm -f`로 정리한다. `-DryRun`은 Docker를 0회 호출하고, `-TestMode`는 FD08 `Assert-OpsFakeBinaryInPath`로 실제 docker를 차단한다.
- `scripts/ops/verify_backup_integrity.ps1`(수정): FD08 `Invoke-OpsRemoteBashReadOnly`를 거쳐 SSH 1회로 처리한다. `Assert-OpsTargetSafe`는 시험 모드에서 운영 호스트를 차단하고, `..` 경로는 거절한다. 원격 메타(db_image / db_image_digest, timescaledb_version, pg_version, flyway_latest/failed)는 READ ONLY 트랜잭션으로 읽는다. JSON 리포트는 `Save-OpsReportUtf8`로 저장한다.
- `scripts/db-restore-drill.sh`는 **보존**했다. 이미 검증된 Bash 기준선이므로 리눅스·WSL 운영자가 쓸 수 있는 대안 경로로 남긴다. 새 PowerShell 스크립트는 V103 확장 검증(14테이블·66세션·FD07)을 더하는 상위 집합이며, 두 결과를 서로 대조할 수 있도록 기존 경로를 지우지 않았다(`verify_backup_integrity.ps1:246-247`에서 두 경로를 함께 안내).

## 2. 시험 결과

명령: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ops/test_fd16_restore_drill.ps1`
결과: `FD16 PASS: 66 checks; PowerShell 5.1.26100.10248; SSH calls=0; real Docker calls=0; elapsed=3.89s`

| 구분 | 항목 | 결과 |
|---|---|---|
| A1 | 잘못된 SHA256 / Image / Version / 존재하지 않는 파일 거절 | 4/4 PASS |
| A2 | SHA 불일치, 손상 gzip, 빈 덤프, 종료 마커 누락 → 실패 | 4/4 PASS |
| A3 | 정상 샘플 -DryRun 통과 + JSON 리포트 | 2/2 PASS |
| A4 | verifySql에 성과/금액 7개 컬럼 0건, READ ONLY+ROLLBACK 각 1회, 변경 구문 0건, `--network none`, `-p` 없음 | 11/11 PASS |
| A5 | 가짜 `docker.cmd`(임시 폴더, PATH 앞에 추가, finally에서 원복). 정상 V103 복원: 14테이블·3컬럼·Flyway 103/0·66세션·unknown=0·행수 12항목·JSON·`rm -f`·비밀번호 미노출 | 13/13 PASS |
| A5 | 실패 6종(TSDB 버전, 복원 ERROR:, 테이블 누락, 66세션 불일치, exit_reason=1, Flyway 102) 실패 확인 + 각각 `rm -f` 정리 확인, 허용 디렉터리 밖 docker 차단 | 13/13 PASS |
| B1~B4 | verify DryRun + 리포트, 운영 호스트 차단(대소문자·끝점 포함), `..` 경로 2종 거절, 원격 계약 6종 + FD08 경유 | 13/13 PASS |
| C | 3개 파일 UTF-8 BOM + PS 5.1 파서 오류 0건 | 6/6 PASS |

실제 SSH: 0회(`ssh` 함수를 가로채 호출 횟수 0 확인). 실제 Docker: 0회(TestMode 허용 디렉터리 검사로 가짜 `docker.cmd`만 실행됨을 보장).

## 3. 운영자 실행 절차

1. **백업 무결성과 기준 메타 확보(SSH 1회)**
   `.\scripts\ops\verify_backup_integrity.ps1 -ReportPath docs\evidence\fd16-restore-drill-20261221\backup-integrity.json`
   출력에서 `latest=`, `latest_sha256=`, `[META] db_image_digest=`(없으면 `db_image=`), `timescaledb_version=`, `flyway_latest=`를 기록한다. `[PASS] BACKUP_INTEGRITY_ALL_CHECKS_OK`가 아니면 여기서 멈춘다.
2. **서버 밖 PC로 사본 복사**: 1단계의 `latest` 파일 하나를 개인 보관 경로(저장소 밖)에 `scp`로 복사한다. 복사 후 PC에서 `Get-FileHash -Algorithm SHA256` 값이 `latest_sha256`과 같은지 확인한다.
3. **격리 복구 훈련 실행**(Docker Desktop 기동 필요)
   `.\scripts\ops\run_isolated_restore_drill.ps1 -BackupFile <사본.sql.gz> -ExpectedSha256 <latest_sha256> -Image <db_image_digest> -ExpectedTimescaleVersion <timescaledb_version> -ReportPath <저장소 밖 경로>\restore-drill.json`
   먼저 `-DryRun`으로 해시·마커를 확인한 뒤 본 실행한다. 마지막 줄 `[OK] FD16 V103 격리 복원 훈련 성공`이 나와야 하고, `docker ps -a | findstr fd16-restore-drill` 결과가 0건이어야 한다.

## 4. 남은 한계

- 로컬 Docker 데몬이 기동되어 있지 않아 실제 TimescaleDB 컨테이너 실행과 실제 운영 백업 사본 복원은 검증하지 않았다. 운영자가 위 3단계를 직접 수행해야 한다.
- 가짜 docker는 출력 계약(행 접두사 형식)만 재현한다. 실제 psql 출력 형식, `timescaledb_pre_restore()` 동작, 덤프에 포함된 역할·소유자 참조는 실제 실행으로만 확인할 수 있다.
- verify의 원격 Bash 본문은 정적 문자열 계약만 확인했고, 원격 셸에서 실행하지는 않았다.

## 5. 구현 코드 정적 리뷰 소견 및 후속 반영

| 파일:줄 | 소견 | 심각도 | 조치 상태 |
|---|---|---|---|
| `run_isolated_restore_drill.ps1:84-103` | .NET Framework `GZipStream`은 잘린 gzip의 CRC/길이를 검증하지 않음 | 보완 | **해결** — GZip 트레일러 4바이트 ISIZE(`uncompressed % 2^32`) 대조 추가 |
| `run_isolated_restore_drill.ps1:423` | 임시 비밀번호가 `docker run -e POSTGRES_PASSWORD=…` 인자로 전달됨 | 낮음 | 유지 (`--network none` 일회용 컨테이너, 콘솔/리포트 미노출 시험 확인) |
| `run_isolated_restore_drill.ps1:428-431` | `docker run` 실패 시 `$containerCreated=$false`로 `rm -f` 생략 가능 | 보완 | **해결** — `docker run` 직전 정리 플래그 설정으로 실패 시에도 무조건 `docker rm -f` 실행 |
| `run_isolated_restore_drill.ps1:505` | Flyway `[int]::TryParse`로 점 버전(`103.1`) 오판 가능 | 낮음 | **해결** — `^([0-9]+)(?:\.[0-9]+)*$` 정규식 비교로 보강 |
| `verify_backup_integrity.ps1:131` | `set -euo pipefail`에서 백업 0개일 때 `ls \| wc -l` 실패로 exit 2 조기 종료 | 보완 | **해결** — `find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql.gz' \| wc -l`로 교체 |
| `verify_backup_integrity.ps1:158` | `gunzip -c \| tail \| grep -q` SIGPIPE 위험 | 낮음 | **해결** — `TAIL_LINES=$(gunzip -c ... \| tail -n 10)` 분리 후 `grep -q` 검사 |
| `verify_backup_integrity.ps1:177` | `{{if .Image}}{{index .Config.Image}}{{end}}` 불필요 표현 | 정보 | **해결** — `{{.Config.Image}}`로 단순화 |
| `verify_backup_integrity.ps1:217-242` | DryRun 리포트에 원격 스크립트 본문(`scriptText`) 미포함 | 보완 | **해결** — DryRun 시 리포트 JSON에 `scriptText` 포함 |
| `verify_release_gate.ps1` G8 | FD16 자가시험 게이트 미연동 | 보완 | **해결** — G8 실행 목록에 `test_fd16_restore_drill.ps1` 추가 |
