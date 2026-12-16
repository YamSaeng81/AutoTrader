package com.cryptoautotrader.api.repository;

import com.cryptoautotrader.api.entity.BacktestJobEntity;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.boot.test.autoconfigure.orm.jpa.TestEntityManager;
import org.springframework.test.context.ActiveProfiles;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * {@link BacktestJobRepository#updateStatusIfNotCancelled} 의 실제 JPQL 실행 검증 (H2 인메모리, PostgreSQL 모드).
 *
 * <p>최종 상태 갱신이 이미 CANCELLED 인 행을 덮어쓰지 않는지, 그 외 상태는 정상 반영되는지를
 * 영속성 컨텍스트를 비운 뒤 DB 재조회로 확인한다.
 */
@DataJpaTest
@ActiveProfiles("test")
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@DisplayName("BacktestJobRepository 조건부 최종 상태 갱신 — 실제 JPQL(H2)")
class BacktestJobRepositoryUpdateQueryTest {

    @Autowired private BacktestJobRepository repository;
    @Autowired private TestEntityManager em;

    private Long persistJob(String status, String errorMessage) {
        BacktestJobEntity job = BacktestJobEntity.builder()
                .jobType("SINGLE")
                .status(status)
                .coinPair("KRW-BTC")
                .strategyName("DAILY_SMA20")
                .timeframe("H1")
                .completedChunks(3)
                .errorMessage(errorMessage)
                .build();
        Long id = em.persistAndFlush(job).getId();
        em.clear();
        return id;
    }

    private BacktestJobEntity reload(Long id) {
        em.clear();
        return repository.findById(id).orElseThrow();
    }

    @Test
    @DisplayName("RUNNING 작업은 COMPLETED 로 갱신되고 영향 행 1, 재조회 시 완료 청크·실행 ID 가 반영된다")
    void runningJobCompleted() {
        Long id = persistJob("RUNNING", null);

        int updated = repository.updateStatusIfNotCancelled(id, "COMPLETED", 10, 999L, null);

        assertThat(updated).isEqualTo(1);
        BacktestJobEntity after = reload(id);
        assertThat(after.getStatus()).isEqualTo("COMPLETED");
        assertThat(after.getCompletedChunks()).isEqualTo(10);
        assertThat(after.getBacktestRunId()).isEqualTo(999L);
        assertThat(after.getUpdatedAt()).isNotNull();
    }

    @Test
    @DisplayName("CANCELLED 작업은 영향 행 0 이고 상태·오류 메시지·청크가 덮어쓰이지 않고 보존된다")
    void cancelledJobPreserved() {
        Long id = persistJob("CANCELLED", "사용자 취소");

        int updated = repository.updateStatusIfNotCancelled(id, "COMPLETED", 10, 999L, null);

        assertThat(updated).isZero();
        BacktestJobEntity after = reload(id);
        assertThat(after.getStatus()).isEqualTo("CANCELLED");
        assertThat(after.getErrorMessage()).isEqualTo("사용자 취소");
        assertThat(after.getCompletedChunks()).isEqualTo(3);
        assertThat(after.getBacktestRunId()).isNull();
    }

    @Test
    @DisplayName("PENDING 작업은 FAILED 로 갱신되고 영향 행 1, 오류 메시지가 반영된다")
    void pendingJobFailed() {
        Long id = persistJob("PENDING", null);

        int updated = repository.updateStatusIfNotCancelled(id, "FAILED", 0, null, "오류");

        assertThat(updated).isEqualTo(1);
        BacktestJobEntity after = reload(id);
        assertThat(after.getStatus()).isEqualTo("FAILED");
        assertThat(after.getCompletedChunks()).isZero();
        assertThat(after.getErrorMessage()).isEqualTo("오류");
    }

    @Test
    @DisplayName("존재하지 않는 ID 는 영향 행 0 을 반환한다")
    void missingJobReturnsZero() {
        assertThat(repository.updateStatusIfNotCancelled(987_654L, "COMPLETED", 1, 1L, null)).isZero();
    }
}
