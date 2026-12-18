package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

/** 거래소 DOWN 전용 노출 판정. 조회 불명은 비상 정지를 선택한다. */
@Service
@RequiredArgsConstructor
@Slf4j
public class ExchangeExposureService {
    private final PositionRepository positions;
    private final OrderRepository orders;
    public boolean hasExposure(String kind, Long sessionId) {
        try {
            if (positions.findBySessionKindAndSessionId(kind, sessionId).stream()
                    .anyMatch(p -> !"CLOSED".equals(p.getStatus()))) return true;
            return orders.findBySessionKindAndSessionIdOrderByCreatedAtDesc(kind, sessionId).stream()
                    .anyMatch(o -> OrderExecutionEngine.ACTIVE_STATES.contains(o.getState())
                            || "wait".equalsIgnoreCase(o.getState()));
        } catch (Exception e) {
            log.error("시세 장애 노출 판정 실패 ({} #{}): {}", kind, sessionId, e.toString());
            return true;
        }
    }
}
