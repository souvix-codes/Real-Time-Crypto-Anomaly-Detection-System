import argparse
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from database.connection import get_connection

DEFAULT_PRICES = {
    "BTC/USD": 83500.0,
    "ETH/USD": 3200.0,
    "AAPL": 225.0,
    "MSFT": 420.0,
}


def get_latest_price(conn, symbol: str) -> float:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT price FROM crypto_ticks WHERE symbol = %s ORDER BY time DESC LIMIT 1;",
            (symbol,),
        )
        row = cur.fetchone()
        if row and row[0]:
            return float(row[0])
    return DEFAULT_PRICES.get(symbol, 100.0)


def inject_shock(symbol: str, shock_type: str, steps: int = 15, delay: float = 0.4):
    conn = get_connection()
    conn.autocommit = True

    try:
        base_price = get_latest_price(conn, symbol)
        current_price = base_price
        print("\n" + "=" * 60)
        print(f"⚡ INJECTING SIMULATED MARKET SHOCK: {shock_type.upper()}")
        print(f"   Target:      {symbol}")
        print(f"   Base Price:  ${base_price:,.2f}")
        print(f"   Events:      {steps} ticks (every {delay}s)")
        print("=" * 60)

        for i in range(1, steps + 1):
            now = datetime.now(timezone.utc)

            if shock_type == "crash":
                # Rapid 4-7% drop
                drop_factor = random.uniform(0.003, 0.007)
                current_price *= 1.0 - drop_factor
                vol = random.uniform(50.0, 150.0)  # volume surge
            elif shock_type == "pump":
                # Rapid 4-7% pump
                pump_factor = random.uniform(0.003, 0.007)
                current_price *= 1.0 + pump_factor
                vol = random.uniform(50.0, 150.0)
            elif shock_type == "volatility":
                # Wild chop oscillations
                oscillation = random.choice([-1, 1]) * random.uniform(0.015, 0.03)
                current_price = base_price * (1.0 + oscillation)
                vol = random.uniform(30.0, 90.0)
            else:
                # Normal drift
                current_price += random.uniform(-0.001, 0.001) * current_price
                vol = random.uniform(1.0, 5.0)

            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO crypto_ticks (time, symbol, price, day_volume)
                    VALUES (%s, %s, %s, %s);
                    """,
                    (now, symbol, round(current_price, 2), round(vol, 2)),
                )

            change_pct = ((current_price - base_price) / base_price) * 100.0
            print(
                f"[{i:02d}/{steps}] {symbol} @ ${current_price:,.2f} ({change_pct:+.2f}%) | Vol: {vol:.1f}"
            )
            time.sleep(delay)

        print("\n Market shock injection complete. Check ML Worker & Grafana!")

    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Inject market anomalies to test ML pipeline live.")
    parser.add_argument(
        "--symbol",
        default="BTC/USD",
        choices=["BTC/USD", "ETH/USD", "AAPL", "MSFT"],
        help="Target financial asset symbol",
    )
    parser.add_argument(
        "--type",
        default="crash",
        choices=["crash", "pump", "volatility"],
        help="Type of market anomaly to simulate",
    )
    parser.add_argument(
        "--steps",
        type=int,
        default=12,
        help="Number of shock ticks to emit",
    )
    args = parser.parse_args()

    inject_shock(symbol=args.symbol, shock_type=args.type, steps=args.steps)


if __name__ == "__main__":
    main()
