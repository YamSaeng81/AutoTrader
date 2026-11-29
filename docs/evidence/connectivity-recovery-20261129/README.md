# 시세 통신 현재 상태 확인

11-29 10:00 정기 보고의 미분류 ERROR2건은00:00:51 KST REST ticker fallback 시간 초과와00:01:29 WebSocket Connection reset이다. 시세/거래 감시 경로와 관련 있으므로 보조 뉴스 오류로 분류하지 않는다.

14:32:43 KST 실제 읽기1회: WebSocket available/connected=true, ETH 구독 중·보고된 시세 age3초·양수 가격, 거래소 health UP/18ms, BTC·ETH REST 시세 양수다. 마지막 pong 보고 age84초, reconnect_count1이다. BTC는 현재 미구독이고 과거 캐시 age40,602초이므로 BTC WebSocket이 신선하다고 판정하지 않는다. BTC REST 조회는 성공했다.

이 결과는 현재 ETH 연결/REST 조회의 회복 근거다. 밤사이 정확한 복구 시각과 장애 지속 시간은 미확인이다. 강제 재접속·재기동은 하지 않았다. 당시 실제 보유가 없었다는 기존 시험 결과와 현재 연결 정상은 서로 다른 근거이며, 앞으로 오류가 없다는 보장은 아니다.

read_recovery.py는 필요한 상태·양수 여부·시각만 반출한다. 토큰과 API 응답 원문을 저장소에 넣지 않았다. transport rc0·stderr0바이트다.
