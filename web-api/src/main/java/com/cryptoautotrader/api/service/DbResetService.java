package com.cryptoautotrader.api.service;

import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * DB 초기화 서비스 — 카테고리별 테이블 삭제
 * 비밀번호 인증 후 사용 가능
 */
@Service
@Slf4j
public class DbResetService {

    /**
     * 초기화 확인 비밀번호. {@code DB_RESET_PASSWORD} 환경변수로만 주입한다.
     *
     * <p>미설정(빈 문자열)이면 {@link #checkPassword}가 항상 false를 반환해
     * <b>모든 초기화를 거부</b>한다 — 설정 누락이 "누구나 초기화 가능"으로
     * 이어지지 않도록 fail-closed로 둔다.</p>
     */
    private final String resetPassword;

    private final JdbcTemplate jdbc;

    public DbResetService(JdbcTemplate jdbc,
                          @Value("${db-reset.password:}") String resetPassword) {
        this.jdbc = jdbc;
        this.resetPassword = resetPassword == null ? "" : resetPassword;
        if (this.resetPassword.isBlank()) {
            log.warn("DB_RESET_PASSWORD 미설정 — DB 초기화 기능이 비활성화됩니다(모든 요청 거부).");
        }
    }

    /** DB_RESET_PASSWORD가 주입됐는지 — false면 초기화 기능 자체가 꺼진 상태다. */
    public boolean isEnabled() {
        return !resetPassword.isBlank();
    }

    public boolean checkPassword(String password) {
        if (resetPassword.isBlank()) {
            log.warn("DB 초기화 시도 거부 — DB_RESET_PASSWORD가 설정되지 않았습니다.");
            return false;
        }
        if (password == null) return false;
        // 타이밍 공격 방지를 위해 상수 시간 비교
        return MessageDigest.isEqual(
                password.getBytes(StandardCharsets.UTF_8),
                resetPassword.getBytes(StandardCharsets.UTF_8));
    }

    /** 카테고리별 레코드 수 조회 (초기화 전 미리보기) */
    public Map<String, Object> getStats() {
        Map<String, Object> stats = new LinkedHashMap<>();

        // 백테스트
        Map<String, Long> backtest = new LinkedHashMap<>();
        backtest.put("backtest_run",     count("SELECT COUNT(*) FROM backtest_run"));
        backtest.put("backtest_metrics", count("SELECT COUNT(*) FROM backtest_metrics"));
        backtest.put("backtest_trade",   count("SELECT COUNT(*) FROM backtest_trade"));
        stats.put("backtest", backtest);

        // 모의투자
        Map<String, Long> paper = new LinkedHashMap<>();
        paper.put("virtual_balance", count("SELECT COUNT(*) FROM paper_trading.virtual_balance"));
        paper.put("position",        count("SELECT COUNT(*) FROM paper_trading.position"));
        paper.put("order",           count("SELECT COUNT(*) FROM paper_trading.\"order\""));
        paper.put("strategy_log",    count("SELECT COUNT(*) FROM paper_trading.strategy_log"));
        paper.put("trade_log",       count("SELECT COUNT(*) FROM paper_trading.trade_log"));
        stats.put("paperTrading", paper);

        // 실전매매
        Map<String, Long> live = new LinkedHashMap<>();
        live.put("live_trading_session", count("SELECT COUNT(*) FROM live_trading_session"));
        live.put("position",             count("SELECT COUNT(*) FROM position WHERE session_id IS NOT NULL AND session_kind = 'LIVE'"));
        live.put("order",                count("SELECT COUNT(*) FROM \"order\" WHERE session_id IS NOT NULL AND session_kind = 'LIVE'"));
        live.put("strategy_log",         count("SELECT COUNT(*) FROM strategy_log WHERE session_type = 'LIVE'"));
        live.put("trade_log",            count("SELECT COUNT(*) FROM trade_log WHERE order_id IN (SELECT id FROM \"order\" WHERE session_id IS NOT NULL AND session_kind = 'LIVE')"));
        stats.put("liveTrading", live);

        return stats;
    }

    /** 백테스트 데이터 초기화 */
    @Transactional
    public Map<String, Integer> resetBacktest() {
        log.warn("백테스트 데이터 초기화 시작");
        Map<String, Integer> result = new LinkedHashMap<>();
        result.put("backtest_trade",   jdbc.update("DELETE FROM backtest_trade"));
        result.put("backtest_metrics", jdbc.update("DELETE FROM backtest_metrics"));
        result.put("backtest_run",     jdbc.update("DELETE FROM backtest_run"));
        log.warn("백테스트 데이터 초기화 완료: {}", result);
        return result;
    }

    /** 비활성 초기화 범주 — 비밀번호·표 상태와 무관하게 DELETE 전에 거절한다 (삭제 보호 2026-12-01). */
    public static final java.util.Set<String> DISABLED_TARGETS = java.util.Set.of("LIVE_TRADING", "PAPER_TRADING");

    /** 초기화 범주 비활성 거절. IllegalStateException 이므로 전역 처리기가 상태 충돌(409 CONFLICT)로 응답한다. */
    public static class ResetDisabledException extends IllegalStateException {
        public ResetDisabledException(String message) {
            super(message);
        }
    }

    /**
     * 모의투자 데이터 초기화 — <b>비활성</b> (삭제 보호 2026-12-01).
     *
     * <p>보존 대상 모의 522~587 을 포함해 모의 기록 전부를 지우는 경로라 쓰지 않는다. 종전 DELETE 문(고정 스키마에 없는
     * {@code paper_trading.trade_log}·{@code strategy_log} 문장 포함)은 이 메서드에서 모두 제거됐고 과거 Git(44ab73de)에만 남아 있다.
     * 없는 표 문장을 고쳐 기능을 되살리지 않는다. 개별 정리는 보호가 걸린 모의 이력 삭제를 쓴다.</p>
     */
    public Map<String, Integer> resetPaperTrading() {
        throw new ResetDisabledException("모의투자 초기화는 비활성입니다 — 보존 대상(522~587 등) 모의 기록을 일괄 삭제하지 않습니다.");
    }

    /**
     * 실전매매 데이터 초기화 — <b>비활성</b>.
     *
     * <p>position/"order" 의 session_id 는 라이브·동적 세션이 공유하는 다형 참조라
     * {@code session_kind = 'LIVE'} 로 반드시 좁혀야 한다. 이 조건이 없으면 "실전매매 초기화"가
     * 동적 세션의 포지션·주문까지 함께 지운다 (V51/V52 참조).</p>
     */
    public Map<String, Integer> resetLiveTrading() {
        // 🔴 삭제 보호(2026-12-01): REAL/PAPER·RUNNING·한도 회원을 가리지 않고 LIVE 세션 표 전체와 주문·포지션을 물리 삭제하던 경로다.
        //    운용 중 세션과 누적 한도 원장을 지울 수 있으므로 비활성화한다(DELETE 문 전에 거절). 종전 SQL 은 이력(44ab73de)에 있다.
        throw new ResetDisabledException("실전매매 초기화는 비활성입니다 — 실전 세션·주문·포지션은 원장 보존 대상입니다.");
    }

    private long count(String sql) {
        try {
            Long val = jdbc.queryForObject(sql, Long.class);
            return val != null ? val : 0L;
        } catch (Exception e) {
            log.warn("통계 조회 실패: {} — {}", sql, e.getMessage());
            return -1L;
        }
    }
}
