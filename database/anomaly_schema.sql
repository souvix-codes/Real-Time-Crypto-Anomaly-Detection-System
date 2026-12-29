-- Hypertable for storing real-time ML anomaly detection metrics
CREATE TABLE IF NOT EXISTS market_anomalies (
    time TIMESTAMPTZ NOT NULL,
    symbol TEXT NOT NULL,
    price DOUBLE PRECISION NOT NULL,
    anomaly_score DOUBLE PRECISION NOT NULL,  -- 0.0 (normal) to 1.0 (extreme anomaly)
    is_anomaly BOOLEAN NOT NULL DEFAULT FALSE,
    anomaly_type TEXT NOT NULL DEFAULT 'NORMAL', -- 'NORMAL', 'FLASH_CRASH', 'PUMP_SPIKE', 'VOLATILITY_BURST', 'VOLUME_SHOCK'
    z_score DOUBLE PRECISION,
    return_pct DOUBLE PRECISION,
    volatility DOUBLE PRECISION,
    details JSONB
);

-- Convert to TimescaleDB hypertable partitioned by time
SELECT create_hypertable('market_anomalies', 'time', if_not_exists => TRUE);

-- Create fast lookup index on symbol and time
CREATE INDEX IF NOT EXISTS idx_market_anomalies_symbol_time 
ON market_anomalies (symbol, time DESC);
