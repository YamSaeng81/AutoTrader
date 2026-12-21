package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.discord.DiscordWebhookClient;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import java.util.List;

/** 알림 실패가 장애 방어 처리를 막지 않도록 격리한다. */
@Component
@RequiredArgsConstructor
@Slf4j
public class ExchangeOutageNotifications {
    private final TelegramNotificationService telegram;
    private final DiscordWebhookClient discord;
    public void outcome(String kind, List<String> stopped, List<String> held, List<String> failed) {
        send(kind + " 시세 장애 처리\n정지: " + stopped + "\n신규 진입 보류로 RUNNING 유지: " + held + "\n실패(수동 확인): " + failed, false);
    }
    /** 점검 요청만 실패하고 다른 시세 경로는 정상 — 장애 선언(정지·청산) 보류, 신규 진입만 보류. 실패 구간당 1회. */
    public void probeOnlyFailure(int failures, String evidence) {
        send("업비트 상태 점검(market/all)만 연속 " + failures + "회 실패 — 다른 시세 경로 정상(" + evidence
                + ")\n장애 선언·비상정지 보류, 신규 진입만 보류(점검 성공 시 해제)", false);
    }
    public void released() { send("업비트 시세 API(market/all) UP 복구 — 신규 진입 보류 해제", true); }
    private void send(String message, boolean released) {
        String type = released ? "EXCHANGE_OUTAGE_HOLD_RELEASED" : "EXCHANGE_OUTAGE_HOLD";
        try { telegram.notifyExchangeOutageHold(message, released); }
        catch (Exception e) { log.error("시세 장애 보류 Telegram 알림 실패", e); }
        try {
            if (discord != null) discord.sendEmbed("ALERT", discord.embed("시세 장애 진입 보류", message,
                    released ? DiscordWebhookClient.COLOR_GREEN : DiscordWebhookClient.COLOR_YELLOW), type);
        } catch (Exception e) { log.error("시세 장애 보류 Discord 알림 실패", e); }
    }
}
