package com.cryptoautotrader.api.service;

import lombok.RequiredArgsConstructor;
import org.springframework.context.event.EventListener;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/** 복구 발생 시 동기 해제한다. 지연된 비동기 재시작이 다음 장애의 보류를 해제하면 안 된다. */
@Component
@RequiredArgsConstructor
public class ExchangeOutageRecoveryListener {
    private final ExchangeOutageEntryHold hold;
    private final ExchangeOutageNotifications notifications;

    @EventListener
    @Order(0)
    public void onRecovered(ExchangeRecoveredEvent event) {
        if (hold.update("UP", 0)) notifications.released();
    }
}
