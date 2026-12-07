-- No FK to session/order rows: claims commit independently of trading transactions.
CREATE TABLE evaluation_attempt (
    engine VARCHAR(10) NOT NULL CHECK (engine IN ('LIVE','DYNAMIC','PAPER')),
    trading_mode VARCHAR(5) NOT NULL CHECK (trading_mode IN ('REAL','PAPER')),
    session_id BIGINT NOT NULL CHECK (session_id > 0),
    run_started_at TIMESTAMP(6) WITH TIME ZONE NOT NULL,
    ruleset_hash VARCHAR(12) NOT NULL CHECK (char_length(ruleset_hash) = 12),
    coin_pair VARCHAR(32) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    closed_candle_time TIMESTAMP(6) WITH TIME ZONE NOT NULL,
    claimed_at TIMESTAMP(6) WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (engine <> 'PAPER' OR trading_mode = 'PAPER'),
    CHECK (engine <> 'LIVE' OR trading_mode = 'REAL'),
    -- Mode and ruleset are audit facts, not a second chance for an existing run/bar.
    PRIMARY KEY (engine, session_id, run_started_at, coin_pair, timeframe, closed_candle_time)
);

-- A stream watermark preserves the old in-memory monotonic-time contract across boots.
-- Only this ledger owns/locks the cursor; session/account/order rows are not referenced.
CREATE TABLE evaluation_cursor (
    engine VARCHAR(10) NOT NULL CHECK (engine IN ('LIVE','DYNAMIC','PAPER')),
    session_id BIGINT NOT NULL CHECK (session_id > 0),
    run_started_at TIMESTAMP(6) WITH TIME ZONE NOT NULL,
    coin_pair VARCHAR(32) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    last_closed_candle_time TIMESTAMP(6) WITH TIME ZONE,
    PRIMARY KEY (engine,session_id,run_started_at,coin_pair,timeframe)
);
