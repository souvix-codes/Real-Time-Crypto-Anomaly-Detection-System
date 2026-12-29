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
ORDER BY time ASC
LIMIT 20;

