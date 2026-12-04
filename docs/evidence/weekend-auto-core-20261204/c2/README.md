# C2 고정 운영 소스 조사 — 가설과 실제 경로 구분

bf2514f5a의 실제 DynamicTradingService 메서드와 RealtimeProtectLines를 git show로 추출해 javac17로 실행했다. 시각·저장소·매도·알림은 대역이고 Spring/DB/거래소는 기동하지 않았다. JVM SecurityManager로 connect/exec를 거절했다. 소스 해시는 result.json에 있다.

300→280(손절) 또는340(익절)→300→같은 발동가격을5초 안에 보내면 매도 대역 false 뒤 보호선 캐시가 비어 재통과 호출이1회로 남는다. 최종 before/candidate는 같은 기대2이며 before는 exit1, 가설 패치는 exit0이다. 지속발동 유계·5초후 점검·성공뒤 중복없음·낡은/비가격 SL기록없음도 대역으로 확인했다.

**가설 패치는 미채택이다.** 실제 executeSell false는 size0/이미 CLOSING·CLOSED 등이고, 실제 markClosingWithSellIntent는 marked=true 뒤 의도/비동기실패를 처리한다. HYPOTHETICAL-NOT-ACCEPTED.patch는 실제 제출실패 뒤 OPEN복원 경로를 해결하지 않으므로 적용/이미지/배포에서 제외한다. 초기 기대를 다르게 둔 방법확인 회차는 성공근거로 쓰지 않았다.

H2_NEW_TEST.java.fragment와 prepare_h2.py는 고정 운영 소스를 자기 소유 임시폴더에 풀고, 기존 H2·실제 주문엔진·기존 NetworkIsolationExtension으로 명시적 거래소거절→FAILED→OPEN복원→새 보호선통과를 검증한다. 기존 다른 작업 사본·DB·컨테이너는 건드리지 않는다. 실제 거래소/알림/WS는 대역이며 Gradle은 offline이다. 결과는 h2-before-build.txt와 후속 결과에 기록한다.

### 주말 C2 추가 확인 — LIVE 롤백과 DYNAMIC 캐시 경계

고정 소스 `bf2514f5a`로 분리한 자기 소유 임시 작업 트리의 H2 시험에서, 명시적 거래소 거절 후 LIVE 주문이 `FAILED`이고 포지션이 `OPEN`으로 복원됐는데도 보호선 캐시가 이미 비어 있고 `rtStopLossLastCheckMs`가 남아 복구 직후 첫 신선 시세가 SL 점검 없이 throttle에 막히는 반례를 재현했다. actual handler를 두드려 `lastSlCheckAt` 갱신 여부로 판정했다. 동일한 pinned source에서 수정 전 7개 중 3개 실패(LIVE 실패 복원, DYNAMIC 실패 복원, 부분체결 잔여분 확인), 후보 두 개 적용 뒤 7/7 통과·skip0이다. 별도 `C2_REVIEW_RESULT.json`이 XML·소스·후보 패치 해시를 기록한다.

새 후보는 `rollback-protection-live.patch`에서 확정 `FAILED`/`CANCELLED` 복원 후 DB 커밋 때만 LIVE 코인의 transient throttle을 비운다. `rollback-protection-dynamic-bounded.patch`는 DYNAMIC no-order/확정 실패와 확정 partial-fill 잔여분에서는 커밋 후 throttle을 비우고, timeout 복원에서는 표지를 보존한다. 시험은 partial fill 뒤 residual OPEN 잔량의 새 SL 점검과 timeout 복원의 marker 유지, LIVE 트랜잭션 롤백 시 marker 유지까지 대조했다. 보존 주문 상태·매도 전략·손절률·5초 주기에는 손대지 않았다.

이 패치들은 검토 후보이며 채택/제품 원문 수정/이미지/배포는 아니다. LIVE timeout·장기 `UNKNOWN`·부분체결 후 외부 거래소 결과·신규 포지션이 이전 전체점검 직후 열린 캐시 공백은 별도 미해결이다. WS/REST 실패 구간의 재현·점검 의미는 `input-sl-review-20261203/README.md` §3의 기존 원문 22시험을 재사용해 구분했다: 이벤트 발행(PUBLISHED)과 실제 `lastSlCheckAt` 갱신은 다르고, 낡음·비가격·실패를 점검 성공으로 세지 않는다. 이번 C2 보강으로 해당 22시험은 재실행하지 않았다.

기존 신선도/REST실패22시험은 input-sl-review-20261203 근거를 재사용한다. ForceRefreshResult 성공과 lastSlCheckAt 갱신은 구분한다. 새 포지션/변경된 보호선이 다음 전체점검까지 캐시에 없는 기존 한계, WS·REST가 모두 실패한 구간의 실제 보호성공 미확정은 유지한다. 현재 브랜치 제품은 운영보다 오래된 기반이므로 구제품을 고쳐 운영후보라고 주장하지 않는다.

## 확인된 실제 반례와 최소 후보

H2 실제 주문엔진에서 거래소 명시적거절→FAILED→청산확인 OPEN복원·세션재결속은 성공했지만,5초 안 새 보호선통과의 lastSlCheckAt가 갱신되지 않아 h2-before.xml 1건이 실패했다. 외부 차단장치 설치=true·차단시도0·skip0. 가설 false-return 패치와 별개인 실제 경로 반례다.

rollback-protection.patch는 reattachRolledBackPosition의 기존 감시코인/재결속 성공 두 경로에서 커밋 뒤 rtCheckLastMs의 해당코인 항목만 제거한다(제품2줄). 기존 runAfterCommit을 재사용한다. 다음 신선한 이벤트가 전체점검과 보호선캐시를 갱신한다. 가격유효성·손절률·전략·5초 기본간격·주문승인·불명주문·정산정책은 그대로다. 복원 트랜잭션이 롤백되면 초기화도 하지 않는다.

직접영향 검증 h2-candidate.xml은24성공/실패0/오류0/skip0·외부차단시도0이다. 새3건은 커밋후즉시점검,롤백후간격보존,UNKNOWN이면CLOSING유지/중복제출없음이다. 기존21건은 정상매도·간격·낡은/비가격·다중보호선 대조군이다. 최초 반례시험은 복원 뒤 신선가격300은 간격 안 거절·280 재통과는 점검을 기대했다. 수정계약은 복원 후 첫 신선가격300부터 점검하므로,시험은 간격표지를 복원 전에 넣고300/280 모두점검 기대하도록 변경했다. 원래 실패 XML/시험fragment는 보존했다. 최종 전체회귀에는 복사된 기존21시험을 제거해 원래 클래스와 중복 실행하지 않는다.

새 포지션 보호선 캐시의 별도 기존 한계는 미해결이다. 운영에서 이 반례가 발생했다는 근거는 없다. 현재 브랜치의 구제품 소스에 운영기점 패치를 억지로 이식하지 않고,고정 bf2514f5a+패치 후보로 검증한다. 실제 설치·배포·운영호출0이다.
