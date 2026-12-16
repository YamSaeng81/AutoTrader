package com.cryptoautotrader.api.repository;

import com.cryptoautotrader.api.entity.BacktestJobEntity;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

public interface BacktestJobRepository extends JpaRepository<BacktestJobEntity, Long> {
    List<BacktestJobEntity> findAllByOrderByCreatedAtDesc();
    List<BacktestJobEntity> findByStatusIn(List<String> statuses);

    /**
     * 최종 상태를 원자적으로 갱신하되, DB 가 이미 CANCELLED 이면 덮어쓰지 않는다.
     * 벌크 UPDATE 는 @PreUpdate 를 거치지 않으므로 updatedAt 을 직접 갱신한다.
     *
     * @return 영향 행 수 (0 이면 이미 CANCELLED 이거나 행이 없음)
     */
    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Transactional
    @Query("UPDATE BacktestJobEntity j SET j.status = :status, j.completedChunks = :completedChunks, "
            + "j.backtestRunId = :backtestRunId, j.errorMessage = :errorMessage, j.updatedAt = CURRENT_TIMESTAMP "
            + "WHERE j.id = :id AND j.status <> 'CANCELLED'")
    int updateStatusIfNotCancelled(@Param("id") Long id,
                                   @Param("status") String status,
                                   @Param("completedChunks") Integer completedChunks,
                                   @Param("backtestRunId") Long backtestRunId,
                                   @Param("errorMessage") String errorMessage);
}
