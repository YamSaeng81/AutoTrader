package com.cryptoautotrader.api.repository;

import com.cryptoautotrader.api.entity.TelegramNotificationLogEntity;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

import java.time.Instant;

public interface TelegramNotificationLogRepository extends JpaRepository<TelegramNotificationLogEntity, Long> {

    Page<TelegramNotificationLogEntity> findAllByOrderBySentAtDesc(Pageable pageable);

    /** 지정 유형·성공 여부·시각 이후 발송 이력 존재 여부 — FD05 워치독 DB 근거 조회 */
    boolean existsByTypeAndSuccessAndSentAtGreaterThanEqual(String type, boolean success, Instant since);

    /** 지정 유형·성공 여부·시각 이후 특정 중복 방지 키가 포함된 이력 존재 여부 */
    boolean existsByTypeAndSuccessAndSentAtGreaterThanEqualAndMessageTextContaining(
            String type, boolean success, Instant since, String token);

    /** 지정 유형·시각 이후 특정 중복 방지 키가 포함된 전체 시도 건수(장애 시 무한 경보 상한용) */
    long countByTypeAndSentAtGreaterThanEqualAndMessageTextContaining(
            String type, Instant since, String token);
}
