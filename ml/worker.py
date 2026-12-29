import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import pandas as pd
import psycopg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database.connection import get_connection
from ml.anomaly_detector import MarketAnomalyDetector, MODELS_DIR

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("ml_anomaly_worker")

DEFAULT_SYMBOLS = ["BTC/USD", "ETH/USD", "AAPL", "MSFT"]


class AnomalyWorker:
    """Real-time background worker that scores live market data for anomalies and writes metrics to TimescaleDB."""

    def __init__(
        self,
        symbols: Optional[List[str]] = None,
        poll_interval_seconds: int = 5,
        lookback_candles: int = 60,
    ):
        self.symbols = symbols or DEFAULT_SYMBOLS
        self.poll_interval = poll_interval_seconds
        self.lookback_candles = lookback_candles
        self.detectors = {}
        self.conn: Optional[psycopg.Connection] = None

    def _get_db(self) -> psycopg.Connection:
        if self.conn is None or self.conn.closed:
            self.conn = get_connection()
            self.conn.autocommit = True
        return self.conn

    def _init_detector(self, symbol: str) -> MarketAnomalyDetector:
        detector = MarketAnomalyDetector()
        safe_sym = symbol.replace("/", "_").lower()
        model_path = MODELS_DIR / f"anomaly_{safe_sym}.joblib"

        if not detector.load_model(model_path):
            logger.info(f"Training fresh anomaly model for {symbol} on historical candles...")
            try:
                conn = self._get_db()
                query = """
                    SELECT bucket AS time, symbol, open, high, low, close, day_volume
                    FROM one_minute_candle
                    WHERE symbol = %s
                    ORDER BY bucket ASC
                """
                with conn.cursor() as cur:
                    cur.execute(query, (symbol,))
                    rows = cur.fetchall()
                    if rows:
                        cols = [desc[0] for desc in cur.description]
                        df = pd.DataFrame(rows, columns=cols)
                        detector.fit(df, model_path=model_path)
            except Exception as e:
                logger.warning(f"Could not train initial model for {symbol}: {e}")

        self.detectors[symbol] = detector
        return detector

    def fetch_recent_data(self, symbol: str) -> pd.DataFrame:
        """Fetch latest candles for the symbol from one_minute_candle or fallback to crypto_ticks."""
        conn = self._get_db()
        query = """
            SELECT bucket AS time, symbol, open, high, low, close, day_volume
            FROM one_minute_candle
            WHERE symbol = %s
            ORDER BY bucket DESC
            LIMIT %s
        """
        with conn.cursor() as cur:
            cur.execute(query, (symbol, self.lookback_candles))
            rows = cur.fetchall()
            if rows:
                cols = [desc[0] for desc in cur.description]
                df = pd.DataFrame(rows, columns=cols)
                return df.sort_values("time").reset_index(drop=True)

        # Fallback to crypto_ticks if continuous aggregate is not refreshed yet
        tick_query = """
            SELECT time, symbol, price AS close, price AS open, price AS high, price AS low, day_volume
            FROM crypto_ticks
            WHERE symbol = %s
            ORDER BY time DESC
            LIMIT %s
        """
        with conn.cursor() as cur:
            cur.execute(tick_query, (symbol, self.lookback_candles))
            rows = cur.fetchall()
            if rows:
                cols = [desc[0] for desc in cur.description]
                df = pd.DataFrame(rows, columns=cols)
                return df.sort_values("time").reset_index(drop=True)

        return pd.DataFrame()

    def record_anomaly(self, result: dict):
        """Insert scored anomaly record into TimescaleDB market_anomalies hypertable."""
        conn = self._get_db()
        sql = """
            INSERT INTO market_anomalies (
                time, symbol, price, anomaly_score, is_anomaly, anomaly_type,
                z_score, return_pct, volatility, details
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING;
        """
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    result["time"],
                    result["symbol"],
                    result["price"],
                    result["anomaly_score"],
                    result["is_anomaly"],
                    result["anomaly_type"],
                    result["z_score"],
                    result["return_pct"],
                    result["volatility"],
                    json.dumps(result["details"]),
                ),
            )

    def run_cycle(self):
        """Process one scoring cycle across all monitored symbols."""
        for symbol in self.symbols:
            try:
                if symbol not in self.detectors:
                    self._init_detector(symbol)

                detector = self.detectors[symbol]
                df_recent = self.fetch_recent_data(symbol)

                if df_recent.empty or len(df_recent) < 2:
                    continue

                result = detector.score_latest(df_recent)
                self.record_anomaly(result)

                if result["is_anomaly"]:
                    print("\n" + "=" * 65)
                    print(f"🚨 [MARKET ANOMALY ALERT] {result['symbol']}")
                    print(f"   Type:         {result['anomaly_type']}")
                    print(f"   Score:        {result['anomaly_score']:.2f} / 1.00")
                    print(f"   Price:        ${result['price']:,.2f}")
                    print(f"   Return (1m):  {result['return_pct']:+.2f}%")
                    print(f"   Z-Score:      {result['z_score']:+.2f} σ")
                    print(f"   Timestamp:    {result['time']}")
                    print("=" * 65 + "\n")
                else:
                    logger.debug(
                        f"[{symbol}] Normal | Price: {result['price']} | Score: {result['anomaly_score']:.2f}"
                    )
            except Exception as e:
                logger.error(f"Error processing symbol {symbol}: {e}")

    def start(self):
        logger.info(f"Starting ML Anomaly Worker monitoring: {self.symbols}")
        logger.info(f"Poll interval: {self.poll_interval}s | Lookback: {self.lookback_candles} bars")
        try:
            while True:
                self.run_cycle()
                time.sleep(self.poll_interval)
        except KeyboardInterrupt:
            logger.info("Stopping ML Anomaly Worker...")
        finally:
            if self.conn and not self.conn.closed:
                self.conn.close()


if __name__ == "__main__":
    worker = AnomalyWorker()
    worker.start()
