# 통합 후보 최종 회귀·LF jar 완료 — 운영 미반영

**bf2514f5a 최종 로컬 검증 수용.** 전체 회귀15:37:59~15:59:33 KST rc0, LFjar15:59:42 rc0, 후속 비교15:59:43 완료. 실행 전후 HEAD/작업트리 불변. 운영 환경변수 제거·offline 실행, PG 조건부147건은 건너뜀이며 성공으로 세지 않는다.

| 항목 | 결과 |
|---|---|
| 전체 시험 | 2066 = 성공1919 + skip147, 실패/오류0 |
| 모듈 | core306(성공299/skip7), exchange11성공, strategy116성공, web1633(성공1493/skip140) |
| b2 대비 | 신규23건(생성방어18/진단5) 추가, 기존 skip147 유지 |
| 네트워크 감시 | 설치true·211클래스·blocked_external_attempts0; JNDI권한점검3/자기인터페이스84는 별도 |
| 리소스 | 97개 LF·CRLF0·고정블롭불일치0 |
| jar SHA256 | b291fc79b9b76217036d25d4289a3994223809503917927d4d8c72aaeaae5c59 |
| JARM | dcab6379f3dca24d91dfd00802cf0077601c61a50cb517277786548c6b902f91 |
| JARN | 기준933 → 후보936 |
| jar 차이 | 변경11·추가3·삭제0. DynamicTradingService/LiveTradingService 및 내부 클래스, InsufficientCandleTally/Cause, ReservedStrategyInputs만 |
| frontend | 운영43e13c76 대비차이0,재빌드0 |

실제 jar는 `D:/tmp/cat-input-integrity-20261203/web-api/build/libs/web-api-0.1.0.jar`에 있다. 저장소에는 jar·전체회귀원문·원본XML아카이브를 올리지 않았다. `public/validation.json`에 테스트/원본보존 해시·클래스별 차이·검증 결과를 공개했다. 체크섬이 있는 로컬 원본이 새 체크아웃에 자동 포함된다고 주장하지 않는다.

다음 배포에서는 새 이미지와 고정 실행 출처, 현재 handover 출신 감시의 다음 인수 경로를 준비해야 한다. **이번 검증 완료만으로 운영 배포·재기동·임대 부여가 실행된 것은 아니다.** 현재 b2의 실제 거래와 감시는 유지한다. 검증을 불필요하게 반복하지 않는다.
