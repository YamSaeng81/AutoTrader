# 11-30 읽기 API·프런트 운영 반영 진행

## 검증 판정과 한계

전체 회귀를 성공으로 처리하지 않았다. r2와 r3는 각 1,915건 중 성공1,799·실패1·건너뜀115이며 오류0이다. 실패는 SqlTraceSelfTest 실행 구간에서 네트워크 차단기가 잡은 `ExchangeHealthMonitor.checkHealth → api.upbit.com` 이름 조회다. 다른 시험 스레드의 사건 귀속은 근사이며, 어느 컨텍스트가 실행했는지는 확정하지 않았다. 스케줄러 시험에 health monitor Mock을 추가한 뒤 관련 두 클래스5건은 통과했지만 전체 r3에서도 같은 차단이 남았다. 해당 보완을 완전한 해결로 보지 않는다.

운영 서버의 공개 market/all 조회는 11-30 14:18:33 KST HTTP200·0.092022초였다. 앞선 두 확인은 Windows 인자/줄바꿈 전달 결함이 있어 정상 판정 근거로 쓰지 않는다. 이 정상 응답이 로컬 회귀 전체 성공을 대신하는 것은 아니다. 사용자 운영 테스트 승인과 운영 대리 위임에 따라, 차단된 읽기 상태 점검의 시험 격리 실패를 명시한 채 읽기 API 변경을 운영에서 인수하기로 했다. 신규 주문·한도 증액·시험 생략 성공 표시는 없다.

## jar와 서버 이미지

- jar 빌드 rc0. 시험 사본1144e00f의 제품은12af16c0와 같고 차이는 시험3파일뿐이다.
- SHA256 `6abcadf16b1b231320ccdbfa28f0f797b67f9f7777e74267d4b0f24d4782d734`.
- JARM `23651fe663273ddb87cf5cca3f79bc1c60af312ffd3fcf93e00756a27b1e102a`, JARN917.
- 기존7afb jar 대비 변경7·추가12·삭제0, 전부 클래스. 리소스·SQL·라이브러리 차이0.
- 서버 전용 이미지 `sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d`. 이미지에서 꺼낸 jar 해시/JARM 일치.
- 기존 backend 이미지는 `autotrader-backend:readapi-base-7afb5df5`로 보존했다.

## backend 실제 반영

16:19:23.571220 KST 새 backend 기동, 16:19:42 health UP·trial-cost-cap GET 응답 확인. 서버 Git은 frontend 통합 고정 커밋44ab73de이며 backend 제품은12af16c0다. `.env`·compose 유효 설정·5만원 누적 한도7키·frontend·V96 유지. 반영 직전 REAL 실행·보유·미결·정리0과 누적 원가9,954.18210375원·원가 미확정0 확인. 세션 시작·주문0.

LIVE215/DYNAMIC94 주문 GET과 누적 한도 GET 실제 응답은 서버 전용 기록에 보존했다. 두 주문 목록은 비어 있어 실제 체결 주문 행의 nullable/숫자 직렬화까지 검증한 것은 아니다. DTO 금지 원문 필드 검사도 빈 목록 범위만 확인했다. 합성/격리 PG의 기존 유효성 근거와 구분한다.

## frontend 빌드

r1은 e2e 폴더를 제외했지만 이를 import하는 `playwright.session-detail.config.ts`가 남아 TypeScript 단계에서 실패했다. 운영 frontend는 교체되지 않았다. 실패 기록을 그대로 보존했다.

r2는 별도 전용 폴더에서 고정 Git archive 소스에 `.dockerignore`의 `playwright.*.config.ts` 제외 한 줄만 추가한 빌드 레시피로 실행한다. 화면/의존성/인증 소스는 바꾸지 않는다. 환경 파일은 archive 검사에서 거절하고 인증 build arg를 넘기지 않는다. 최종 결과는 frontend-rollout-r2/result.json 또는 서버 final/error 기록으로 확인한다. 진행 중 자료를 완료로 합산하지 않는다.

## frontend 실제 반영·인수

16:22:43.951459 KST frontend 이미지710131b51c4f로기동·재시작0. 기존frontend는 `autotrader-frontend:readapi-base-9d7f123a`로 보존했다. 16:24:25 인증 후 LIVE215/DYNAMIC94 페이지와 프런트 프록시의 한도·LIVE/DYNAMIC 주문 GET 5경로 모두 HTTP200·API success=true였다. 한도 숫자는 실제 int/float로 직렬화됐고 회원은kind/id 필드의 LIVE215/DYNAMIC94이며 모두 유효하다. 최초 요약기는 필드명을sessionKind/sessionId로 잘못 골라 회원을 빈 사전으로 표시했지만 원문 cap-response.json에서 실제 kind/id를 확인했다.

기동 후 ERROR3줄은 기존거래지원종료/404로분류,다른ERROR0·DB획득시간초과0. 누적확정/보수적원가9,954.18210375원,미확정0,REAL실행0을 확인했다. 이 관측은 당시 읽기/기동 이후 로그이지 연속 사람 감시가 아니다.

16:27 실제 배포 화면을 Playwright CLI로 열어 데스크톱 LIVE215·DYNAMIC94와390px DYNAMIC94를 촬영했다. root가 LIVE/모바일 사진을 직접 열어 확인했다. 첫 브라우저 시도는 검사 문구가 `LIVE#215`인데 실제 제목은 `LIVE #215`여서 시간초과한 시험기 결함이며, 별도 r2에서 실제 제목으로 확인했다. 쓰기 제어 버튼은 누르지 않았다. 임시 인증 상태 파일과 브라우저 쿠키는 사용 후 삭제했고 SSH 터널도 종료했다. 화면 원천은 MSW가 아닌 실제 운영 응답이다. 새 주문의 비어 있지 않은 행·실제 체결/수익성은 이번 검증으로 주장하지 않는다.

초기 관리 문서 갱신은 PowerShell→Python 입력 인코딩 때문에 새 요약 한 줄이 깨져, 원래 본문을 건드리지 않고 그 한 줄을 UTF-8 패치로 바로잡았다. 실패·보충 근거는 보존한다.

## 후속

배포·인증 GET·실제 화면 확인은 완료했다. 12월 SID203은 현재 비회원REJECT/epoch 때문에 그대로 시작하면 안 된다. 이번 반영은 총원금10만원·월 손실4만원 정책을 자동 구현하거나 기존 누적 매수5만원 한도를 새로 부여하지 않는다. 남은 시험 컨텍스트 격리 결함과 Docker 시험설정 제외 레시피의 소스 반영은 후속 개발 대상으로 남긴다.
