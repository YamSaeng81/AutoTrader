# FD07 — ExitReason 미래값 방어와 V103 롤백 호환성 게이트

2026-12-21 KST 로컬 개발 제출. 기준 HEAD `aaf08bcf`, 독립 워크트리 `w2-fd07-1221`. 운영 SSH·배포·push는 실행하지 않았다.

## 구현

- `ExitReasonAttributeConverter`: `autoApply=false`. 저장은 enum 이름/NULL, 읽기는 trim 후 정상 9종 복원, NULL·blank는 NULL, 미래값은 WARN과 `UNKNOWN` 폴백이다. 변환기에서 DB 쓰기를 수행하지 않는다.
- `PositionEntity`, `PaperPositionEntity`: `exitReason`의 `@Enumerated`를 명시적 `@Convert`로만 교체했다. 매매 실행 로직, Flyway, DB 스키마·운영 데이터 변경은 없다.
- `Fd07ExitReasonCompatibilityTest`: 정상 9종 round-trip·공백·미래값 단위 검증, 실제 H2/JDBC 삽입 후 두 리포지토리 조회, 기존 `PositionRepository.aggregateClosedTradesPerSession()`의 enum 리터럴 비교와 두 매핑의 JPQL 비교를 검증한다. `ENTRY_REJECTED`는 제외되고 미래값은 로딩 가능하다. flush/clear 이후에도 JDBC 원시 미래값은 보존된다. 시험 데이터는 테스트 트랜잭션으로 롤백한다.
- `check_rollback_compat_readonly.ps1`: UTF-8 BOM / PowerShell 5.1. FD08의 `Invoke-OpsRemoteBashReadOnly`, `Save-OpsReportUtf8`를 사용하며 DryRun에서도 대상 검증을 수행한다. `psql -X -q -A -t -v ON_ERROR_STOP=1`, 단일 `BEGIN TRANSACTION READ ONLY`/`ROLLBACK`으로 집계한다.
- 4판 SQL의 새 모드 상태·미결 주문 6종·회계 반영·정리·불일치·실거래 진행·보유·수량/잔액 대조·결정시각 누락 검사를 유지했다. `p.*` 대신 상태에 필요한 열만 조회한다. 보호 세션 #522..587의 손익·수익률·성과는 조회하지 않는다.
- 최신 성공 Flyway 버전은 정확히 `103`, 실패 이력은 0이어야 한다. 두 position 테이블 전체에서 구판 8종 밖의 값과 V103 9종 밖의 값을 각각 센다. `ENTRY_REJECTED`는 구판 집계에만 포함된다.
- 판정 우선순위: 버전/스키마/enum 비호환 → `STOP_INCOMPATIBLE`, 진행·미정산·불일치 상태 → `STOP_ACTIVE_STATE`, 모두 만족 → `ROLLBACK_COMPAT_OK`. 정지된 새 모드 세션의 존재 수(`created`) 자체는 차단하지 않는다. `-q`로 SQL 명령 태그를 숨겨 마지막 SQL 출력은 판정이다.

## 검증 결과

```powershell
./gradlew :web-api:test --tests "*Fd07ExitReasonCompatibilityTest*" --tests "*ExitReasonRecordingTest*" --offline
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ops/test_fd07_rollback_compat.ps1
```

- Gradle: `BUILD SUCCESSFUL in 40s`. FD07 2건 + 기존 ExitReasonRecording 9건 = 11건 통과, 실패·오류·skip 0. H2/Hibernate 6에서 리포지토리 초기화와 기존 JPQL enum 비교가 정상 작동했다. 기존 네트워크 격리 도구의 SecurityManager 폐기 예정 경고 8건은 남아 있다.
- XML 근거: `web-api/build/test-results/test/TEST-com.cryptoautotrader.api.entity.Fd07ExitReasonCompatibilityTest.xml`, `TEST-com.cryptoautotrader.api.service.ExitReasonRecordingTest.xml` (로컬 빌드 산출물, 커밋 제외).
- PowerShell `5.1.26100.10248`: `FD07 PASS`, 실제 SSH 호출 0. 두 파일 BOM·PS 5.1 파서, SQL 계약·단일 읽기 트랜잭션·변경문 부재·성과 열 미조회·8/9종 화이트리스트·V103 기준, DryRun·보고서 저장, 운영 호스트 및 잘못된 대상 차단을 확인했다.
- `git diff --check` 통과. 허용 파일 7개 외 수정 없음.

## 로컬 실행 예시

```powershell
# SQL을 검토 가능한 파일로 저장한다. SSH 연결 없음.
& ./scripts/ops/check_rollback_compat_readonly.ps1 -SshHost localhost -SshUser fd07 -SshPort 22 -TestMode -DryRun -ReportPath "$env:TEMP/fd07-rollback-dryrun.txt"
```

실제 연결은 이 제출에서 수행하지 않았다. 실사용 시 반환 객체의 `Output`과 보고서의 판정을 확인해야 하며, 프로세스 성공 코드만으로 롤백 가능 여부를 판정하면 안 된다. 판정이 STOP이면 복구를 진행하지 않는다. 이 도구는 복구 명령을 실행하지 않는다.

## 출처와 한계

- 구판 실패 근거: [N3 실제 조회](../dec-n3-oldbinary-20261119/README.md). 기존 구판 바이너리 자체는 수정되지 않으므로 현재 변환기의 미래값 방어가 구판에 소급 적용되지는 않는다.
- 고정 안전 체크 출처: [4판 초안 gate.sql](../dec-costbasis-followup-20261119/rollback-gate-v4-draft/gate.sql), SHA256 `134C708A906A0109527B336E9E722A64B5DC6B017E50E900B804B2BBB7C09B93`. 원문과 이력은 수정하지 않았다.
- FD08 의존성: `scripts/ops/lib/ops_exec_guard.ps1`, SHA256 `E07A483E9D215E1EB9E412A771BE41CD85EF84216E18A7AA155561062D85301E` (기준 HEAD에 포함).
- PostgreSQL/psql에서 이 신규 SQL을 실제 실행한 검증은 하지 않았다. PowerShell 검증은 DryRun 및 계약 검사이며 운영 DB 관측 결과가 아니다. 구판 바이너리 재실행, 운영 롤백, 4판의 별도 복구 장부 생성·재검증도 이번 범위 밖이다. `ROLLBACK_COMPAT_OK`는 여기 명시한 상태/enum 호환 조건만 뜻하며 복구 실행 승인이 아니다.
- 미래값은 메모리에서 `UNKNOWN`으로 표현되어 원래 의미를 복원하지 못한다. 읽기/flush 시 원시 값 보존을 검증했으나, 이후 애플리케이션이 사유를 명시적으로 변경·저장하는 경우까지 원문 보존을 보장하지는 않는다.
