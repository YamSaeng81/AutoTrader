package com.cryptoautotrader.api.service;

import org.springframework.stereotype.Component;

/** 시세 장애 메모리 진입 보류. FD01 및 PAPER와 독립이다. */
@Component
public class ExchangeOutageEntryHold {
    public static final String EXCHANGE_OUTAGE_HOLD = "EXCHANGE_OUTAGE_HOLD";
    private volatile boolean held;
    public synchronized void hold() { held = true; }
    /** 실패 이후에는 UP 복구 시에만 해제한다. */
    public synchronized boolean update(String status, int failures) {
        if ("DOWN".equals(status) || failures > 0) held = true;
        else if ("UP".equals(status)) {
            boolean released = held;
            held = false;
            return released;
        }
        return false;
    }
    public String preCheckBlockReason() {
        return held ? "업비트 시세 API(market/all) 장애로 신규 진입 보류" : null;
    }
    public CapitalReservationService.Decision checkForEntry() {
        String reason = preCheckBlockReason();
        return reason == null ? null : CapitalReservationService.Decision.reject(EXCHANGE_OUTAGE_HOLD, reason);
    }
}
