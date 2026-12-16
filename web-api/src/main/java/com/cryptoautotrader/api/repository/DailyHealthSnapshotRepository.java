package com.cryptoautotrader.api.repository;

import com.cryptoautotrader.api.entity.DailyHealthSnapshotEntity;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Repository;

import java.time.Instant;
import java.util.List;

@Repository
public interface DailyHealthSnapshotRepository extends JpaRepository<DailyHealthSnapshotEntity, Long> {

    /** 최신순 이력 조회 (화면·수동 확인용) */
    List<DailyHealthSnapshotEntity> findAllByOrderByCheckedAtDesc(Pageable pageable);

    /** 지정 시각 이후 특정 상태(예: OK)의 스냅샷 존재 여부 — FD05 워치독 DB 근거 조회 */
    boolean existsByStatusAndCheckedAtGreaterThanEqual(String status, Instant since);

    /** 지정 시각 이후 임의 상태의 스냅샷 존재 여부(실패 스냅샷 구분용) */
    boolean existsByCheckedAtGreaterThanEqual(Instant since);
}
