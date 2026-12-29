-- 1. Inspect recent ticks
SELECT * FROM crypto_ticks
ORDER BY
 time DESC
LIMIT 50;

-- 2. Inspect recent 1-minute OHLCV candles
SELECT * FROM one_minute_candle
ORDER BY bucket DESC
LIMIT 50;

-- 3. Inspect detected market anomalies (score >= 0.65 or rule triggered)
SELECT 
    time, 
    symbol, 
    anomaly_type, 
    ROUND(anomaly_score::numeric, 2) AS score, 
    ROUND(price::numeric, 2) AS price, 
    ROUND(return_pct::numeric, 2) AS return_pct,
    ROUND(z_score::numeric, 2) AS z_score,
    details
FROM market_anomalies
WHERE is_anomaly = true
ORDER BY time DESC
LIMIT 20;

-- 4. Anomaly score time series (for Grafana panel)
SELECT
    time,
    anomaly_score,
    z_score
FROM market_anomalies
WHERE symbol = 'BTC/USD'
ORDER BY time DESC
LIMIT 100;

-- 5. Anomaly distribution breakdown
SELECT 
    symbol, 
    anomaly_type, 
    COUNT(*) AS event_count,
    ROUND(AVG(anomaly_score)::numeric, 2) AS avg_score,
    ROUND(MAX(anomaly_score)::numeric, 2) AS max_score
FROM market_anomalies
WHERE is_anomaly = true
GROUP BY symbol, anomaly_type
ORDER BY event_count DESC;