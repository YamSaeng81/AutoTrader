# Codex 실제 후속 결과

작성 시각: 2026-12-07T10:37:20.557790+09:00

- 원장 검증 상태: **JAR_READY_FOR_REVIEW**
- 보호 패치 통합 상태: **INTEGRATION_TARGETED_PASS_REVIEW_REQUIRED**
- 운영 배포·재기동·설정·임대·세션·주문 변경: **0**

## 원장 연결판 전체 회귀

소스 `709cfd4d4e0401deca62a7560057cf828eecdab3`. rc=0, 건수 `{"tests": 2121, "failures": 0, "errors": 0, "skipped": 167}`. 실패·오류·skip을 통과에 합치지 않는다.

## LF jar

빌드 rc=0, 파일 `C:\Users\SANGJO~1\AppData\Local\Temp\eval-full-r7-lf-21c169b1ac2747968766e352af6c6791\web-api\build\libs\web-api-0.1.0.jar`, SHA256 `81c85ff4055796f665f0224fe9a6edcf6c1587c2c5798db8af5a5a8b21b05cea`. jar 차이는 jar-comparison.json을 따른다. artifact는 저장소에 넣지 않았다.

## 별도 보호 패치 통합 검증

실행 rc=0, 건수 `{"tests": 73, "failures": 0, "errors": 0, "skipped": 0}`. 별도 소스 사본의 관련 시험이며, 이 통합판 전체 회귀·jar·배포를 완료한 것은 아니다.

## 남은 배포 경계

실제 승계/활성 봉 전환 인수와 12칸 수집 호환은 별도다. 기존 전환 상한·과거 소비 표지·사용자 직접 최초 임대 계약은 그대로다. 현재 소액 운영을 자동으로 중단하거나 재시작하지 않는다. 실패 상태가 있으면 해당 결과를 보존한 채 원인 검토부터 한다.

10:16 운영 읽기와 10시 RED 원문은 ../n03-read-20261207-1000/에 별도 보존했다. 이후 시간 전체를 관측했다고 주장하지 않는다.

SHA256SUMS-prep는 ee061403 준비 체크포인트의 원문 기준이다. 최종 파일 대조는 이 결과와 함께 생성한 SHA256SUMS를 사용한다.
