import json
import logging
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database.connection import get_connection
from ml.anomaly_detector import MarketAnomalyDetector, MODELS_DIR

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ml_backfill")


def backfill_symbol(symbol: str, window_size: int = 30):
    conn = get_connection()
    conn.autocommit = True

    try:
        query = """
            SELECT bucket AS time, symbol, open, high, low, close, day_volume
            FROM one_minute_candle
            WHERE symbol = %s
            ORDER BY bucket ASC
        """
        logger.info(f"Fetching candles for {symbol}...")
        with conn.cursor() as cur:
            cur.execute(query, (symbol,))
            rows = cur.fetchall()
            if not rows:
                logger.warning(f"No candles found for {symbol} in one_minute_candle.")
                return

            cols = [desc[0] for desc in cur.description]
            df = pd.DataFrame(rows, columns=cols)

        logger.info(f"Loaded {len(df)} candles for {symbol}. Fitting model...")
        detector = MarketAnomalyDetector()
        safe_sym = symbol.replace("/", "_").lower()
        model_path = MODELS_DIR / f"anomaly_{safe_sym}.joblib"
        detector.fit(df, model_path=model_path)

        logger.info(f"Scoring historical candles (window_size={window_size})...")
        records = []
        anomalies_found = 0

        for i in range(window_size, len(df)):
            sub_df = df.iloc[i - window_size : i + 1]
            res = detector.score_latest(sub_df)
            if res["is_anomaly"]:
                anomalies_found += 1

            records.append((
                res["time"],
                res["symbol"],
                res["price"],
                res["anomaly_score"],
                res["is_anomaly"],
                res["anomaly_type"],
                res["z_score"],
                res["return_pct"],
                res["volatility"],
                json.dumps(res["details"]),
            ))

        logger.info(f"Writing {len(records)} scored records to market_anomalies ({anomalies_found} anomalies detected)...")
        insert_sql = """
            INSERT INTO market_anomalies (
                time, symbol, price, anomaly_score, is_anomaly, anomaly_type,
                z_score, return_pct, volatility, details
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING;
        """
        with conn.cursor() as cur:
            cur.executemany(insert_sql, records)

        logger.info(f"Backfill complete for {symbol}! Detected {anomalies_found} anomalies.")

    finally:
        conn.close()


def main():
    symbols = ["BTC/USD", "AAPL"]
    for s in symbols:
        backfill_symbol(s)


if __name__ == "__main__":
    main()
