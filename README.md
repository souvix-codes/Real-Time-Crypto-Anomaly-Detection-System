<h1 align="center">Real-Time Crypto Anomaly Detection System</h1>

<p align="center">
  Live market data streaming, TimescaleDB OHLCV candles, real-time Isolation Forest anomaly detection, and Grafana visualization.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="TimescaleDB" src="https://img.shields.io/badge/TimescaleDB-Tiger%20Cloud-FDB515?logo=timescale&logoColor=black">
  <img alt="scikit-learn" src="https://img.shields.io/badge/scikit--learn-Isolation%20Forest-F7931E?logo=scikitlearn&logoColor=white">
  <img alt="Grafana" src="https://img.shields.io/badge/Grafana-Dashboard-F46800?logo=grafana&logoColor=white">
</p>

<p align="center">
  <a href="#overview">Overview</a> ·
  <a href="#how-it-works">How It Works</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#anomaly-detection">Anomaly Detection</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#project-structure">Structure</a>
</p>

---

## Overview

An end-to-end Python and SQL pipeline that streams live prices from the **Twelve Data WebSocket API**, validates and stores ticks in **TimescaleDB (Tiger Cloud)**, aggregates them into **OHLCV candles**, and scores them every **5 seconds** using **Isolation Forest** plus threshold rules to catch sudden crashes, pumps, and volatility spikes in **Grafana**.

**Highlights**
- **4 symbols configured:** `BTC/USD`, `ETH/USD`, `MSFT`, `AAPL` (trained models saved for `BTC/USD` and `AAPL`)
- **Pre-storage validation:** Filters out non-price and incomplete ticks; optional batched writer (`100` rows or `2s`)
- **Time-series storage:** TimescaleDB hypertables (`crypto_ticks`, `market_anomalies`) and 1-minute / 1-day OHLCV continuous aggregates
- **Hybrid ML scoring:** `IsolationForest` (`100` trees, `6` rolling features, `0.03` contamination) combined with clear alert rules
- **Flexible run options:** Run data ingestion and anomaly detection together, or run either one on its own, plus a shock simulator for testing

---

## How It Works

Running `python main.py` launches the **WebSocket ingestion client** and the **ML anomaly worker** concurrently:

1. **Stream:** Subscribes to live prices from Twelve Data (`BTC/USD`, `ETH/USD`, `MSFT`, `AAPL`).
2. **Validate:** Keeps only `price` events with a valid `symbol` and `price`, and converts timestamps to UTC.
3. **Store:** Inserts valid ticks into the `crypto_ticks` TimescaleDB hypertable (batched option flushes every `100` rows or `2s`).
4. **Aggregate:** Continuous aggregates roll ticks into `one_minute_candle` and `one_day_candle` OHLCV views (daily refresh policy on `one_day_candle`).
5. **Score (every 5s):** `ml/worker.py` pulls the last **60** candles per symbol, computes **6** rolling features (`20`-bar window), and runs `IsolationForest` + rule checks to assign a `0.0–1.0` risk score and alert label.
6. **Alert & Visualize:** Saves results to `market_anomalies`, prints flagged alerts to the terminal, and serves live data to Grafana (**5s auto-refresh**).

### Demo & Screenshot

<p align="center">
  <img src="docs/grafana-dashboard-cropped.png" alt="Grafana BTC/USD OHLCV candlestick chart" width="900">
</p>

The chart above shows live `BTC/USD` 5-minute OHLCV candles from TimescaleDB (**5s auto-refresh**, roughly **\$83,450–\$83,850** across a ~2-hour window). Green candles indicate price closed at or above open; red indicates lower. Sample candle and anomaly queries for Grafana are in [`database/querys.sql`](database/querys.sql).

**Try the live demo:**
```bash
# Terminal 1 — start ingestion and ML scoring
python main.py

# Terminal 2 — inject a synthetic flash crash (or pump / volatility)
python -m ml.simulator --symbol BTC/USD --type crash --steps 12
```

---

## Architecture

```mermaid
flowchart LR
    A["Twelve Data<br/>WebSocket"] --> B["Validator"]
    B --> C[("crypto_ticks<br/>hypertable")]
    C --> D["OHLCV Continuous<br/>Aggregates (1m / 1d)"]
    D -->|"last 60 bars"| E["ML Worker<br/>(every 5s)"]
    E --> F[("market_anomalies<br/>hypertable")]
    D --> G["Grafana Dashboard<br/>(5s refresh)"]
    F --> G
```

---

## Anomaly Detection

The detector (`ml/anomaly_detector.py`) pairs an unsupervised **Isolation Forest** (`n_estimators=100`, `contamination=0.03`, `max_samples=256`, `6` features) with interpretable rules. If a symbol does not yet have a saved `.joblib` model, it falls back to a Z-score and return heuristic.

**Features (20-bar rolling window — `ml/features.py`):**
`return_pct` · `hl_spread_pct` · `body_pct` · `z_score` · `rolling_volatility` · `volume_surge_ratio`

| Alert Type | Trigger Rule |
|---|---|
| `FLASH_CRASH` | `return_pct <= -1.5%` or `z_score <= -2.5` |
| `PUMP_SPIKE` | `return_pct >= +1.5%` or `z_score >= +2.5` |
| `VOLATILITY_BURST` | `hl_spread_pct >= 2.0%` |
| `VOLUME_SHOCK` | `volume_surge_ratio >= 4.0` and `\|return_pct\| > 0.5%` |
| `MULTIVARIATE_OUTLIER` | Isolation Forest score `>= 0.65` |

Pre-trained models included in `ml/saved_models/`: `anomaly_btc_usd.joblib` and `anomaly_aapl.joblib`.

---

## Quick Start

**Requirements:** Python 3.10+, a [Tiger Cloud (TimescaleDB)](https://www.tigerdata.com/) database, and a [Twelve Data](https://twelvedata.com/) API key.

```bash
# 1. Clone and install
git clone https://github.com/souvix-codes/Real-Time-Crypto-Anomaly-Detection-System.git
cd Real-Time-Crypto-Anomaly-Detection-System
python -m venv .venv
.venv\Scripts\Activate.ps1   # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure credentials (.env is gitignored)
cp .env.example .env         # add TIMESCALE_SERVICE_URL & TWELVE_DATA_API_KEY

# 3. Initialize database and start pipeline
python database/init_db.py
python main.py               # runs both ingestion and anomaly detection
# python main.py --mode ingest   (data ingestion only)
# python main.py --mode ml       (anomaly detection only)
```

To score historical 1-minute candles (`BTC/USD`, `AAPL`): `python -m ml.backfill`

For Grafana panels, connect Grafana to Tiger Cloud via PostgreSQL and adapt the candle and anomaly queries in [`database/querys.sql`](database/querys.sql).

---

## Project Structure

```text
├── main.py                        # Entry point (runs both, or ingestion/ML alone)
├── database/                      # Connection helper, SQL schemas, aggregates, Grafana queries
├── ingestion/
│   ├── tests/main.py              # Live WebSocket ingestion & validation
│   └── websocket_server/          # Batched writer (100 rows / 2s flush)
├── ml/
│   ├── features.py                # 6 rolling market features
│   ├── anomaly_detector.py        # Isolation Forest + rule classifier
│   ├── worker.py                  # 5s real-time scoring loop
│   ├── backfill.py                # Historical candle scoring
│   ├── simulator.py               # Synthetic crash / pump / volatility injector
│   └── saved_models/              # Saved BTC/USD and AAPL Isolation Forest models
├── docs/                          # Cropped Grafana dashboard screenshot
├── .env.example
└── requirements.txt
```

---

## Next Steps

- Add a `1-minute` refresh policy for `one_minute_candle` in `database/refresh_policy.sql` (currently configured for `one_day_candle` only).
- Add WebSocket auto-reconnect, retry buffering for failed DB batches, and rejected-event counters.
- Add an offline evaluation script (precision/recall on simulated shocks) and `EXPLAIN ANALYZE` query benchmarks.

---

<p align="center">
  <sub>Based on the <a href="https://www.tigerdata.com/docs/learn/tutorials/ingest-real-time-financial-data">Tiger Data real-time ingestion tutorial</a> · Data via <a href="https://twelvedata.com/">Twelve Data</a> · MIT License</sub>
</p>
