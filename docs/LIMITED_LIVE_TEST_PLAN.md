# 12월 제한 실거래 시험 — 현재 계획

**12-07 게이트 동시 호출 보완:** Claude 반례 직접 수용, 후보14c8d600은 작업자2/대기열2·대기 포함500ms·취소 대기청구0, 관련20/20 통과·push. scan12 부품11/11·제출해시8/8 확인, 실제 집계/읽기 연결은 미완료. 운영변경0·새 후보 전체회귀/jar는 아직. [결과](evidence/evaluation-gate-queue-20261207/README.md) · [Claude 다음 작업](evidence/evaluation-gate-queue-20261207/CLAUDE_NEXT.md)

**12-07 과거 원문 부품 독립검토 보완:** Claude A~D4반례 직접재현·수용, 새 고정매니페스트/표지 의미 대조 사본5시험(4거절subcase포함) 통과.34개 바이트일치와8개 일부관계/26개 해시만검사를 구분, 전체의미·현재승계 승인아님. 런타임proc/최신성 새부품12/12이나실제수집/러너연결미완료. 운영미변경. [보완](evidence/maintenance-history-fix-20261207/README.md) · [Claude 미완료2항목](evidence/maintenance-history-fix-20261207/CLAUDE_NEXT.md)

**12-07 Codex 핵심 검증 완료:** 후보709cfd4d 전체2121(실패0/오류0/skip167)·LF jar81c85ff4/JARN944·예상 밖 차이0. 별도 보호 패치 통합73/73 통과. 실제 과거 승계 원문34개·8참조/8표지 연결·새5경계 확인, 현재 승계 허가는 아님. 운영 미변경. [최종 결과](evidence/evaluation-full-r7-20261207/RESULT.md) · [C1 실제 원문 연결](evidence/maintenance-history-read-20261207/README.md) · [Claude 후속](evidence/evaluation-full-r7-20261207/CLAUDE_NEXT.md)

**12-07 총괄계속실행:** Claude신규검토를직접읽어미래봉/대기중시계후퇴를EntryClock으로보완,후보53a2f6f8 연결35·추가4/실제PG18 통과. 이전2a 전체회차중단보존,53a 전체회귀실행중. LIVE모드실제열1줄보완은회귀후반례/검증/고정/LFjar자동후속으로실제등록,미완료·미배포. [시계보완](evidence/evaluation-attempt-r5-20261207/README.md) · [현재후속상태](evidence/evaluation-owner-r6-20261207/README.md)

**12-07 엔진연결 실제진행:** 후보2a67c677에서세엔진전략평가·활성봉마감기준·500ms대기예산연결. Gate10/실제보호3/재진입회귀5 경계확인(실패/래퍼제한별도보존). 고정후보전체회귀1회+통과시LFjar1회자동후속을실제실행중,미완료·미배포.09:26운영임대7580실패0·추가주문/보유0. [실행·실패·남은조건](evidence/evaluation-attempt-r4-20261207/README.md) · [Claude후속](evidence/evaluation-attempt-r4-20261207/CLAUDE_NEXT.md)

**12-07 Codex 다음단계 직접완료:** 후보a409c32d는단조cursor/정규봉시각추가,H2 15/실제Java+PG15.17 15 모두통과·임시컨테이너제거. 엔진미연결/미배포,다음총괄은활성봉·엔진평가/보호매도경계연결. Claude는고정후보독립검토만. [구현상태·범위](evidence/evaluation-attempt-r3-20261207/README.md) · [Claude다음지시](evidence/evaluation-attempt-r3-20261207/CLAUDE_NEXT.md)

**12-07 원장독립검토 반영:** Claude5근거작업/블롭일치. Codex후보4ae0d99b에서12자지문·실제세션모드/실행대조·지문/모드가바뀌어도같은실행/봉재청구불가로보완,H2 12/12·격리PG키/8경쟁1성공확인. 엔진미연결·보호경로/풀획득상한/봉단조성미완료·운영반영0. [r2계약·근거](evidence/evaluation-attempt-r2-20261207/README.md)

**12-07 08:33 실제 작업:** Codex영속원장 후보3830c030(신규서비스/V97/직접시험) H2 7통과·격리PG15.17 DDL/동시8요청1성공·컨테이너제거. 엔진미연결/미배포. 과거경보6종은현재94목록밖,현재스캔입력차단AZTEC1확인.08:10주말관측285/오류0정상종료·08:17실거래감시/임대유지. [제품부품·미완료](evidence/evaluation-attempt-core-20261207/README.md) · [실제입력영향](evidence/monday-resume-20261207/README.md)

**12-07 07:59 총괄 재개:** 실제 #203/#94 RUNNING·임대유효7415/실패0·주/보조생존·추가주문/보유/미결0,주말284표본/읽기오류0·입력마지막로그경보만.08:10유한읽기종료전/정상종료미확인. C1 누락소비원문7cd34322 정확회수·C4 보존zip1644=1504+skip140/실패0 직접대조,미배포. [실제근거·다음범위](evidence/monday-resume-20261207/README.md)

**12-04 저녁 core 새문맥 재개확인:** 기존문맥의재편집을보존·복원하고새세션6773f95c가HEAD e685b234/깨끗한트리/20+10통과·체크포인트를읽은뒤미완료C1작업을시작함을확인.이후그새세션재사용·예약활성복귀,구세션done보존.전체승계미완료·운영반영0. [실제복구](evidence/weekend-status-20261204-1852/README.md)

**12-04 저녁 실제 확인·총괄개입:**19:10 임대538실패0·주보조생존/새주문보유미결0·기동한도유지,WLFI입력경보별도/읽기59오류0·주말후속생존.18:50개발재개확인후C1반복실패를직접수정(core e685b234/20+10통과),구문맥재편집보존·통과본복원/새세션체크포인트방식으로전환. 승계전체/운영반영은미완료. [실제결과](evidence/weekend-status-20261204-1852/README.md)

**12-04 사용자 화면 core 사용량 중단:** Codex 개발은정상진행아닌18:49까지제한대기. 예약사전검사를로컬보완해그전IPC/재개0,그뒤동일세션·오류·입력창일치시1회만복구허용(21시험통과). 18:50 실제재개·최신예약상태는미확인/관리자조회·추가push는승인검사사용량제한으로보류. 서버감시중단으로확대하지않음. [근거·조건](evidence/weekend-automation-20261204/QUOTA_RECOVERY.md)

**12-04 16:50 주말 자동개발 실제시작:** Orca Codex/Claude 전용사본·예약2개활성,각5분재개검사/월08시이후신규차단. 두작업자working·busy거절확인. Claude 신뢰확인은사용자가직접처리/원지시중복전송0. 마지막전체상태저장은자동승인검사사용량제한으로미실행·이전실측과구분. [등록·진행·제한](evidence/weekend-automation-20261204/README.md)

**12-04 주말C1 Codex 직접개발 시작:** 같은이전실행 중복승계 방지 부품 후보구현·17/17(12경쟁1성공),승인시각 재검사·실행시각정규화·실패뒤소비유지. 전체실제이력/DB/프로세스 검증과러너연결은미완료·운영설치금지,현전환상한/표지/임대불변. [후보·남은구현](evidence/maintenance-claim-candidate-20261204/README.md)

**12-04 독립검토 수용·Codex 보완완료:** Claude5시험 직접재현/제출3개작업블롭일치. 범위밖watched_defect 거짓값6반례는Codex v2의키존재판정2곳으로수정,새4·파서/손상3·관련131통과/과거5원천출력동일. 운영호출0·재빌드불필요,다음집계v2/Claude주말A2·Codex C1. [직접수정·검증](evidence/watched-defect-review-20261204/README.md)

**12-04 주말 준비 실제 기동:** 월12-07 08시까지Codex70/Claude30 작업큐 작성. 서버읽기관측후속PID2712332/16:23생존대기→토08:40기존종료확인뒤인수→월08:10종료예정,토일10:14/22:14기존보고각1회보존. 임대223실패0·주보조생존/새주문보유미결0. 개발자동깨우기 예약은Orca오류로미등록/열린세션만으로재개보장안함. [실제결과](evidence/weekend-20261204/RESULT.md) · [Claude주말지시](evidence/weekend-20261204/CLAUDE_WEEKEND.md)

**12-04 15:54 제출검토·Codex 직접보완:** Claude 후속57개 작업/블롭 일치·집계33/진입점12/phase28 재현. 추가2반례는Codex 사본에서미확정전파·손상형식보완,최종5+131통과. 임대유효169실패0·주보조생존·새주문보유미결0,현재재기동불필요/다음배포승계는Codex 핵심담당. [검토·보완](evidence/review-ops-next-20261204/REVIEW.md)

**12-04 14:58 실제 확인·다음 작업:** 임대유효63/실패0·주보조생존·새주문보유미결0,관측9/읽기오류0. phase ADMITTING 수정14:24:52·임시파일없음/종료원인미확정·재실행금지. Claude 다음은11칸실제집계→격리진입점시험→부모중단경계후보,현재재빌드불필요. [결과·지시](evidence/ops-next-20261204/README.md)

**12-04 14:51 후속 검토 수용:** e1015f41 체크섬40 작업/블롭 일치, 기존4반례 해소·관련시험 재현. 집계r8/검사기r10/11칸파서 수용; read11 모듈경로 결함은 별도 해시고정 진입점으로 보완해 실제33줄/11칸 정상수집.14:50 임대유효47·실패0/주보조생존·새주문보유미결0,WLFI 입력경보 유지·재빌드불필요. [검토](evidence/review-r7-followup-20261204/REVIEW.md)

**12-04 14:26 사용자 전환 확인:** 실제최초임대14:24:52·유효/갱신3실패0,주/보조생존·새주문보유미결0/기동한도유지.부모없음·phase ADMITTING잔존은별도표기/재실행금지. Claude r7·복구검사기 직접시험재현,로그창공백/손상부여파일 오판정4반례로수용보류·파일전용최소후속지정. [검토·후속](evidence/review-cause-r7-20261204/REVIEW.md)

**12-04 14:18 실제 반영 확인:** bf2514f5a backend f6ef5ba9/기동14:16:51·재시작0,FE/cron/V96/5만원 유지. 인증GET6·실제전환사전34통과,203/94 RUNNING·새주문/보유미결0. 기존감시14:16 PIN_CHANGED 종료·기존표지보존,94는무임대 신규매수차단/사용자1회전환대기. 서버읽기관측2559214→12-05 08:40/22:14보고보존,WLFI입력경보별도. [결과](evidence/input-integrity-deploy-20261204/RESULT.md) · [사용자 실행](evidence/input-integrity-deploy-20261204/USER_RUNNER.md)

**12-04 r9 총괄 개발 수용:** 제출63개 작업/블롭 일치·직접338/338. 차기bf2514f5a용 감시PRODUCT 한 곳 변경·새핀c9cf1cfe 고정. 기존bf 전체회귀·jar 재사용. 서버이미지f6ef5ba9 준비완료, 현재 계획배포 및 실제HOLD/새boot 인수 진행 중. [검토](evidence/review-transition-r9-20261204/REVIEW.md)

**12-03 16시 최종검증/과거원천확인:** bf2514f5a 전체2066=성공1919/skip147·실패0,LFjar b291fc79/JARN936·예상클래스14차이/미배포.기존운영b2유지·16:02감시임대유효305실패0/새주문보유0.과거fallback보존로그00:01:03활성→18실패→34WS재개,원문N03🔴유지.임대227행추가로입증합계20223.453초/범위10:48설명은12:48로정정. [빌드결과](evidence/input-integrity-final-20261203/RESULT.md) · [r5수용·추가원천·Claude후속](evidence/review-cause-r5-20261203/REVIEW.md)

**12-03 14:25 입력·손절 검토 완료:** 현재94대상8중14:01 HOLD7/입력차단WLFI1,이후동일H1중복평가건너뜀7. WLFI과거4결측은13:12자동재조회당시거래소응답에도없던기록과일치/임의보충없음. b2손절신선도·실제점검구분기존22시험해시재대조/성공22,새회귀0.현기동보호경보0·보유0과10시과거🔴영향미확정분리.진단후보는차기통합,현재세션/감시/핀유지. [결과·배포판단](evidence/input-sl-review-20261203/README.md)

**12-03 13:21 사용자 인수 완료:** 새승계감시OBSERVING·주/보조생존,13:20최초임대/갱신2·실패0·HOLD없음.203/94RUNNING·추가주문보유미결0·5만원/기동유지.94매수가능(전략·입력·기타가드필수),같은명령재전송금지.서버읽기관측374380계속/46표본읽기오류0. [실제결과](evidence/handover-user-execution-20261203/README.md)

**12-03 13:10 운영 반영 완료:** b2 backend efec83a5/기동13:10:17·자동재시작0,최종감시핀2aa3670e(원본r3등록호환r8a117건통과).인증GET6·실제승계사전25통과/FE·cron·5만원·V96유지.203/94 RUNNING·추가주문보유0,94는무임대차단/사용자1회실행대기.기존r3표지보존,두번의계획컨테이너재생성·실패기록상세보존. [반영·인수명령](evidence/handover-legacy-r3-20261203/README.md)

**12-03 10:54 서버 이미지 빌드 완료/미교체:** b2 검증jar로 backend이미지efec83a5 rc0·jar/실행기반일치,현재컨테이너/핀/r3불변·임대0. r7전용전송검증만. 다음D6 실제사전읽기·backend교체원문·인계기록고정,보유/미결생기면교체연기. [결과](evidence/execguard-stage-20261203/README.md)

**12-03 10:48 r7 검토·실측:** r7개발수용/미배포,제출57/57·소스10/10·총괄직접78+27+4통과. 기존b2회귀/jar재사용·FE빌드불필요. 실제r3임대유효280/실패0,203/94RUNNING·추가주문보유0·한도/기동유지. 다음Codex D6배포출처·승계기록준비,보유생기면활성화연기/임대사용자직접. [수용·준비조건](evidence/review-handover-r7-20261203/REVIEW.md)

**12-03 Claude 인계 r7 제출:** monitor-r7 handover(정확HOLD4종·adopt출신1회·무보유·승인60분·기존잠금보존·최초부여직전재확인) 280/280, 핀2b3d34d1 미배포. 현재r3 유지, 이번 운영조회0. [제출](evidence/handover-r7-20261203/README.md)

**12-03 계획배포 승계 설계 검토:** 808579a5 방향수용/운영수용전. 기존34시험 통과·추가3반례 보완 뒤 monitor-r6 사본 r7의 handover 구현. 승인60분·정확HOLD4종·무보유·단일인계, 기존잠금/차단보존. 현재r3를 승계구현전에 배포로 끊지 않는다. 이번 운영조회0. [검토·구현 지시](evidence/review-handover-gap-20261203/REVIEW.md)

**12-03 09:50 최종 검증 완료:** b2da889c 전체2,043=성공1,896/실패·오류0/skip147, NET208클래스·외부차단0. LFjar1회 a8214eb1/JARN933, 변경16·추가6 모두 예상 클래스. r5직접27·집계22/9 통과, 기록실패 보류 우회2반례를 총괄r6로 보완해4+27+84+87 통과·핀362267c9 고정/미배포. 현재r3 유지·임대갱신173·실패0·추가주문보유0, 서버읽기관측374380 진행/10:14·22:14 보고보존. [다음 인계 검증](evidence/execguard-final-20261203/CLAUDE_NEXT.md) · [최종결과](evidence/execguard-final-20261203/RESULT.md)

**12-03 08:41 실행확인후보 검토:** b2da889c PG503/H2차이 개발수용·미배포,근거61/61·직접감시21통과. r5최소후속은모든409/503무임대HOLD와집계표시각/범위표시,응답불명뒤동일실행비상1회유지. FE차이0이라재빌드불필요/최종backend회귀·jar는후속고정뒤. 현재r3감시유지·임대유효/갱신42·실패0·추가주문보유0/한도기동불변.유한읽기관측은08:40에192표본/오류0으로종료,실제r3감시는계속. [검토·후속](evidence/review-execcheck-20261203/REVIEW.md)

**12-03 08:24 사용자94인수 실행 확인:** 사용자직접러너실행→08:19최초임대부여/OBSERVING. Ctrl+C는대기러너만종료,주감시282399·보조282703생존/heartbeat신선·lease유효/갱신9·실패0.94신규매수가능상태(나머지가드필수)/추가주문·보유0,203RUNNING0/한도기동불변.재실행·잠금삭제금지,Codex제어·임대부여0. [실제확인](evidence/adopt-user-execution-20261203/README.md)

**12-03 08:00 아침 확인·야간제출검토:** 184표본UP/읽기오류0·추가주문/보유0,203/94 RUNNING·94무임대신규매수차단/43e13c76·5만원유지.22시N03⚪(계획재생성전로그공백)·캔들경보5종/4043·미분류0. BLEND3결측은16:34재조회당시거래소응답에도없음/재개미관측. 후보ee972e9d 방향수용·미배포,집계r2직접22통과/채택·근거원문15줄바꿈보충후23일치. 다음Claude는잠금대기실패검증→감시기expectedStartedAt연결. 서버관측3970272는08:40까지진행중. [검토·다음지시](evidence/review-claude-night-20261203/REVIEW.md)

**12-02 16:40 반영·야간 준비:** 서버43e13c76/FE0eb3f975·BE기존f4ab5abf에최종핀a1d5895c 적용,16:32재기동·재시작0/인증GET6·5만원/V96/cron유지. BLEND H1결측3칸 입력경보OPEN별도보존·해당평가차단/신규매수해제0. 서버읽기관측3970272 실제시작→12-03 08:40/22:14보고장부보존,이전관측검증후종료. adopt-r2서버폴더(원문은r3결합판) 등록18조건통과·준비만/임대부여0. Claude[야간지시](evidence/ui-adopt-rollout-20261202/CLAUDE_NIGHT.md),아침08:30[새읽기](evidence/ui-adopt-rollout-20261202/read_current.py). [실제결과](evidence/ui-adopt-rollout-20261202/RESULT.md)

**12-02 adopt-r3 총괄 수용:** 제출43/43 작업·블롭 일치/직접 총괄재현1·새경계14 통과. UI43e13c76 최종build근거 재사용,결합 감시PRODUCT만43으로 맞춘 최종핀a1d5895c 패키지 고정(서버미전송/미적용). 다음은Codex 운영반영준비→새기동인수·등록→사용자러너1회.15:23실제203/94 RUNNING·추가주문/보유0·94무임대매수차단/관측50·실패0. [수용·최종출처](evidence/review-adopt-r3-20261202/REVIEW.md)

**12-02 15시 Claude adopt-r3 제출(검토 대기):** 각 자동 stop/emergency POST 직전 인수 실행 재확인(다름·읽기불명=무청산 HOLD, fallback/비상정지로 안 바뀜), `pair_monitor` 최소 수정. 총괄 반례 수정 전 FAIL→후 OK, 새 경계14·기존 70+87 통과. 새 핀`d57aa6b1…`, 운영 미적용. [제출](evidence/adopt-exec-guard-20261202/README.md)

**12-02 15시 adopt-r2 검토:** 제출57/57·총괄 기존반례4/4 해소·UI43e13c76 최종build1회rc0 수용. 정지 확인 대기 중 사용자 재시작 뒤 새 실행에 emergency-stop을 보내는 합성 반례1건 재현,감시 운영반영보류·제어 POST 직전 실행확인 후속지정.14:56실제203/94 RUNNING·새주문/보유0·94무임대신규매수차단,읽기관측44/실패0.핀/기동/한도불변. [검토·Claude 후속](evidence/review-adopt-r2-20261202/REVIEW.md)

**12-02 14:16 adopt/UI 검토:** 제출65항목 일치·방향개발수용/운영수용보류. 총괄 새반례4건: 실행시작변경+watchdog/cap stale에서stop발생,실제제어조상누락,빈lease대상사전통과. UI모순/중복응답·시계후퇴보완필요.404세건은같은task-1 Catchup흐름로그로출처확인·현행유지/DB추가조회0.14:10 203/94RUNNING·새주문/보유0/무임대매수차단·관측35/실패0. [검토·다음지시](evidence/review-adopt-ui-20261202/REVIEW.md)

**12-02 12:46 사용자94재시작 확인:** 94 REAL/RUNNING 시작12:42:47·신규주문/보유/미결0,203 RUNNING0·한도/기동불변. 임대valid=false/갱신0,준비된감시run-once/pid없음→신규매수차단. 기존start/takeover를우회하지 않고 사용자시작세션 인수경로→UI임대상태표시를Claude 새우선으로지정. 서버읽기관측3799800유지,제어/임대부여0. [근거·새지시](evidence/dynamic94-manual-restart-20261202/README.md)

**12-02 11:24 운영 반영·인수:** 48f44109/BE f4ab5abf·FE43a1daa1 11:12기동/이후재시작0,인증GET6·임대보호94만/무임대·V96·5만원 유지. 기존404마켓3경고 포함 인수,원문N03🔴유지. 203 RUNNING 주문0/94 STOPPED 보유0. 새 서버 읽기관측PID3799800→12-03 08시/22:14보고보존,94 감시 패키지는 준비만(임대부여/시작/주문0). [실제결과](evidence/review-runner-lease-20261202/RESULT.md) · [다음 Claude](evidence/review-runner-lease-20261202/NEXT_CLAUDE.md)

**12-02 Codex 인수·최종 검증:** Claude 중단 중 러너 보완53항목 인수/직접79통과, 시작 승인 전 예외·보조 감시 추가3반례 보완. GRID 거동7개 변경에 규칙v5를 적용한48f44109 전체2025=1890성공/skip135·실패0,LFjar/FEbuild 성공. 배포 원문 준비·실제 반영 전. 10시N03 원문🔴 유지/WS복구 확인,10:37 읽기 관측 PID3776214→내일08시. #203 RUNNING0/#94 STOPPED0·5만원유지. [검토](evidence/review-runner-lease-20261202/REVIEW.md)

**12-02 09:34 통합 검토:** 제출70/70 대조, 제품 lease/HISTORY 방향 수용·미배포. runner lease 설정 전달과 최초 부여 후 시작, 인수/기동 변경 시 무임대·자동 청산0, ID 범위 파서 보완 뒤 최종 통합 검증. compose4줄/grace900/정책 manifest 핀 채택. 203 RUNNING 주문0·94 STOPPED 보유0/핀·한도 불변. [검토](evidence/review-lease-integration-20261202/REVIEW.md) · [Claude 지시](evidence/review-lease-integration-20261202/CLAUDE.md)

**12-02 08:57 후속 검토:** 제출55/55 작업·블롭 일치, R1/R4·복합GRID/STRICT 개발 수용·미배포. #203 RUNNING 주문0/#94 STOPPED 보유0·한도/이미지 불변, 아침 관측 생존. 다음은 HISTORY NULL 차단·제품 lease(TTL90초/새기동 무임대) 구현→통합 후보 직접 검증→총괄 전체검증·배포·94재개 인수. GRID 후보의 의도적 실패 시험은 통합 전 특성 회귀로 정리. [판정](evidence/review-claude-followup-20261202/REVIEW.md) · [다음 Claude 지시](evidence/review-claude-followup-20261202/CLAUDE.md)

**12-02 아침 회수·후속:** 야간 179회 관측·읽기 실패 0, 00:01 health DEGRADED 1회 후 다음 시료 UP. 22시 N03는 배포 전 로그 공백으로 ⚪ 유지. 08:09 #203 RUNNING/#94 STOPPED·보유/미결 0·한도/이미지 불변. 서버 PID3700058로 10:30까지 관측하고 10:14 보고·장부 보존. 후보 근거59/59 확인, API dea4/화면 cdd 개발 수용·미배포. 자정 대조의 정상 진행 중 오청산 반례·재부팅 공백·GRID 영향·집계 결측을 보완한 뒤94 재개 판정. [검토·다음 지시](evidence/review-claude-overnight-20261202/REVIEW.md)

**12-01 전략 정리 방향 추가:** [전략 검토·폐기 계획](STRATEGY_REVIEW_PLAN.md)에 전체목록→입력/구조/실행/비용/유지비검토→유지·관찰·제외·보완·폐기·코드삭제 단계를고정.폐기필요시실제코드정리,실제거래/손실이력보존.야간은94감시/집계뒤전략목록·203/94구조검토우선,이번운영변경/전략삭제0. [Claude 지시](evidence/strategy-review-order-20261201/CLAUDE.md)

**12-01 12월 운용 계획 확정:** [月계획 §5](DECEMBER_SMALL_LIVE_PLAN.md#5-12월-실제-운용과-원인-진단-계획12-01-추가)에 고정203+동적94 병행·감시/전략/승인/체결/정산 분리·주간 단계와 표본 한계를 반영.203체결은94재개 선행조건 아님.현재94 STOPPED/새연속감시검토전 재시작0.5만원한도유지,Claude 야간우선순위를 연속감시후보→파일원인집계→기존개발로 조정. [추가 지시](evidence/dec-parallel-operations-20261201/CLAUDE.md)

**12-01 17:05 운영 반영 완료:** 삭제보호backend4af5bf6c·모의이력FE46e78907/서버Git46e78907,이미지1c25538f·caadedb6/17:04기동·재시작0.인증GET5경로·실제화면인수.#203운용유지/#94종료유지·한도/사용액/env/compose/cron/V96불변.서버관측3233229 실제시작→12-02 08:00/22:14보고보존,Claude는독립후보3작업/08시인계. [반영 결과](evidence/deleteguard-deploy-20261201/RESULT.md) · [야간 지시](evidence/overnight-order-20261201/CLAUDE.md)

**12-01 #94 기한 종료 확인:** 서버16:34:50 COMPLETE/gatePASS를16:53회수. SOL매수1·강제청산매도1·잔량0/현금대조일치,현금변화−63.71595169원. #203 RUNNING/주문0,누적매수확정15,456.93132836원·5만원보호유지. 감시종료/오류0,새backend/frontend배포출처준비로진행가능. [종료 근거](evidence/pair94-complete-20261201/README.md)

**12-01 모의 이력 보완 수용:** 46e78907 F1~F3 코드·캡처 직접 확인, 제출 근거14/14 작업·블롭 일치. 총괄 FE build1회 rc0/35페이지·소스불변. 기점 대비 FE9경로(제출7개 정정), backend회귀·jar 반복0/운영반영0. 기존94 종료·대조 뒤 배포 출처 준비. [수용 결과](evidence/review-paper-history-guard-20261201/REVIEW.md)

**12-01 Claude 모의 이력 F1~F3 보완 후보 제출(프런트만, 운영 접속·배포·삭제 0, 검토 대기):** `46e78907`(1cf01b83 위). 한 판정 함수로 표·카드·선택·버튼·클릭 직전 검사 통일, STOPPED만 정지·청산 대기 별도 배지·기타 '상태 미확인: 원값', 계약 필드 누락·충돌은 요청 불가. 조회 실패/갱신 실패를 빈 이력과 구분하고 잠금, 금지 행이 섞인 선택은 명시 거절. tsc·eslint 통과, 새 경계 합성 시험 10+대표 3 = 13/13, 삭제 호출 0. backend 회귀·jar·FE build 반복 안 함. 캡처 육안 확인은 못 함(도구 제한). [근거](evidence/paper-history-guard-20261201/README.md)

**12-01 모의 이력 UI 검토:** 1cf01b83 FE6파일·근거12/12,대표캡처2장직접확인/가독성개선. 청산대기행선택·삭제활성/불명상태종료표시/조회실패빈이력변환경계로운영반영보류,동일페이지최소후속지정. backend4af5bf6c 검증유효/회귀·jar반복불필요.13:54 203/94 RUNNING·SOL1보유·누적불변/감시생존. [검토·Claude지시](evidence/review-paper-history-ui-20261201/REVIEW.md)

**12-01 13:36 최종 검증 완료:** 통합4af5bf6c 전체1,973=성공1,850/실패·오류0/skip123·NET-GUARD202클래스/외부차단0. FEbuild1회·LFjar1회성공, jar b43770de/JARMb21cea14/JARN921·운영대비20변경/4추가 모두8Java제품파일의클래스. 운영미반영,203/94 RUNNING·94 SOL1보유/누적확정15,456.93132836원. 기존94종료대조뒤반영준비,시각만으로진행안함. [최종결과·후속](evidence/review-delete-guard-final-20261201/RESULT.md)

**12-01 13:08 실제 SOL 매수 확인:** #94의12:05 BUY1 FILLED·SOL0.05547150 OPEN/거래소수량일치·반영대기/정리0·WS구독정상. 확정누적15,456.93132836원/보수상한15,467.93210375원(5만원이내),#203 RUNNING/주문0. 삭제보호후보c346에총괄PAPER동시시작3줄보완·기존시험격리/Docker제외를연결한4af5bf6c로13:14전체회귀1회진행·FEbuild성공. 운영미반영/#94기존감시유지. [검토·체결·검증](evidence/review-delete-guard-final-20261201/REVIEW.md)

**12-01 삭제보호 검토:** 471b50e9 근거13/13·후보5ab4c7b6 범위23파일확인. REAL삭제/reset차단·장부강제종료제거 방향수용, 운영반영0. 모의단건HTTP계약·DELETED시작거절·실제PG잠금/bulk롤백을 통합전후속으로지정. 11:49 203/94 RUNNING·추가주문0·누적불변/감시생존. [검토·Claude지시](evidence/review-delete-guard-20261201/REVIEW.md)

**12-01 정리 후보 검토:** b4c543c4 근거11/11·FE8bba0079 5파일범위확인. 분류/이력분리방향수용·삭제/배포0. REAL 삭제·LIVE/PAPER 초기화·보존PAPER삭제 서비스차단 후보를 우선 Claude 후속으로 지정, PAPER CLOSING 미보호 정정요청. 11:06 203/94 RUNNING·94판단14/추가주문0·감시생존/누적불변. [검토·후속지시](evidence/review-cleanup-prep-20261201/REVIEW.md)

**12-01 10:33 실제 병행 시작:** r2 SQL 수용·실제 사전 읽기 통과 후 실행사본 epoch타입1줄 보완10243317로 #94 시작1회. 10:33:37 #203/#94 RUNNING·추가BUY0·누적9,954.18210375/5만원·감시/보조감시 생존. 서버 pair94-20261201-r1, 최대약16:34 #94만 청산정지, #203 유지. 종료/수익성 완료 아님. [실행·회수](evidence/review-pair-monitor-r2-20261201/STARTED.md)

**12-01 병행 후보 검토:** 6c258328 체크섬15/15·직접합성38/38 확인. NULL 소유 주문/포지션 집계 누락 반례로 #94 시작 보류, SQL 소유 분류와 새 PG 경계만 Claude 보완 필요. 6시간/23시 이전 종료 방향·전체5만원 유지, #203 실제 체결은 선행 조건 아님. [검토·후속지시](evidence/review-pair-monitor-20261201/REVIEW.md)

**12-01 08:44 확인:** F1 rc0·휴대폰 실제 수신/오늘 대응 가능 사용자 확인. 서버 F2 단일 작업2700798은08:50창 대기, 후속2702711은F2 성공 뒤 점검 기대값 전환·첫F3 읽기 대기. 현재 시작 완료 아님. DYNAMIC94 STOPPED 유지·병행 감시 준비 후 별도 인수. [실행 상태·중복 방지](evidence/dynamic-dec-prep-20261201/START_HANDOFF.md)

**12-01 동적 준비:** 사용자선택은기존DYNAMIC94·1만원. 08:19실측STOPPED/가용1만원/주문·보유0·CMIV2 H1/상한5,500/BTC·ETH제외유지. 新3만원/BREAKOUT생성·설정변경없음. 203과병행할새감시후보가필요하며94아직재시작안함. 예정08:30F1전용작업2694329준비·F2비활성. [구성·Claude병행감시지시](evidence/dynamic-dec-prep-20261201/PLAN.md)

**12-01 08:09 실제 확인:** 야간배치07:55정상종료·182/182관측UP/무거래/사용액불변. 현재운영44ab·양컨테이너기존이미지/재시작0·SID203CREATED/주문보유0. 누적9,954.18210375/5만원·계좌KRW55,843.27272433/BTC0. 22시원문⚪계획재생성로그공백유지·밤ERROR7은설치P_IO7/7/DB획득timeout0. 당일F1/F2미실행·휴대폰미확인. 새Claude야간제출미확인. [아침 근거](evidence/morning-status-20261201/README.md)

**11-30 야간 지시:** 내일08시까지 Claude는아침실행출처검사·파일전용야간결과판독·12월기록서식순으로로컬준비. 운영은Codex단일담당/기존서버관측만유지,새배포·주문·시작예약없음. 당일F1/휴대폰확인전Go아님. [야간지시서](evidence/overnight-order-20261130/README.md)

**11-30 17:56 최종 회귀 통과:** Telegram컨텍스트수명보완69290abe 전체1,914=성공1,799/skip115·실패/오류0·NET-GUARD설치/외부차단0,제품차이0·재빌드/재기동0. F1은기록안전LF보충원문서버준비완료·미실행. Docker제외수용/뉴스분류설치보류. [최종결과](evidence/review-claude-followup-20261130/RESULT.md)

**11-30 17:45 Claude 후속 검토:** 제출61항목체크섬일치. F1기록실패4곳보완·직접12/12·운영가정5/5일치·LF원문서버구문3/3, F1/F2미실행. Docker제외/시험수명보완개발수용·N03분류설치보류. Telegram컨텍스트보완69290abe의최종회귀17:36진행중·jar/재기동없음. [판정·채택F1출처](evidence/review-claude-followup-20261130/REVIEW.md)

**11-30 16:40 준비 후속:** 사용자 명시승인 뒤 SID203을 누적시험 회원에 추가·epoch2026-10-30T04:16:58Z로 정합화, 같은backend이미지16:36 재기동·회원3개유효. 5만원/prior/사용액불변·203CREATED/주문0. 읽기전용서버배치2211714 실제실행·내일08시까지유한관측. 오늘10시N03 원문🔴뉴스미분류1 유지. F1새출처/최종S·당일시작판정은미완료. [운영 준비·Claude 지시](evidence/dec-readiness-20261130/README.md)

**11-30 16:27 실제 반영·인수:** 고정44ab73de(backend제품12af16c0), backend7b936521·frontend710131b5 반영·재시작0. 인증 GET 5경로200·실제 브라우저 LIVE215/DYNAMIC94 및390px 화면 확인. 누적9,954.18210375/50,000원·REAL실행0. 전체회귀의 외부 상태 점검 차단1실패는 유지하며 성공으로 세지 않음. [반영 근거](evidence/review-read-api-12af16c0-20261130/DEPLOY_RESULT.md)

**11-30 통합 검토 후속:** frontend44ab73de 개발수용/근거21항목일치.읽기API12af 첫회귀1실패(BTC양성대조빈결과)로jar중단,제품불변의시험키보완532d321a+충돌재현4/4 후새전체r2 진행.운영반영/새실매매0.기존운영7afb/누적시험5만원유지. [검토·최종검증](evidence/review-frontend-44ab73de-20261130/README.md)

**11-30 아침:** DYNAMIC94는11-29 23:25 기한에BUY0/SELL0·COMPLETE/gatePASS/현금잔량일치로종료.07:55회수배치완료·08:08원가9,954.18210375원/5만원·미확정0·REAL실행0.전날22시N03은계획재기동전로그미확보로⚪(정상아님).읽기API12af16c0 개발검토수용·LF전체회귀진행/성공때jar1회,frontend913f와DTO/주문/한도연결은후속후보.운영반영/새매매0.12월203시작전비회원REJECT/epoch정합필요. [현재 결과와 다음 작업](evidence/review-read-api-12af16c0-20261130/README.md)

**11-29 19:26 실제 반영/가동:** 누적한도제품7afb5df5·이미지0368f867로19:12:26 backend만재기동·V96/frontend유지·7환경/활성로그확인. 회귀1,896=성공1,784/실패0/skip112·LFjar1회/JARN905. LIVE215무거래정상종료후 DYNAMIC94를19:23시작·19:26 RUNNING/실제다수코인판단/BUY0·누적9,954.18210375원/5만원. 최대약23:25유한서버감시. WS는OPEN보유전용/무보유구독0유휴정상. 12월203시작전현재비회원REJECT설정정합화필요. [반영결과](evidence/review-trialcap-20261129/RESULT.md) · [동적실행/회수](evidence/dynamic-guarded-20261129/STARTED.md)

**11-29 19:00 검토 진행:** trialcap7afb5df5 구조 수용·근거14/14·표준Spring환경 연결3/3. 후보 전체회귀1회 실행 중(18:48시작), 동일SHA LF 전용 사본 준비·회귀성공 때 jar1회. LIVE#215 19:00 RUNNING/BUY0·누적9,954.18210375원, DYNAMIC#94 CREATED. 반영은 이미지/원가검증·LIVE정상종료 뒤 backend만. 시험비회원REJECT는SID203도막으므로12월시작전별도정합화필요. [검토/진행](evidence/review-trialcap-20261129/README.md)

**11-29 DYNAMIC 누적 한도 제품 후보(Claude 제출, 운영0):** 1b719645 위 `candidate/trial-cost-cap-1b719645`=7afb5df5. `reserveForBuy` 계좌 잠금 안 ①-4에서 등록 회원 LIVE/DYNAMIC 수명 BUY 행 상한+외부 선행 원가+신규×(1+수수료율)>상한이면 거절, 매도 비복원·무체결 입증만0. 설정 `trading.trial-cost-cap.*` 전부 빈 값=기존 동작. 격리PG 후보7/7·단위5/5·기존 예약 시험46/46, 같은 시험 기점은6/7 실패(초과 승인 재현). 전체 회귀/jar/배포/재기동 미실행·수용 대기. [원문·한계·반영안](evidence/trial-cost-cap-candidate-20261129/README.md)

**11-29 18:21 실제 LIVE 가동:** #215 RUNNING·감시/보조감시 준비 확인, 최대약21:22까지 자연 신호/청산 관측. 누적 원가9,954.18210375원/5만원·BUY0·미확정/차단0. 기존 ETH는 실패 이력 보존 후 CLOSED_ABORTED_NO_EXPOSURE로 비용 일치 인계. DYNAMIC#94는 CREATED 유지, 제품 누적 한도 보호 후보 필요. [실제 진행/회수](evidence/live-monitor-reviewed-20261129/STARTED.md) · [검토/Claude 지시](evidence/review-monitor-2dc83e33-20261129/README.md)

**11-29 18:17 실제 확인/총괄 검토:** ETH#214 무거래 정상 종료·gate PASS, 다음 사례는 추가 CREATED#215/#94와 옛 단독 전제 충돌로 POST 전 중단. 전체 COMPLETE 아님·프로세스/미결/보유/정리0. Claude2dc83e33 원문19/19 확인, 총괄 새 사본에서 감시 기록·최초heartbeat·게이트rc 보완12경계 통과. `CLOSED_ABORTED_NO_EXPOSURE` 비용 인계 뒤 LIVE#215만 시작 준비, DYNAMIC#94는 내부 누적 한도 보호 전 시작 보류. [검토/Claude 후속 지시](evidence/review-monitor-2dc83e33-20261129/README.md)

**11-29 감시·종료 실행안 제출(Claude, 운영0):** #215·#94용 단일 누적 비용 집계(외부 선행+DB의 REAL 매수 전체, 미확정은 5,600 최악값), ETH 인계 확인 전 시작 거절, DYNAMIC 반복 매수 감시·종료·다중코인 잔량/현금 대조, LIVE#215는 v4 게이트 동일 사본으로 연결, 결과표. 합성100/100·격리PG(V96)25/25. 앱 밖 정지만으로는 감시 공백·재기동·정지 실패 때 한도를 보장하지 못함 → 예약 잠금 안 누적 한도 제품 변경 제안(미구현). 실행은 ETH final 뒤 Codex 1회. [원문·한계](evidence/live-dynamic-monitor-20261129/README.md) · [절차](evidence/live-dynamic-monitor-20261129/RUNBOOK.md)

**11-29 사용자 결정:** 지금부터 소액 실전매매 검증 단계로 운용. 누적 매수+수수료5만원 유지·매도대금 재사용 한도 복원 없음. ETH#214 실제RUNNING/추가BUY0(14:49확인), 추가#215/#94는CREATED. 단일 비용 집계를 유지하며 동적 반복진입/종료 감시 연결 후 순차 시작. [운용 기준과 다음 순서](evidence/extra-live-dynamic-20261129/OPERATING_POLICY.md)

**11-29 14:48:** 추가 LIVE#215·DYNAMIC#94 각10,000원 REAL/CREATED 생성·DB 설정 대조 완료, 시작/주문0. 기존 누적 매수+수수료5만원은 유지하며 생성 배정액과 구분. 동적 비용/종료 관측 연결 후 시작 판단. [설정·원문](evidence/extra-live-dynamic-20261129/README.md)

**11-29 14:35 실제 진행:** ETH/H1 허용4전략 순차 시험을 서버에서 실행 중, LIVE#214 RUNNING·추가BUY0·누적원가9,954.18210375원/50,000원. 기존 앱 수집기가 입력 준비·EMA 필터 HOLD 확인. 첫 사례14:57:16 기한, 종료/현금/잔량 대조 후 다음 사례. [현재 실행](evidence/eth-strategy-coldstart-20261129/STARTED.md). 회수한10:00 보고는 시세 통신 미분류2건으로 빨강이며14:32 현재 ETH WS/REST 정상 확인, 과거 복구 시각 미확인.12월1일 시작/최종S는 아직 확정하지 않음.

**v1.264(11-29 13:57 확인): 야간4전략은03:16:33 COMPLETE·추가 매수0·모두STOPPED/게이트PASS·잔량0으로 종료. 실제 현재 미결/보유0·프로세스 종료·SID203/66세션/기동 불변 확인. 누적 원가9,954.18210375원/5만원, 미사용40,045.81789625원, 미해결 예약/자동 반복0. 전략별 앱 내부 실체결·자연 청산·수익성 검증은 미완료, 새 실행/재활성화 없이 결과 회수만 함. [최신 상태/다음 핵심](evidence/strategy-night-result-20261129/README.md)**

**v1.263(11-28 19:15): 사용자 전략별 실운영·누적 매수대금/수수료 총5만원 승인. 짧은4전략 모두 실제시작/판단/무거래정지·gate PASS, 비활성7개 건너뜀·추가원가0. 같은 허용4전략 새 야간 순차시험을 실제 시작(PID424323, LIVE#210 RUNNING/관측 heartbeat 확인). 각최대2h·매수1회/5,500대금·예약5,600·다음날08시 기한·종료/잔량/현금대조 후 다음사례. 누적확정9,954.18210375원·향후전부체결최대32,354.18210375원. 제품/전역/기존세션 유지, 현재 진행중/완료아님. [짧은 결과](evidence/strategy-live-suite-r2-20261128/RESULT.md) · [야간 실제작업](evidence/strategy-live-night-20261128/STARTED.md)**

**v1.261 실제 완료(11-28 18:41): 즉시 거래소 왕복 BUY1/SELL1, 매수+수수료9,954.18210375원·순손익−10.19550429원·잔량/잠금0·현금 증감 일치。내일09:03 자동 시험은 실제 취소했고 추가 주문 없음. 외부 실행 시험이므로 앱 내부 장부/자연 신호 실체결·12월 최종S 완료로 쓰지 않음. 제품/재빌드/DB 변경0, SID203/66세션 불변. [확정 결과와 다음 경계](evidence/broker-smoke-now2-20261128/RESULT.md)**

**v1.260(11-28 18:06): 사용자 위임으로 공식 점검 ID2 등록 완료. #205는14:39 시작→14:59:13 서버 기한 종료·BUY0·STOPPED·gate PASS·BTC0·현금 불변, 총괄17:59 회수. 실제 엔진 HOLD/지문 일치로 입력 차단 해소. 유효 신호 KST09:00 마감에 맞춘11-29 09:03 단일 서버 시험 등록 완료(PID382580·WAITING 실제 확인). 09:08 이후 시작 금지·09:23 기한·누적1만원/1회 제한·재시도 없음. SID203 유지·실체결/최종S 미완료. DYNAMIC 저장 필터2개false를 실제 확인했으며 변경/생성은 하지 않음. [실제 결과](evidence/live-smoke-exec3-20261128/RESULT.md) · [서버 등록](evidence/live-smoke-dailyclose-20261129/REGISTERED.md) · [동적 실제값](evidence/dynamic-runtime-read-20261128/README.md)**

**v1.258 보류(11-28): LIVE#204는 매수0·STOPPED·gate PASS·BTC잔량0·현금 불변으로 종료, exp2는 생성 전 거절. 확정 원인은11-09 KST02~07 공식 점검 공백5칸의 등록 누락. 실제 LIVE는 MarketDataCacheRepository를 사용하며 앞선 candle_data 경로 진단/재빌드 권고와 exp2 입력 기준은 철회한다. 오늘 candle_data 보충15행은 불필요한 개입으로 기록. 공식 공지·공개조회·runtime 부재조회 로그는 확보했으나 운영 표1행 등록은 사용자 확인 전 미실행. [정정·정확한 승인안](evidence/maintenance-1109-approval-20261128/README.md)**

**v1.256 진행 중(11-28): 사용자 회신으로 수신/대응·기존APENFT 분리·외부 거래중지 확인. 서버 job live-smoke-20261128-exp1이 LIVE#204 생성/전체 설정 대조·observer armed 후 시작, 14:01 RUNNING(당시 매수0). 시험 기한14:20:59, 매수 정산/기한에 정지1회·gate v4/BTC잔량 대조. 1만원 한도·maxEntries1·단일 실행자, SID203 유지. 배포/제품/cron 변경 없음. [진행](evidence/live-smoke-exec-20261128/README.md)**

**v1.255(11-28): 다음 작업 착수. 새 F/F1 사본·N06 핀 표 준비/구문 통과, 기존 RUNBOOK 원문 보존. 실제 읽기에서 KRW55,853.46822862·배정20,200·BTC0·활성/보유/정리0·수수료0.0005/최소5천 확인. APENFT 별도 보유1종·수신/대응·외부 거래중지 확인 대기. 실주문v3 HTTP/시작/기록 보완12/12·P0 조립 결함 재현/보완, 전체 실행·생성·주문은 미실행. 다음은 유한 관측/종료 연결과 신선한 시작 전 대조. [작업 순서](evidence/postdeploy-next-20261128/README.md)**

**v1.254 수용(11-28 KST): 사용자 '재기동' 확인 후 총괄 Codex가 출처452ac384로 U2/U3/U4 각1회 직접 실행·모두rc0. backend 실제기동12:10:38.948, U4완료12:40:57. 운영1b719645/이미지66c4eba8, frontend9d7f123a·V96·66세션·SID203 유지, P0/추가재시작0. 기존BLAST경보1회·뉴스/예외경로 미관측 구분. 다음은 새 F/F1/N06 핀·1만원 시험 원문 연결, 실제 계좌/생성/주문은 미실행. 단일 실행자 유지. [인수·후속 범위](evidence/d81b-u2u4-20261128/README.md)**

**v1.253: 서버 시작 기록6/6·실주문 초안v2 근거27/27 블롭 일치. 시작/대기 기록과 시각·gate·보유 표시 보완은 범위 수용, 실제 주문 원문 전체/실행 수용 아님. 단일 서버 작업 유지·09세션 추가 실행 없음. 27일N03→U0→조건부U1 결과 확인 즉시 회수, U2 사용자 확인. 추가 PG/회귀/jar 반복 없음. [검토](evidence/review-709aeedb/README.md)**

**v1.252: batch-r2 72901be3 수용(27/27·직접10/10·실제형식34/34). 지금 로컬cffcfad9 취소/목록 확인→서버 batch-r2/launch.sh 1회 시작 승인. BATCH f05d47a3·출처452ac384 유지, 작업ID/PID/대기 상태를 즉시 제출. 27일 N03→U0→조건부U1만 서버 실행, U2 사용자 확인 전 금지. 최종 결과 확인 즉시 회수, 시작 뒤 v1.249 실주문 초안 v2 이어감. [지시](evidence/review-72901be3/README.md)**

**v1.249 §3 실주문 초안 v2(11-25 KST, 제출):** 새 사본 live-smoke-draft-v2. kst.py(고정 UTC+09:00·TZ/tzdata 미사용·달력/HHMM/역전 검사)로 로컬·원격 창 검사, create/start는 ssh 직전·POST 바로 앞 재검사. gate_finalize로 원격rc·판정rc·기록 실패를 분리(PASS만0·HOLD2·FAIL1·기록4·판정기 실패6·원격 실패 원래 값), run_gate psql rc 전달. 정지 직전 보유 OPEN/CLOSING(+알 수 없음 별도, 읽기 실패 시 미확인·정지는 보냄). A3 표시값은 필요조건만. 검증: kst 34/34(Windows·WSL 동일)·smoke 8/8·launch 17/17·보유 4/4, 원래 FAIL/HOLD→0 반례 재현. kst.py cp949 거절 출력 결함 발견·수정, 시험기 결함 3회차 보존. 운영·SSH·PG 0. 원문 수용·실주문 미승인 [근거](evidence/live-smoke-draft-v2-20261125/README.md)

**v1.252 §2 서버 배치 시작(11-25 14:14 KST, 제출):** 로컬 cffcfad9 취소·CronList에 f05e856c(N03 회수)만 남음, 다른 세션/작업 스케줄러 U0/U1 예약 0. 실제 ssh 1회(누적6): 서버 해시7/7·BATCH15/15·src15/15, runs/잠금/maint/batch 프로세스 없음 → launch.sh 1회 rc0. 작업 **d81b-u0u1-20261125T051448Z-2283028**·PID **2283036**(PPID1·SID=PID·SIGHUP 무시)·state "대기 N03 11-27 10:14", final/INCOMPLETE 없음. U0/U1 미실행·운영 컨테이너 미교체·재부팅 시 자동 재시작 없음. stderr241B는 시작 뒤 확인 줄의 compose 서비스명 오류(배치 무관). 다음: v1.249 §3 실주문 초안 v2 [근거](evidence/server-batch-launch-20261125/README.md)

**v1.251: 810a2f45 근거33/33 확인. 서버 배치는 수집 실패/비어 있지 않은 stderr를 N03 PASS로 읽을 공백이 있어 아직 시작 보류. batch-r2 새 사본에서 명령 실패 전달·수집 불통과 차단만 보완→직접4경계 파일검증→20261125-1000 로그 대상 실제 pins 형식 읽기1회 승인. 기존83건 반복 없음. 19:31 대기 회수 철회·완료 즉시 회수. 로컬cffcfad9는 새 배치 수용까지 유지. [지시](evidence/review-810a2f45/README.md)**

**v1.251 batch-r2(11-25 13:59 KST, 제출):** 수집 rc·stderr 비0이면 판정기 미실행 STOP-N03(호출자)+판정기 '수집 rc0·stderr0B'·키 중복 거절, pins.sh 단계별 종료값·gzip -t/압축 해제/grep≥2 실패 전달. BATCH f05d47a3 15/15, 기존 batch/·src/ 보존. 서버 호출5 1회: 4경계 10/10, 실제 20261125-1000 수집 rc0·stderr0B·형식34/34·핀11 일치·로그 키9개 0. 배치 미등록·로컬 cffcfad9 유지, 완료 즉시 회수로 변경. v1.249 §3 미착수 [근거](evidence/server-batch-prep-v2-20261125/README.md)

**v1.250: 사용자 요청에 따라 로컬 전용 준비 범위를 확장한다. 지금 운영 서버 최소 환경 읽기1회·전용 폴더 전송/해시·무해한 파일/시각 검증 승인. PC와 무관한 유한 서버 배치 원문을 준비해 총괄 검토 뒤 실행 주체 전환, 기존 cron/설치본 변경 없음. 27일452ac384 U0→U1 창·R1=0·U2 사용자 확인 유지, 새 배치 수용 전 기존 예약 임의 폐기/중복 실행 금지. [지시](evidence/server-batch-transition-20261125/README.md)**

**v1.250 §1·§2 서버 준비(11-25 13:26~13:44 KST, 제출):** 실제 ssh 4회(환경 읽기1·전송/검증1·분리 확인2 — 3번째는 이른 확인). 서버 시각·HEAD0e1d2a02·backend2c5d8427·frontend9d7f123a·재시작0·crontab f2dce280 일치, `at` 없음·setsid/nohup/flock 있음. `~/work-batches/d81b-20261127-exp1`에 452ac384 11블록(MANIFEST 67e8ed1f 15/15)·새 배치(BATCH 0ccec8d4 12/12) 분리 전송, 합성 검증 서버 83/83·접속 종료 뒤 분리 사례 완료 2/2. 배치 미등록·runs 없음·로컬 cffcfad9/f05e856c 유지(수용 뒤 cffcfad9 먼저 취소). 남은 판단: collect_pins 실제 읽기 미실행·2일 대기 중 재부팅 시 무재시작. v1.249 §1 블롭4/4 보충(ba267a31), §3 미착수 [근거](evidence/server-batch-prep-20261125/README.md)

**v1.249: 로컬 준비11블록·run.sh 승인 해시 일치, 27일452ac384 U0→U1·U2 확인 유지. 준비 근거는 작업4/4·커밋3/4(blocks.json CRLF 변환)라 원문 보충부터. 실주문 초안 새 사본에서 UTC+09 시각 검사·gate 종료값 전달·정지 보유 표시만 보완하고 함수/파일 검증1묶음 즉시 진행(SSH/PG/빌드 없음). 반올림 계좌값으로 A3 충분 판정 금지, 주문 미승인. [지시](evidence/review-a38a34cd/README.md)**

**v1.248: D81B-EXP1 452ac384 수용(제출30/30·DIFFN48·RARX42 직접 대조 일치). 11-27 17:35~19:30 KST U0→통과 시 U1 각1회 승인, 새 NEW=1b719645·JARM e8f42507·895→900. 옛794480ea/d81 단독 승인은 대체·실행 금지. 정상 R1=0·기록/핀/창 유지, U1≤30분·:14~:24 제외. 지금 로컬 출처 추출/준비, 당일 U1 완료 즉시 제출 후 U2 사용자 확인. 계좌·생성·주문 추가 승인 없음. [단일 지시](evidence/review-7b82d3a7/README.md)**

**v1.248 §3 로컬 준비(11-25 13:0x KST):** 452ac384에서 추출기c5d7a388·실행 틀06b913a8 승인값 일치, `/d/tmp/d81brun-20261127-exp1` 새로 만들어 11/11 추출·run.sh 해시 검사 rc0, out/·미완료 표지 없음. 옛794480ea 폴더·예약 0. 세션 전용 1회 예약: `f05e856c` 11-27 10:14 N03 회수→판정, `cffcfad9` 17:36 U0→U1(U2 없음). 세션 종료·절전 시 미실행. 부수: 소액 시험 초안 launch.sh의 `TZ=Asia/Seoul`이 이 PC에선 UTC로 계산돼 창 검사 9시간 어긋남(미수정). 운영 호출 0 [근거](evidence/d81b-u0u1-prep-20261125/README.md)

**v1.247: 최종 근거323/323·r3 65/65·v4 4/4·초안5/5 수용. XML1881=통과1776·실패0·건너뜀105, 로컬 jar SHA/JARM900 재대조 일치. 다음 배포는 B 포함 1b719645 채택. 지금 D81B-EXP1 고정 출처를 로컬 작성·핀/추출·저장 jar 직접 대조만 검증한다. 27일17:35~19:30 목표 유지, 옛794480ea 단독 실행은 대체 출처 수용까지 대기. U2 사용자 확인·실주문 선행 조건 유지. [지시](evidence/review-b2471cca/README.md)**

**v1.247 §2 로컬 결과(제출, 11-25 KST):** D81B-EXP1 출처 **452ac384**(794480ea 기계 치환). U변수·U0·U1만 변경, 나머지 6블록·F·G 바이트 동일. NEW 1b719645·DIFFN48·운영 보존 jar↔B jar 직접 비교 RARX42(변경37·추가5·삭제0)·`(끝) 895 900`·JARM e8f42507·기록 `~/maint-d81b-20261127-exp1`. 검증 1묶음: 핀 통과·옛 값 혼입 5/5 거절·jar 대조 일치(d81 jar 거절)·추출 11/11·변조 3/3 거절. 검증 스크립트 결함 r1 1회(파일 쓰기 0) 기록. 서버·빌드·회귀 0. 해시 수용·실행 승인은 총괄 판단 [근거](evidence/d81b-exp1-src-20261125/README.md)

**v1.246: r3 사전 기대와 보존 출력 독립 대조10/10 수용(원래 비교기2/10 실패 기록 유지). v4 파일은 a5f08222 동일, 결과는 최종 커밋 블롭 대조 전. 이미 진행 중인 1b719645 전체 회귀1회를 이어 받고 rc0·실패0이면 LF jar1회 즉시 진행→완료 즉시 제출. 회귀·PG 중복 실행 없음. 운영 승인 변경 없음. [지시](evidence/review-a5f08222/README.md)**

**v1.246 §2 로컬 결과(제출, 11-25 11:24 KST):** 1b719645(제품 c43e1f1a 동일) 전체 회귀1회 **rc0·실패0**(시험1881 / 통과1776 / 건너뜀105 = d81 94 + 새 PG 11, 망 차단 0) → LF jar1회 **rc0**: sha256 c631cf4d…, JARM e8f42507…, JARN 900. 저장 d81 jar 대비 변경7·추가2·삭제0 = 제품 4파일 클래스뿐, 예상 밖 차이 없음. r3·v4·시험 초안 체크섬·블롭 대조 완료. PG·회귀 중복 0, 운영 0. B 포함판 배포·실행 출처는 총괄 판단 [근거](evidence/one-entry-final-20261125/README.md)

**v1.245: r2 163/163 확인. 실제 LIVE 2/2·합성29/29 범위 수용. 실제 게이트 FAIL은 CLOSED의 저장 size를 실보유로 본 가정 결함. 보유 판정을 OPEN/CLOSING으로 고친 v4→보존 r2 실제 DB 읽기+추가 경계만 격리 PG r3 1묶음 즉시 승인(실제 매매 경로·기존29건 반복 없음). 통과·제품c43e1f1a 동일 시 전체 회귀1회→성공 시 LF jar1회→즉시 제출, 11-26 18:00 목표. 27일 EXP1/d81·U2 확인 유지. [지시](evidence/review-9d7ec7ed/README.md)**

**v1.244 §2 로컬 결과(제출, 11-25 10:39 KST):** 시험 1b719645(제품 c43e1f1a 동일, 시험 1파일) 격리 PG r2 1회 → gradle **2/2 통과**: 실제 LIVE 생성·시작·매수(원시 9950/4.975, 가용 45.02)·매도(가용 10089.50)·재진입 ENTRY_LIMIT_REACHED·추가 차감/제출 0·정지·재시작 409까지 기대대로, 합성 게이트 29/29. **그러나 실제 세션 게이트 FAIL `open_or_residual_positions=1`** — 제품 LIVE 전량 매도는 CLOSED로 닫되 size를 남기고(기존 규칙, B 무관), 게이트 v3 `size<>0` 조건과 합성 정상 자료(size 0)가 이를 반영 못 함. 게이트 가정 결함으로 판단, 제품·시험 기대값 문제 아님. 지시대로 멈춤: **전체 회귀·LF jar 미시작**, 추가 회차 0. 게이트 v4(잔량 조건·합성 사례) 결정 필요. 운영 0 [근거](evidence/one-entry-pg2-20261125/R2.md)

**v1.243 §3 로컬 결과(제출, 11-25 09:55 KST):** ① 게이트 v3: 미입증 종결 = 제품 isTerminalWithoutNoFillProof(목록 밖 코드·확인 없는 취소)→HOLD, 대상·REAL·maxEntries 정수 1·사전 등록 대조, 0행/부분 출력/조회 실패/알 수 없는 상태 FAIL, EMERGENCY_STOPPED HOLD. **v2의 미정산 차단은 오류였다**(제품이 settlement_final을 TRUE로 세우지 않음) → 참고로 내리고 fill_accounting_pending·반영 안 된 매도·미해결 불일치로 교체 [근거](evidence/one-entry-gate-v3-20261125/README.md) ② 시험 원문 초안(launch/smoke, 빈 승인값·SID면 ssh/POST 전 거절, bash -n만) [초안](evidence/live-smoke-draft-20261125/README.md) ③ 격리 PG r1(시험 7fd723b4 = c43e1f1a + 시험 1파일): **게이트 29/29**, 실제 경로는 HTTP 생성·저장·지문·시작·매수 의도 1·bid 1·체결까지 관측 후 **가용액 기대값 결함으로 중단**(기대 45.025, 제품 두 자리 HALF_UP 규칙으로 45.02 — 제품 결함 아님). 매도·재진입 거절·정지·재시작 거절은 미실행. 기대값 수정 r2 1회 승인 필요, §3-3 회귀·jar 미시작 [근거](evidence/one-entry-pg2-20261125/README.md). 운영 0

**v1.242: EXP1 794480ea 출처 수용(348/348). 11-27 17:35~19:30 KST U0→통과 시 U1 각각 1회 시작 승인, 실제 R1=0 필수·자동 재시도 없음. U1에서 재빌드, U2는 결과 제출 뒤 사용자 확인 유지. B 후보 c43e1f1a는 별도: 로그 4개 커밋 누락 보충→기존 예약 H2 2클래스만→복구 SQL 대기 조건 정정·1만원 시험 포함안 갱신. B 포함/실주문 미승인. [지시](evidence/review-a1d5fddb/README.md)**

**v1.242 §3 로컬 결과(제출, 11-25 KST):** ① B 로그 4개는 로컬 바이트가 SHA256SUMS와 4/4 일치(.gitignore `*.log` 때문에 빠졌음) → 정확한 경로만 추가, 블롭 **38/38** `27efab9e` ② c43e1f1a H2 예약 시험 CapitalPoolLimit 8 + ConcurrentEntryCap 3 = **11/11** rc0, 1회 [근거](evidence/one-entry-b-h2-20261125/README.md) ③ 복구 확인 SQL v2: 정리 대기 `done_at IS NULL`(V87·countPending과 같음), 미정산 열 추가(findSettlementDue 조건), 활성 6상태·정지 경고 3상태 대조. SQL·PG 실행 0 [근거](evidence/one-entry-recovery-sql-20261125/README.md) ④ 1만원 시험안 v2: d81만 배포=안 D(사람 정지, maxEntries 미사용), B 포함판=안 B(B1~B6 순서 뒤에만). 실행 원문 아님 [안](evidence/live-smoke-plan-v2-20261125/README.md). 운영 호출·주문 0. 남은 허용 작업 없음 → 11-27 10:00 N03 확인과 17:35 U0 대기

**v1.241: 진단 19/19·U0 v2 170/170 수용. 자연 만료 경로 채택. 11-27 17:35~19:30 KST 목표 U0 안 R1 재확인→U1로 준비하되 새 정상 출처·기록 경로는 11-26 18:00까지 제출/검토한다. 유지보수 예외 미채택. 1회 제한 B안 별도 후보 구현·직접 시험/격리 PG1묶음 승인, D81과 미통합. 운영 U0/U1/U2·실주문은 새 출처 수용 전 보류. [지시](evidence/review-0eb85715/README.md)**

**v1.241 §3 1회 제한 B 후보(제출, 11-25 KST):** `candidate/live-one-entry-d81c3f2f` c43e1f1a — 생성 첫 줄에서 maxEntries 정수 1 외 거절, 예약 잠금 뒤·차감 전 수명 전체 LIVE BUY 행 수≥1이면 ENTRY_LIMIT_REACHED(조회 실패는 롤백). 같은 시험 기점 5/12 → 후보 12/12(격리 PG 9: 실제 잠금 대기·read committed 출력 포함). 정지 경합·A3는 별개, 구판 복구 전 정지+읽기 확인 SQL 초안(PG 미검증). main·D81 미통합, 운영 0회 [근거](evidence/one-entry-b-20261125/README.md)

**v1.241 §2 정상 U0 출처(제출, 11-25 KST):** D81A2-EXP1 `794480ea` — U변수·U0만 변경(새 기록 경로 `~/maint-d81-20261127-exp1`은 U0만 만들고 이미 있으면 멈춤, 판정·r1-gate·ok-U0 기록 실패 보완, pf3ok 1은 원래대로 멈춤·유지보수 예외 없음). 나머지 7블록·F·G 바이트 동일. 커밋 추출 11/11, 파일 대역 14/14+기점3, 실행 승인표 초안. 총괄 해시·호출 범위 수용 전, 운영 호출 0 [근거](evidence/d81a2-exp1-src-20261125/README.md)

**v1.240: 64a34eec 근거 165/165 수용. KNOWN은 진단 분류이며 과거 9건 대리 증거로 미채택. 새 고정 사본 e3db7236로 11-24 14:46~18:00 KST 준비 즉시 r1-diag-4 1회 승인(결과 r1-diag4-read-20261124-1446). 뒤이어 U0 필수 기록 실패 보완·1회 제한의 스키마 없는 대안 비교. U0/U1/U2·실주문 보류. [지시](evidence/review-64a34eec/README.md)**

**v1.240 §2 진단 읽기 결과(제출, 11-24 15:10 KST 관측):** 실행기 e3db7236 1회 → **READ_OK**(핀 일치·Flyway 96·원격 2호출 rc0·stderr 0·SHAPE_OK·db_now 06:10:07Z 창 안). R1 LIVE 0 / DYNAMIC 9(P 9), 전부 KNOWN 부류·OTHER 0·NEW 0. 만료 경계 11-25 08:45:40Z~**11-27 08:30:10.038Z → 다음 분 11-27 08:31Z(17:31 KST)**(DB 시계, 재확인 승인·새 관측 전 R1=0 아님). REAL RUNNING/PAUSED 0·RX/소유 불명/상태 불명 0, 옛 고아 7,225(종결, 재분류 없음). KNOWN은 동일 행 증거 아님. U0 연결·재시도 없음 [근거](evidence/r1-diag4-read-20261124-1446/README.md)

**v1.240 §3 로컬 결과(제출, 11-24 KST):** ① U0-maint2 `756ba396`: 원래 U0 106~107·109행만 변경. 판정·r1-gate·r1-diag-4 출력·형태/판정 출력·ok-U0 기록 실패를 모두 '기록 실패'로 멈추고 ok-U0 없음(원래 U0도 판정 파일 쓰기 실패가 '기준 미충족'으로 읽히던 틈). 파일 대역 4/4(정상 예외는 실제 1446 출력), 앞 4회차는 윈도 인코딩/CRLF/시험기 실수로 보존. **권고: 마지막 경계 11-27 08:31Z가 가까우므로 자연 만료 기본**, 2판은 대비안. KNOWN 조이기는 SQL 차이만 제출(PG 미검증) [근거](evidence/u0-maint-draft-20261124/v2/README.md) ② 1회 제한: 지문 제외안 철회. 스키마 없는 strategy_params.maxEntries + 잠금 안 BUY 의도 이력 수 검사를 권고(Flyway 96·기존 지문 불변, 전략·청산 해석은 추가 키 무시, LIVE BUY 경로 1개). 정지 경합은 별개 한계 [비교](evidence/one-buy-limit-design-20261124/v2-comparison.md). 구현·운영 호출 0

**v1.239: c00fb2bc 로컬 조사 수용(7/7). 분 절삭 만료·E_ONLY 인과 단정·사람 stop으로 1회 보장 표현은 미수용. 최소 만료/전체 R1/REAL 상태 SQL·검사기·격리 PG 1묶음 → 유지보수 U0 보정안 → 실주문 1회 제한 설계를 즉시 진행. 배포와 진입 관문 분리 방향 채택, 운영 실행은 원문 검토 전 보류. [지시](evidence/review-c00fb2bc/README.md)**

**v1.239 §3 로컬 결과(제출, 11-24 14:30 KST PG 기준):** ① r1-diag-4 SQL `276a14fe`·검사기 `27902178` — R1 A/P·만료 경계(직전 9건 부류 KNOWN/그 밖 OTHER, 다음 분)·직전 진단 뒤 행 수·REAL 세션/보유/미해결/정리 대기·소유 불명·옛 고아. 격리 PG15.13 1묶음 정상5·보호값·조회 실패 통과, 변형 7종 중 1종은 시험기 결함(입력 불변)으로 원문 보존 후 파일 보충 rc7. 실행기 r1-diag4-read.sh 빈칸3칸·bash -n만 [근거](evidence/r1-diag4-20261124/README.md) ② U0-maint 초안: 기존 U0는 R1 분류·소유 불명 활성 행을 구분 못 함 → 106~107행만 바꾼 사본(MAINT4 빈칸이면 원래대로 멈춤)·판정기 파일 10/10(통과 경로는 합성만) [근거](evidence/u0-maint-draft-20261124/README.md) ③ 1회 제한: 기존 코드는 동시 1건만 보장, 매도 정산 뒤 재진입은 못 막음 → 세션 max_entries/entry_count를 계좌 잠금 안 예약과 같은 트랜잭션에서 검사·증가(V97, d81 다음 후보) [설계](evidence/one-buy-limit-design-20261124/README.md). 운영 호출·SSH 0, U0/U1/U2·실주문 미실행. 6fe39570 예약은 이 세션 목록 0건이라 미확인

**v1.238: 사용자 소액 실주문 시험 허용 반영. 합산 예산 10만원 안에서 시험 누적 매수대금+매수 수수료 1만원 이하·한 세션 한 왕복 실행안을 준비한다. R1 해소·비용 보호 배포·인수 및 구체 원문 수용 뒤 실행, U0/U1 보류와 U2 최종 확인 유지. [범위](evidence/live-smoke-authorization-20261124/README.md)**

**v1.237 §3·v1.238 §3 로컬 결과(제출, 11-24 KST):** 0e1d2a02에서 DYNAMIC 포지션을 주문 없이 닫는 경로 4개(E 예약 거절·D 삭제·O 고아 정리·S 정지 빈 슬롯). 넷 다 exit_reason NULL. 9건 모양과 맞는 정상 경로는 E뿐이며 공유 풀 미등록 기간과 겹친다. 다만 행 연결이 없어 미확정. d81은 E에만 ENTRY_REJECTED를 붙인다(F3·X3 보존 PG로 확인, 재실행 없음). 연결 원천은 strategy_log 거절 사유다. 금액 없는 읽기안 r1-diag-3 초안(PG 미검증)·자연 만료 비교표 제출. 실주문 시험안: 새 LIVE 세션 10,000/0.995/9,950 → 매수 ≤9,954.98원, 매수 정산 뒤 정지(FORCED_STOP 매도)로 1회 보장. 선행 조건은 R1=0·d81 인수. 운영 호출 0 [조사](evidence/r1-closure-audit-20261124/README.md) · [시험안](evidence/live-smoke-plan-20261124/README.md)

**v1.237: 33a62bbb 진단 수용(19/19). DYNAMIC 9는 REAL·주문 없는 CLOSED·사유 NULL이나 무거래 입증은 아님. 예약 거절 표지는 d81에 이미 있으며 삭제·고아 정리도 구분해야 한다. 로컬 경로·기존 시험 연결 → 최소 추가 증거/자연 만료 일정안 즉시 진행. 예외 확대·과거값 수정·추가 운영 진단·U0/U1/U2는 미승인. [지시](evidence/review-33a62bbb/README.md)**

**v1.236: 진단 실패 cc59b71a 수용(17/17). 로컬 stderr는 SSH 연결 종료 형식으로 확인했으나 원인은 미확정. 11-24 13:39~17:00 KST 준비 즉시 새 사본 sha6af7ee65로 진단 1회 재승인, 결과 r1-diag-read-20261124-1339. 기존 실패 기록 보존·자동 재시도 없음. U0/U1/U2 보류. [지시](evidence/review-cc59b71a/README.md)**

**v1.236 진단 읽기 결과(제출, 11-24 13:49 KST 기준):** 1회 실행 → **READ_OK**(설치 핀 일치·SQL rc0·형태 rc0·Flyway 96·창 안). R1 LIVE 0 / DYNAMIC 9 = 전부 P 분기: REAL 모드 CLOSED 포지션 9건(고유), 주문 0건·exit_reason NULL → ④ NO_SOURCE(무거래 예외 밖). A 분기·원천 결측(LEG) 0, PAPER/NO_ROW 0. AGE 전부 D00_06 → 새 행 없으면 12-01 04:49Z 전 자연 만료. 무거래 정의 누락 대 원천 결측은 미판정, 다음은 로컬 코드 경로 확인. N03 6fe39570은 이 세션에 없음(ebcf4168 세션 전용, 존속 미확인). U0/U1/U2 보류 [근거](evidence/r1-diag-read-20261124-1339/README.md)

**v1.235: r1-diag-2 SQL·검사기·PG 결과 수용(34/34 블롭 일치). 서버 시각 가드를 넣은 고정 실행기 사본으로 11-24 13:00~17:00 KST 안 준비 즉시 운영 진단 1회 승인. 결과 폴더 r1-diag-read-20261124-1300, 최대 2호출·자동 재시도 없음. U0/U1/U2는 보류. [지시](evidence/review-34b39a7c/README.md)**

**v1.235 진단 읽기 결과(제출, 11-24 13:37 KST 기준):** 1회 실행 → **STOP_SQL_FAILED 종료 255**. 설치 핀 rc0·일치(0e1d2a02/2c5d8427/running/재시작 0)·창 안, 진단 SQL 호출 ssh rc255·표준 출력 0바이트·표준오류 46바이트 OTHER(원문 미열람·미커밋). R1 원인 집계 없음, 재시도 없음. 원문 확인 범위·재승인 여부는 총괄 판단 대기. U0 재시도·U1·U2 보류 [근거](evidence/r1-diag-read-20261124-1300/README.md)

**v1.234: fc1be13b 진단 조사 수용, SQL UQ 출력 6개와 검사기 요구 7개 불일치로 운영 읽기 보류. 새 사본 보완→격리 로컬 PG 1묶음→실행기 원문·해시 제출까지 즉시 연속 진행한다. U0 재시도·U1/U2 미승인. [지시](evidence/review-fc1be13b/README.md)**

**v1.234 §3 보완·PG 1묶음(제출, 11-24 12:47 KST 기준):** r1-diag-2 SQL `4134c631`(분해 행 9열·UQ union_items 출력, ORIG·선택 조건 불변) · 검사기 shape_check2 `7f56f640`(열 수 선확인·필수 행 집합·Flyway 96, 예외도 rc7). 격리 PG 15.13(--network none) 1회: 정상 psql rc0·stderr 0·본문 103행 손계산 일치·검사기 rc0, 보호값 14s → rc3 R1D_GUARD, UQ 한 칸 뺀 실제 출력 → rc7. 진단 실행기 r1-diag-read.sh(a1-read v2 기반, 승인 값 3칸 빈칸, bash -n만). 운영·SSH 호출 0. 운영 읽기 창·1회 범위는 총괄 확정 대기 [근거](evidence/r1-diag2-20261124/README.md)

**v1.233: U0 rc1 중단 수용. R1 DYNAMIC 9의 원인·중복·REAL/PAPER 구성부터 금액 없는 로컬 진단안을 작성한다. 새 SQL 실행·U0 재시도·U1/U2는 미승인. 작업 완료 즉시 다음 허용 단계로 진행한다. [지시](evidence/review-5caa36e0/README.md)**


**v1.233 §3 로컬 진단안(제출, 11-24 10:56 KST 기준):** R1 두 분기·무거래 예외·시간 기준·모드 필터 없음 대조표와 호출 경로 연결 — DYNAMIC R1>0이면 d81c3f2f 배포 즉시 LIVE·DYNAMIC 신규 실자금 매수가 모두 거절된다(운영 0e1d2a02엔 관문 없음). 정상 경로상 PAPER는 DYN_PAPER로 분리돼 혼입은 수동 편집/세션 행 없음뿐(가설). 금액 없는 읽기안 r1-diag-1(ORIG 식 글자 일치·쓰기 0) + 파일 입력 대조(기대14/14·변형13/13 검출). **SQL 문법·PG 실행 미검증, 운영 읽기 미승인.** [근거](evidence/r1-diag-20261124/README.md)

**v1.232: 사용자 운영 대리 위임. 총괄=판단/검토, Claude=단일 실행자, 사용자=U2 직전 최종 확인. 11-24 10:30~12:00 KST D81A2 U0(A2 지정 금액 조회 포함)·U1 1회 승인. U2는 최종 확인 전 실행 금지. 야간 N03·출처/인수표 준비·예약·인계 진행. [지시](evidence/operator-delegation-20261123/README.md)**

**v1.232 야간 실행(11-23 22:14 기준):** N03 22:00 회차 예약4bc9e12a 실제 실행 — 서버22:14:16 KST 1회 rc0, 🟢 새 🔴 없음(ERROR1=계좌 조회 통신 실패 단발 🟡) [근거](evidence/n03-1123-2200/README.md). D81A2 고정 출처 재추출11/11·실행 폴더·인수표 기입 [준비](evidence/d81a2-u0u1-prep-20261123/README.md). 남은 예약(세션 전용): e7656669 08:03 인계·08a9c4d7 10:14 N03·c32980ab 10:32 U0→U1(U2 제외). 사용률 미확인.

**v1.232 11-24 실행(10:31 기준):** 10:14 N03 회수 예약08a9c4d7 1회 rc0 🟢 — U0 진입 조건 충족, 계좌 조회 실패는 두 구간 연속(반복·회복 미확인 🟡) [근거](evidence/n03-1124-1000/README.md). **U0 10:30:14~10:31:02 KST 1회 rc=1 멈춤** — 배포 전 읽기 v3 R1 판정 불가 DYNAMIC 9(30일) → 보수적 사전 기준 미충족. 태그·빌드·switch·재기동 없음, ok-U0 없음, 미완료 표지 없음. **U1 미실행·U2 해당 없음**, 재시도 없음 [U0](evidence/d81a2-u0-20261124/README.md). 예약 c32980ab는 중복 방지로 취소, 남은 예약 없음. 다음 단계는 총괄·사용자 결정.

**v1.231: r6 3444c40c 개발 준비 수용 (24/24; 소유 연결 1사례·창 2경계 보존 결과 확인). 운영자 회신·별도 실행 승인 전. 추가 시험/빌드나 r7 작성 없음. 11-24 18:00 인수표 마감, A3 충분·post20 보류 유지.**

정리 기준은 **2026-11-23, 총괄 v1.231 / 현재 준비 마감→승인된 운영 반영→실제 인수 순서 고정**이다. [v1.218 일정·예산](evidence/dec-launch-order-20261123/README.md)과 [12월 목표](DECEMBER_SMALL_LIVE_PLAN.md)는 유지한다. 제품d81c3f2f·실행D81A2 **65a384e5(U0 91ea9342)** 준비 수용, 실제 배포는 전이다. r5 근거81/81·PG4/4·파일7/7을 범위 수용했고, 수집안 연결 주문 소유/계좌 직전 창2곳은 **[r6 마감 사본·최종 판단표](evidence/bundle-1124-r6-20261123/README.md) 개발 준비 범위 수용(소유 연결1사례·창2경계 보존 결과 확인)**. 운영자 회신 칸은 미회신이다. A3 충분 판정은 실제 변화 근거 부재로 보류한다. 최근 승인된 상태 읽기는 **11-23 PRE0 10:36:26~27·read 10:36:37~40 KST(PC)**([수용](evidence/review-6c8111f9/README.md)), 실제 마지막 호출 기록은 **13:07:50~13:08:05 KST 미승인12호출**이며 구분해 유지한다. post20·추가 A1 미승인·DB 시점 미확정은 그대로다. [최신 지시](evidence/review-3444c40c/README.md)

**운영은0e1d2a02·V96·frontend9d7f123a다. 사용자는 기존SID203 포함 합산 총예산100,000원·12월 최대손실40,000원을 확정했다. 기존 더 엄격한 보호·중단 기준은 유지하며 제어 설정/실제 자본 관측 완료를 뜻하지 않는다. d81 비용 보완 반영 뒤 고정 LIVE를 먼저 판정하고 DYNAMIC은 병행 조건을 별도로 닫는다. 배포·실제 자금 이동/배정·생성/시작·토큰 준비·설정/키 변경은 별도 승인 전이다.**

| 찾을 내용 | 읽을 문서 |
|---|---|
| 현재 상태·남은 작업·다음 일정 | 이 문서 |
| F0~F6 시작·확인·정지·종료 명령 | [실행 절차](LIMITED_LIVE_TEST_RUNBOOK.md) — F 원문·현재 핀·F5-3v |
| 현재 상세 판정과 허용 범위 | [v1.230 준비 마감·다음 단계](evidence/review-80d4e4a3/README.md) · [v1.229 읽기 범위](evidence/review-825d7efd/README.md) · [v1.228 출처 수용](evidence/review-821158a3/README.md) · [v1.218 일정·예산](evidence/dec-launch-order-20261123/README.md) · [v1.217 사용 완료한 읽기 승인](evidence/review-1df256c7/README.md) |
| 완료된 배포, 옛 후보·판정, 정정 전 서술, 종전 §1~§7·§5-9 1~126 | [2026-11-12 전체 원문 보존본](LIMITED_LIVE_TEST_PLAN_ARCHIVE_20261112.md) — 이력 조회용 |
| 전체 관리 목록·일별 점검 | [LIVE_READINESS](LIVE_READINESS.md) · [11월 관리표](NOVEMBER_LIVE_UPGRADE.md) · [OPS](OPS_DAILY_CHECK.md) |
| 실행 결과와 작업 인계 | [PROGRESS](PROGRESS.md) · [현재 인계](CURRENT_HANDOFF.md) · 각 결과의 evidence/README |
| 추후 개발 선정·우선순위 | [후속 목록](DEVELOPMENT_BACKLOG.md) FD01~FD16과 [프런트엔드 계획](FRONTEND_DEVELOPMENT_PLAN.md) FD15/FE01~FE06은 현재 마감에 추가하지 않음. 프런트엔드는12월1일 실운영 이후 초기 안정 확인 뒤 선정, 현재는v1.230 순서 유지 |

보존본의 과거 SHA·“미반영”·“승인 대기”는 **그 기록 당시 상태**다. 현재 판단은 아래 표와 최신 검토 근거를 따른다. 옛 배포 블록을 새 실행 출처로 사용하지 않는다.

## 1. 운영과 후보를 구분한다

| 구분 | 확인된 상태 | 다음 조건 |
|---|---|---|
| 운영 backend·frontend | **1b719645 / backend66c4eba8 / frontend9d7f123a** | 11-28 U2/U3/U4 rc0·기동 인수 수용. 기존 F핀은 이전0e1d2a02 기준이므로 실전 전 별도 갱신 필요. 구판 복구 대상은0e1d2a02이며 관문4판 유지 |
| 통합 기점 검증 이력 | **d81c3f2f**, 비용/모드/금액·BTC/알림 보완 통합 | 전체1,867=성공1,773·실패0·건너뜀94, PG 개별 근거·JARM33a06f0e. 현재 배포판1b719645는 이 기점에 B를 포함하며 JARM e8f42507·900항목이다. 옛 실행 출처65a384e5를 현재판 배포에 사용하지 않는다. [446차](evidence/dec-final-abc-20261119/README.md) |
| DB·점검 | Flyway **V96 적용 수용**, 점검c669ccd·cron·장부 유지 | 이력1행96:true:-424836241 확인. 복구도V96 유지, 기존 상태 관문 적용 |
| 실거래 시험 | SID **203**, `CREATED`, **20,200원** | 당일 F1 통과 전 시작하지 않음 |
| 로컬 검증 기준점 | **84fb03d6** | 전체 1,720 중 성공 1,664·건너뜀 56·실패 0, 실제 PG 45+11. 새 보완을 넣은 후보의 통과 결과로 재사용하지 않음 |
| throttle 보완 | **49d485f0**, 로컬 통합 범위 수용 | 802b691a에 포함. 최종 회귀와 연결 |
| phantom 보완 | **76ea3050**, 로컬 통합 범위 수용 | 4a4a04a3 실제 PG 4/4 연결. 최종 회귀는 별도 |
| 시험 준비·A/B 도구 | 래치 보완과 v4 실제 연결은 제출 범위 수용 | 시험 완료는 운영 생성·수익성 검증 완료가 아님 |
| 별도 DYNAMIC 쿨다운 후보 | **89336440**(81b0e7a7을0e1d2a02에 이식) | 제품patch-id 동일·범위53성공. 종류별 격리를 다음 로컬 통합에 포함, 운영 미포함 |
| 보완 기점 | **88f06345af31888c2c8669ebe8ad00ca02cfd6d8** | 당시 전체1,776 중 성공1,698·실패0·건너뜀78. 후속 경합 보완을 넣은0e1d2a02 운영 반영 수용. [401차 근거](evidence/v160-20261113/README.md) |
| 로컬 제품 보완 | **99e6ab10**, 제품19d1cc61의2파일 | 관련541성공/5건너뜀·경합 PG14/14. Git LF 기준 JARM b6587953… 확정 |
| 현 운영판 검증 이력(수용) | **0e1d2a02**, 99e6ab10 위 시험만5커밋 | 전체1,814=성공1,725·건너뜀89·실패0, 종료값0·외부 차단0. JARM 재현·V168D4 대역49/49. [417차 근거](evidence/v168-final-20261115/README.md) |
| D4·운영 결과 | **7fea1b89 결과 수용**, 실행ce6df2fa·보정c584166b | U2확인~뒤 관측rc0. 원래U2 rc1·U3 창1시간48분23초 지연은 보존.  [판정](evidence/review-7fea1b89/README.md) |
| 독립 시험 보완 | **b987d7a7**, 시험41경로(88 대비) | 원문595/595·G1 236/236·앞 검토3/3 일치. 시험 격리·N15 보완 수용. 후속46클래스375성공·제품 경합1실패 |

근거는 [84fb03d6 검증 검토](evidence/review-ade6cc28/README.md), [434차 수용](evidence/review-e0119f0a/README.md), [현재 지시](evidence/review-f14ff757/README.md)에 있다.

## 2. 지금 진행할 작업

**12-03 병행 운용 이후 우선순위:** Codex는 실제 감시·체결/정산·한도·N03·입력 경보 확인, Claude는 운용 구간별 원인 집계→최소 입력 차단 진단 후보→전략 입력/중복 검토 순서로 진행한다. 현재 감시/설정은 유지하며 거래를 만들기 위한 변경은 하지 않는다. [오늘 담당표](evidence/post-launch-order-20261203/TODAY.md) · [Claude 지시](evidence/post-launch-order-20261203/CLAUDE.md). 아래 과거 수용·미완료 기록은 고정 출처 이력으로 보존한다.

**434차를 수용했다.** 제출33/33·묶음16/16·앞 총괄4/4 일치, 독립94대조 성공·실패0. 보존WSL8/8·기존6/6을 연결하며 도구 보완은 완료다. [v1.183 지시](evidence/review-e0119f0a/README.md)

SSH 대량 인증 실패·MaxStartups 제한은 별도🔴 후속이다. 11-17 10:40 읽기 때 시도 지속,11:22 개발 조건에서publickey/password 방식 제시를 확인했다. SSH 관문 v2(4a16f658)의 제3/불명 거절·active 검증을 범위 수용한다. 운영자 관리자 읽기·UseDNS/실제 서비스 조건·답4개를 받은 뒤 실제 변경을 별도 승인한다.

동결13a82299의16개는 보존한다. A/B v4.2.4 시각 관문과 배치57fefb0f를 수용했다. 고정 실행 출처e0119f0a·묶음e28b1293의 본체는 불변이다. 11-18 12:00 기한 경과로 그 날짜 파일은 실행 불가 이력이다. 11-19 제안(C14:00/T014:15, SMA15:00~15:10/T0 11-20 09:00)의 새 날짜·단계/배치 파일·해시는 v1.189에서 범위 수용했다. 11-19도 12:00 미승인 기한이 지나 그 날짜 파일은 실행 불가 이력이다. 다음 날짜·창·T0는 새 출처로 별도 승인하며 실제 일정 전 본체 복제/재시험을 반복하지 않는다.

밤사이108회 탐침과 수정 없는 최종 회귀를 구분한다. N15의 앞 사례 비동기 제출이 뒤 사례 호출 수를 오염하는 경로와 최소 시험 보완을 수용했다. 자연 실패 두 건의 직접 식별자는 미확인이다. 조사 가지는 고정 후보에 합치지 않으며 동일 입력 반복·23파일 일괄 변경은 하지 않는다.

| 순서 | 작업 | 완료로 기록할 근거 |
|---|---|---|
| 수용 | **관측·검증·기존 결과 연결** | 88f06345 관련145=성공138·건너뜀7, 전체1,776=성공1,698·건너뜀78, 실패0. 입력 동일로 PG·SQL·jar·프런트 연결. 과거60초 원인 미확정 |
| 수용 | **N03·실제 FE·최종 D4** | N03 16/16·19/19, D4 근거133/133, 앞 총괄2/2. V161D4 값만12줄·문법/해시10/10·대역r2 44/44. main089e5e72·후보88f06345 푸시 제출 수용 |
| 수용 | **실제 손실 반영 시각 확인** | 11-13 14:30 조회1회 rc0. 1행 −359.38855656, 주문12082·세션93·포지션4151, 이탈 11-16 10:16:03.573717 KST, 실행 자본0. 근거4/4·앞 검토3/3 일치. [407차](evidence/v163-loss-window-20261113/README.md) |
| 수용 | **운영 원본·장부 읽기** | 11-15 15:36 읽기. 보고4·장부2, 서버 해시3/3×4. REAL 진행/불명 주문0, SID203 CREATED·20,200. 미분류 뉴스ERROR7·1은 원문대로 기록. [415차](evidence/v167-race-20261115/README.md) |
| 범위 수용 | **경합 보완·jar·JARM 설계** | 99e6ab10 관련541성공/5건너뜀·경합 PG14/14. jar895항목·JARM7df5758f… 독립 대조. V167D4 대역49/49, 로컬 원문1,421/1,421. 새 고정 실행안 제출 필요 |
| 수용 | **시험 격리·분기·탐침·최종 회귀·V168D4** | 차단0·H PG16/16·시각/키 최소 시험 보완·최종 회귀 종료값0. 근거1,376/1,376·대역 압축1,421/1,421×2 일치 |
| 수용 | **V168D4 중단 결과** | 기록 보존32파일·U0 rc0. U1 rc1·U1되돌림 rc1, 재기동 전 중단. Git LF97항목으로 JARM b6587953… 독립 계산. [420차](evidence/v168-run-20261116/README.md) |
| 범위 수용 | **V171D4 이미지 대응·근거** | 60/60·앞 검토5/5·12블록 일치. 대역203/0, 압축본10,445파일 일치. 이미지 대응 네 조건 수용, frontend d825a9f5 정체는 미확인 |
| 수용 | **V172D4 절차 보완·고정 출처** | ce6df2fa의 [424차 제출](evidence/v172d4-20261116/README.md) 수용. R1~R3·두 번째 로그 보완, 대역 r2 100/0·실행 틀12/12. 근거42/42·압축9,212파일 일치 |
| 1 | **SSH 관리자 제한 읽기** | v2 범위 수용. admin_read + admin_read_add 개별 종료값·UseDNS/Host/Include/서비스 인자, 운영자 답4개 확인. 실제 변경 전 |
| 2 | **새 모의9세션 실행 판단** | 11-18·11-19 날짜 파일은 미승인 만료 이력. 도구 수용은 유지하고 다음 실제 일정의 날짜·창·T0·해시를 새로 제출, 토큰/배치/POST/생성은 별도 승인 |
| 3 | **12월 시작 준비 마감** | [v1.230](evidence/review-80d4e4a3/README.md): r5 근거81/81·PG4/4·파일7/7 범위 수용. 수집안 소유 연결/계좌 직전 창2곳만 보완(신규 연결1사례·순수 창2경계)→11-24 18:00 승인·인수표→운영자 회신/총괄 판정. D81A2/제품 입력은 그대로, A3 충분 보류. 기존 시험/빌드·FD/FE 새 개발 없음. N03 4bc9e12a는등록 보고이며 이번에 미조회, post20·추가 운영 미승인 유지 |
| 완료 | **문서 정리·F5-3v** | b12f19f8·729cdbe2 수용. 종전F15개 보존, 새 출처 추출 대역15/15. 장부 시험의 공통 자료 실패9건은 남음 |
| 수용 | **대기 대상 정리·독립 시험 보완** | [409차](evidence/v164-wait20-20261113/README.md). 합집합21·실제18클래스87곳. 실패42는 대기 경합40과 G1 시험 읽기2로 구분. 후속3f9cc926에서 음성 단언3곳 보완·관련19클래스 성공230/건너뜀4, 실패0 |
| 수용 | **N05 최종판·화면** | [N05](evidence/n05-final-0e1d2a02/README.md) K14~K23 39/39 대응, G4 운영0e1d2a02 확인 완료. G2·G3 미확정. [화면](evidence/screen-0e1d2a02/README.md) 7개 확인 수용, 대비 결함은 독립 frontend 후보로 보완 |
| 수용 | **G1 조사·음성 단언 후속** | [411차](evidence/g1-submit-boundary-20261113/README.md). 정지 트랜잭션 안 낡은 읽기, 실제 매도 접수 정상·제품 변경0. 인위적 미제출 의도의 폴러→청산 확인→정리 회복은 직접 호출로 확인 |
| 수용 | **근거 보존·시험 격리·시각 보완** | G1 커밋236/236·이번595/595. N15 PG13/13×2, b297 관련19클래스 성공230/건너뜀5. 전체 회귀1회는1,835 중 실패47로 기록. 후속 격리 뒤 차단0·제품 경합1실패. [413차](evidence/v166-isolation-20261115/README.md) |
| 범위 수용 | **ExecutorBarrier 전제 보완** | 작업자 시작 전 active 집계 기전 재현·시험 보완 수용. 과거1회 원인 확정은 유보하고 최종 회귀의 새 상태 기록 확인 |

기존 손실 SQL **10/10**·구판 V96 기동 **18/18**·복구 관문 **19/19**는 해당 입력의 근거다. 최종 jar be723125…의895항목/JARM은99e6ab10과 같다. 같은 입력 시험·빌드는 반복하지 않는다. 일시UNKNOWN은 기존 불명 경보·진입 제한 대상으로 기록한다. 과거60초 지연은 미확정이며 새 세션 생성과 T0는 최종 생성 묶음 검토 뒤 결정한다.

### 야간 작업 원칙 (KST 18:00~다음 날 08:00)

**12-04 사용자 특별 주말 지시:** 12-07 월요일08:00 KST까지 승인 범위 작업을 이어간다. Codex 핵심70%/Claude 보조30%, 현재 실매매·5만원 보호 유지, 다음 배포 승계 전 감시를 끊는 재기동 금지. 서버 읽기 관측 연장과 역할별 실행·인계는 [주말 계획](evidence/weekend-20261204/PLAN.md), 실제 기동/예약 가능 여부는 같은 폴더 RESULT·CHECKPOINT를 기준으로 한다. 열린 세션만으로 자동 재개를 보장하지 않는다.

**11-23(월)08:30까지의 특별 주말 작업창은 종료됐다. 현재는 [v1.218 일정](evidence/dec-launch-order-20261123/README.md)을 따른다.** 실제80% 확인 시 보존·대기하며 사용률 미확인은0으로 쓰지 않는다. 최대10분 보조 확인 뒤 작은 단위 독립 준비를 계속할 수 있다. N03 예약/타이머는 실제 목록과 실행 내용을 확인해 같은 회수의 중복을 막는다.

11-16~17의08:30 특별 인계 일정은 종료됐다. 해당 밤 세션은17:36경~07:56 중단돼 작업·감시가 없었고 N03은 아침에 늦게 읽었다. 이후에는 아래 상시 원칙을 적용한다.

**18:00 이후 작업을 시작하거나 계속하고 있으면, 다음 날 08:00까지 이미 승인된 범위에서 가능한 작업을 추가 착수 확인 없이 이어 간다.** 자정 이후 08:00 전 재개한 세션에도 같은 원칙을 적용한다. 사용자의 명시적인 중단·범위 변경 지시가 있으면 그 지시를 따른다.

- 한 항목 완료·중간 보고·일부 승인 대기만으로 전체 작업을 멈추지 않는다. 현재 지시의 다음 미완료 항목, 관련 검증, 실패 원인 조사, 근거 보존, 문서·인계 정리 순으로 이어 간다. 한 항목이 막히면 영향 없는 독립 항목을 진행한다.
- 새 결함은 기존 허용 범위에서 재현·원인 조사·최소 후보·관련 시험까지 진행한다. 새 정책·전략 조건·위험 한도 등의 결정이 필요하면 그 변경만 보류하고, 판단 자료를 준비하면서 다른 작업을 계속한다. 운영 변경과 권한이 필요한 조치는 기존 승인 범위를 따른다. 거부를 우회하거나 권한 설정을 넓히지 않는다.
- 예정된 N03 등 읽기 확인은 기존에 승인된 범위와 시각을 지킨다. 보고 생성 시각을 기다리는 동안 가능한 로컬 작업을 계속하며, 놓친 확인은 실제 읽은 시각과 미관측 구간을 적는다.
- 끝난 시험·네트워크 조회를 시간 채우기 목적으로 반복하지 않는다. 허용된 유의미한 작업이 모두 끝났거나 전부 외부 결정에 의존할 때만 완료·보류 이유와 다음 작업을 남기고 대기한다.
- 08:00까지 인계에 완료/미완료, 후보·근거 위치, 시험의 실패·건너뜀, 남은 판단, 마지막 실제 운영 읽기 시각을 정리한다. 진행 중인 장시간 작업은 상태와 결과 회수 방법을 남기고, 미완료 결과를 통과로 쓰지 않는다. 커밋·푸시는 기존 승인 범위에서 한다.
- 이 원칙은 실행 중인 세션의 작업 지속 지시다. 세션 종료 후 자동 재개·예약 실행·상시 감시가 보장된다는 뜻은 아니다. 중단 시간은 작업·감시 시간에 포함하지 않으며, 재개하면 저장된 진행 상태에서 이어 간다.

### 보완 뒤에도 닫지 않은 항목

- 보호선 캐시 갱신 전 신규·변경 포지션과 DYNAMIC 매도 실패 후 다음 점검 대기는 현재 한계로 명시한다.
- SchedulerProfileCleanupTest의 과거 60초 지연 전체 원인은 미확정이다. 확인한 제품 경합과 구분한다.
- G1 시험 읽기 결함은 종결했다. 주문 확인 경합 보완은 운영 반영 수용. 과거 운영 발생·G2 관계는 미확정이다.
- ExecutorBarrierTest 전체 실행1회 실패는 원인 미확정이다. 감시는 JDK17 web-api 범위이며 다른 모듈의 외부 연결은 미확인이다.
- N15 정리/대역 초기화 경계의 비동기 호출 수 오염은 고정 재현·시험 보완 수용이다. 자연 실패 두 건의 직접 식별자는 미확인으로 남기고 조사 가지를 고정 후보에 합치지 않는다.
- 11-09 Upbit 장애·218분 관측 기록 공백의 원인은 미확정이다. cron 시작 기록은 있어 “실행 누락”으로 단정하지 않는다.
- CryptoPanic HTTP403/reset·Claude 서술 실패는 회복 미확인이다. 캔들 뒤 수집·텔레그램2차 성공과 구분하며, PAPER 기회비용은 미확인이다. SSH 제한과 외부 통신 오류의 공통 원인은 입증되지 않았다.
- 옛 컨테이너 약 12:42~13:48 로그는 미확보다. 휴대폰 실제 수신도 미확인이다.

## 3. 전략 검증과 모의투자

**12월1~31일은 소액 고정코인 LIVE(특정 코인·특정 전략)와 DYNAMIC REAL(다수 코인 감시·특정 전략)의 수익성 자료 수집을 목표로 한다.** [12월 계획](DECEMBER_SMALL_LIVE_PLAN.md)에 따라 시장 상황별 성과와 향후 전략 선택형 LIVE의 기초 자료를 준비한다. 합산 예산100,000원·12월 허용손실40,000원은 확정했으며 실제 배정/월 한도 제어는 확인 전이다. 12월 말 평가와 기존56일 종료 규칙은 구분한다.

**시스템 회귀 통과와 전략 수익성은 별도로 판정한다.** 현재 DAILY_SMA20의 전향 모의 성과는 아직 없다.

| 항목 | 현재 결정 |
|---|---|
| 실행 모드 | 보완된 `LIVE_ALIGNED`를 새 세션에 선택 적용. 기존 키 없는 PAPER·사전 등록 66세션은 분리 |
| SMA20 전향 모의 | 단건 로컬 HTTP·PG 연결1/1 범위 수용. 음성4종 거절·재실행4/2·세션1개 유지. T0는 POST 전 날짜까지 고정한 첫09:00. 운영 생성 전 |
| 청산 A/B | 4쌍·8세션, 팔 모두 LIVE_ALIGNED. 세션당 10만원·1회 상한 2만원, **42일 탐색 설계** |
| A/B 핵심 차이 | A의 stopLossPct는 null, B는 5. 다른 입력은 고정 |
| 도구 | v4.2.3 보존·v4.2.4 시각 관문·배치57fefb0f 수용. 기존 모의9개 도구 보완 완료, 새 DYNAMIC 실전 시작안은 별도 준비. 불명 재전송 금지 |
| 해석 | 42일 결과로 실전 승격·증액을 자동 결정하지 않음. 12-01 전에 42일 검증 완료를 전제하지 않음 |
| 기존 66세션 | 중간 성과 비열람·기존 T0·평가 규칙 유지 |

설계·초기 진단은 [성적표 v2](evidence/scorecard-v2-20261110/README.md), 초기 통합 시험은 [v1.158](evidence/review-60777286/README.md), 최신 생성 도구의 수용 범위는 [v1.183](evidence/review-e0119f0a/README.md)를 참조한다. 과거 성적표와 미실행 초안을 현재 모의 성과로 세지 않는다.

## 4. 제한 실거래 시험의 고정 조건

| 항목 | 조건 |
|---|---|
| 목적 | 구현 일치·실제 체결 비용·잔액/수량 정산·중단 기능 확인. 8주 수익은 기록하며 지속 수익성 입증으로 쓰지 않음 |
| 전략·대상 | DAILY_SMA20, KRW-BTC 한 코인, H1으로 UTC 일봉 마감 확인, 20일 단순 평균 기준 보유/현금 |
| 실제 동작 | 순수 SMA 신호에 기존 관문·회차 승인/만료·손절/익절/추적·전략 SELL 제한이 함께 적용됨 |
| SID 203 | 초기 20,200원, 1회 최대 20,000원, stopLossPct 5, maxHoldHours 0. 현재 CREATED 유지 |
| 풀·한도 | 총 100,000원·포지션당 20,000원·동시 최대 3개. 이 시험은 BTC 포지션 1개 |
| 중단선 | 누적 −15,000원, 24시간 −3,000원, CAPITAL_LOSS −15%, MAX_DRAWDOWN −20%, CB_REPEAT ≥3, 왕복 실측 비용 >0.40% |
| 추가 중단 | 정상 보호 규칙으로 설명되지 않는 구현 불일치, 정산 불일치, 주문 상태 불명. 구체 대응은 실행 절차 §6-2 |
| 기간 | 실제 started_at부터 56일 또는 중단 중 먼저 오는 시점. 추가 입금·증액·자동 연장·임의 재개 없음 |

원래 개발 자료·계산 전 규칙·계산 결과는 [보존본 §1~§4](LIMITED_LIVE_TEST_PLAN_ARCHIVE_20261112.md)에 그대로 있다. 과거의 잘못된 문구와 정정 이력도 그곳에 남긴다.

## 5. 다음 일정과 운영 변경의 경계

| 시점 | 할 일 |
|---|---|
| 다음 N03 | 11-23 22:00(장부 없음)·22:14 예정은4bc9e12a 등록 보고. 이번에 목록/실행 미조회. 실제 목록/완료 확인 후 실행 주체1개 유지, 없고 미실행이면 기존 같은1회 회수만 복원 가능. 반복/재생성/재전송·운영cron 변경 없음 |
| 오늘11-23 | **r5 범위 수용→수집안2곳 마감→승인·인수표→운영 단계 판정 대기**([v1.230](evidence/review-80d4e4a3/README.md)). 독립 준비 완료 뒤 FD/FE를 끌어와 개발하지 않음. post20·소유 없는LIVE7,225행 미확정·추가 운영 미승인 유지 |
| 11-24 18:00 /11-25 18:00 목표 | 비용 관문·단독 계좌 대조·D81 배포/복구·운영자 인수 제출안→승인된 경우 배포와 직후 관측. 날짜만으로 실행하지 않음 |
| 11-27 17:00 | 다섯 시작조건 중간 판정. 고정1과동적1을 각각 시작 가능/보류로 구분, 미해결 안전 조건을 완화하지 않음 |
| 11-23~11-27 | N05 운영 SHA 재확인 후 이번 최종판 근거 연결, 변경 시 영향 범위 대조 |
| 11-30 18:00 | N06: 최종 원본 S, 운영 핀·설치판·역할·실행 사본·복구 기준 고정. 최종 S에서 F3를 다시 추출 |
| 12-01 08:30 KST | F1 실제 직전 확인·휴대폰 수신 확인 |
| 12-01 08:50~08:55 | 조건을 충족한 경우에만 F2로 SID 203 시작 요청 1회. 놓치면 START_DATE를 다음 대응 가능 날짜로 고정하고 다음 08:50 창 사용 |
| 12-01 09:15 | F3 첫 일봉 판단·주문·정산 대조. 다이나믹 시작은 독립 준비/승인에 따름 |

최종 S는 **미확정**이다. F/F1/N06 운영 핀은v1.176에서 실제 운영값으로 갱신했다. 한도·장부·cron은 유지한다. 연결 획득 시간 초과는 P0로 즉시 보고한다. 새 미해명 이상은 원문을 보존·보고하고 운영 변경을 멈추되 독립 로컬 분석은 계속한다.

## 6. 문서 갱신 방법

- 이 문서에는 **현재 상태·남은 작업·최신 결정 링크**만 갱신한다. 지난 판정 전문과 실행 로그를 계속 덧붙이지 않는다.
- 명령은 [실행 절차](LIMITED_LIVE_TEST_RUNBOOK.md), 결과 원문은 해당 `docs/evidence/` 폴더, 작업 이력은 PROGRESS에 둔다. 동일 명령을 여러 문서에서 고치지 않는다.
- 실행 절차 변경 때는 출처 SHA·블록 해시·관련 추출 도구를 함께 확인한다. F5-3v는 RUNBOOK에서 F3를 꺼내는 새 블록이며 종전15개 원문은 보존했다.
- 기존 “계획 §5-9 1~126” 참조는 **보존본의 기존 번호**로 읽는다. 과거 근거와 체크섬을 새 문서 구조에 맞춰 고쳐 쓰지 않는다.
- 보존본은 2026-11-12 분리 직전 원문 그대로 고정한다. 이후 결과는 새 근거 폴더와 현재 목록으로 연결한다.

정리 근거·원문 해시·F 블록 대조·도구 참조 검증은 [문서 분리 기록](evidence/plan-reorganization-20261112/README.md)에 남긴다.
