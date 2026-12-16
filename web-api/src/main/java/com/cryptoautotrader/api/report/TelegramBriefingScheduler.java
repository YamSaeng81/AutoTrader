package com.cryptoautotrader.api.report;

import lombok.RequiredArgsConstructor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * 매일 오전 5시(KST) 텔레그램 아침 시황 브리핑 스케줄러.
 *
 * <p>Discord 07:00 브리핑({@code MorningBriefingScheduler})과 별개로,
 * 대형/중형 코인 48h 추세 + 시스템 자기진단 + 뉴스 이슈를 텔레그램으로 발송한다.</p>
 *
 * <p>FD05 1차: LLM·뉴스·외부 HTTP 호출이 수십 초 걸릴 수 있으므로 {@code taskScheduler}(8스레드)를
 * 장시간 점유하지 않도록 {@code taskExecutor}로 비동기 오프로드한다.</p>
 */
@Component
@RequiredArgsConstructor
public class TelegramBriefingScheduler {

    private static final Logger log = LoggerFactory.getLogger(TelegramBriefingScheduler.class);

    private final TelegramBriefingComposer composer;

    @Autowired(required = false)
    @Qualifier("taskExecutor")
    private Executor taskExecutor;

    private final AtomicBoolean running = new AtomicBoolean(false);

    @Scheduled(cron = "0 0 5 * * *", zone = "Asia/Seoul")
    public void sendMorningBriefing() {
        if (!running.compareAndSet(false, true)) {
            log.warn("[TelegramBriefingScheduler] 이전 아침 브리핑이 아직 실행 중 — 중복 실행 스킵");
            return;
        }
        Runnable task = () -> {
            log.info("[TelegramBriefingScheduler] 05:00 아침 시황 브리핑 전송 시작");
            try {
                boolean allOk = composer.sendMorningBriefingWithResult();
                if (!allOk) {
                    log.warn("[TelegramBriefingScheduler] 05:00 아침 시황 브리핑 일부 또는 전체 전송 실패 (이력 확인 필요)");
                }
            } catch (Exception e) {
                log.error("[TelegramBriefingScheduler] 브리핑 전송 실패", e);
            } finally {
                running.set(false);
            }
        };
        if (taskExecutor == null) {
            task.run();
            return;
        }
        try {
            taskExecutor.execute(task);
        } catch (RejectedExecutionException e) {
            running.set(false);
            log.error("[TelegramBriefingScheduler] taskExecutor 큐 포화로 브리핑 실행 제출 실패", e);
        }
    }
}
