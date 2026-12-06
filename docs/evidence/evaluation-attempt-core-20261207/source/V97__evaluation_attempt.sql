-- No FK to session/order rows: claims commit independently of trading transactions.
CREATE TABLE evaluation_attempt (
    engine VARCHAR(10) NOT NULL CHECK (engine IN ('LIVE','DYNAMIC','PAPER')),
    trading_mode VARCHAR(5) NOT NULL CHECK (trading_mode IN ('REAL','PAPER')),
    session_id BIGINT NOT NULL CHECK (session_id > 0),
    run_started_at TIMESTAMP(6) WITH TIME ZONE NOT NULL,
    ruleset_hash VARCHAR(64) NOT NULL,
    coin_pair VARCHAR(32) NOT NULL,
    timeframe VARCHAR(10) NOT NULL,
    closed_candle_time TIMESTAMP(6) WITH TIME ZONE NOT NULL,
    claimed_at TIMESTAMP(6) WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (engine <> 'PAPER' OR trading_mode = 'PAPER'),
    PRIMARY KEY (engine, trading_mode, session_id, run_started_at,
                 ruleset_hash, coin_pair, timeframe, closed_candle_time)
);
