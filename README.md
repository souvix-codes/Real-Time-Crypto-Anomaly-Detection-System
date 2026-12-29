<h1 align="center">Real-Time Crypto Anomaly Detection System</h1>

<p align="center">
  <strong>Live market data streaming, TimescaleDB OHLCV aggregation, real-time Isolation Forest anomaly detection, and Grafana visualization.</strong>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="TimescaleDB" src="https://img.shields.io/badge/TimescaleDB-Tiger%20Cloud-FDB515?logo=timescale&logoColor=black">
  <img alt="scikit-learn" src="https://img.shields.io/badge/scikit--learn-Isolation%20Forest-F7931E?logo=scikitlearn&logoColor=white">
  <img alt="Grafana" src="https://img.shields.io/badge/Grafana-Dashboard-F46800?logo=grafana&logoColor=white">
  <img alt="Twelve Data" src="https://img.shields.io/badge/Data-Twelve%20Data%20WebSocket-0B5FFF">
</p>

<p align="center">
  <a href="#overview">Overview</a> •
  <a href="#how-it-works">How It Works</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#anomaly-detection-logic">Anomaly Detection</a> •
  <a href="#getting-started">Getting Started</a> •
  <a href="#grafana-dashboard-sql">Grafana SQL</a> •
  <a href="#known-limitations--planned-improvements">Roadmap</a>
</p>

---

## Overview

This project streams live crypto and equity price ticks from the [Twelve Data WebSocket API](https://twelvedata.com/), validates incoming events, stores them in a [TimescaleDB](https://www.tigerdata.com/) hypertable on Tiger Cloud, builds OHLCV candles via continuous aggregates, and runs a real-time **Isolation Forest + rule-based anomaly detector** every 5 seconds. Results are written back to TimescaleDB so [Grafana](https://grafana.com/) can plot live candlesticks, anomaly scores, and alert annotations.

### Key Highlights

- **4 live symbols configured:** `BTC/USD`, `ETH/USD`, `MSFT`, `AAPL`
- **Event validation before storage:** Filters out non-price events and ticks missing `symbol` or `price`
- **Batched writer option:** Separate WebSocket pipeline (`ingestion/websocket_server/websocket_test.py`) supports flushing every **100 rows or 2 seconds**
- **TimescaleDB continuous aggregates:** Pre-computes **1-minute** and **1-day** OHLCV candles (with a daily refresh policy on `one_day_candle`)
- **Hybrid anomaly engine:** Per-symbol **Isolation Forest** models (`100` trees, `contamination=0.03`, `max_samples=256`, `6` rolling features) paired with clear threshold rules
- **Pre-trained model artifacts included:** Saved `.joblib` models for `BTC/USD` and `AAPL` in `ml/saved_models/`
- **3 CLI run modes:** Run ingestion and ML together (`all`), ingestion only (`ingest`), or anomaly detection only (`ml`)
- **Built-in shock simulator:** Inject synthetic crashes, pumps, or volatility spikes to test alerting end to end

---

## How It Works

When you run `python main.py`, the project starts two components side by side: the **WebSocket ingestion client** on the main thread and the **ML anomaly worker** on a background thread. Data flows through the system in 7 steps:

1. **Stream live market prices** — The ingestion script (`ingestion/tests/main.py`) connects to the Twelve Data WebSocket API and subscribes to `BTC/USD`, `ETH/USD`, `MSFT`, and `AAPL`. *(A separate batched writer in `ingestion/websocket_server/websocket_test.py` can also buffer ticks and flush every `100` rows or `2` seconds.)*
2. **Validate and normalize each tick** — Before touching the database, the handler keeps only `price` events that include both a `symbol` and a non-null `price`, converts the Unix timestamp to UTC, and casts `price` to a float. Non-price and incomplete messages are skipped.
3. **Store raw ticks in TimescaleDB** — Valid ticks are inserted into the `crypto_ticks` hypertable on Tiger Cloud (`database/connection.py`), which partitions records by time so recent queries stay fast as data grows.
4. **Roll ticks into OHLCV candles** — TimescaleDB continuous aggregates convert raw ticks into pre-computed `one_minute_candle` (`database/continuous_aggregate.sql`) and `one_day_candle` (`database/one_day_aggregate.sql`) views containing open, high, low, close, and volume. *(Note: the scheduled refresh policy in `database/refresh_policy.sql` currently refreshes `one_day_candle` daily.)*
5. **Compute rolling market features** — Every **5 seconds**, `ml/worker.py` fetches the latest **60** 1-minute candles per symbol (falling back to raw `crypto_ticks` if candles are unavailable). `ml/features.py` turns that window into **6** features over a **20-bar** rolling window: return %, high–low spread %, candle body %, price Z-score, rolling volatility, and volume surge ratio.
6. **Score and classify anomalies** — `ml/anomaly_detector.py` passes the latest feature row into the symbol's saved `IsolationForest` model (`BTC/USD` or `AAPL`) and maps its output to a `0.0–1.0` risk score. Fixed threshold rules run alongside the model to label clear moves as `FLASH_CRASH`, `PUMP_SPIKE`, `VOLATILITY_BURST`, `VOLUME_SHOCK`, or `MULTIVARIATE_OUTLIER` (if a symbol has no saved model yet, it falls back to a Z-score and return-based score).
7. **Store alerts and visualize in Grafana** — Every scored point is written to the `market_anomalies` hypertable (`database/anomaly_schema.sql`). Flagged events are logged to the terminal immediately, and Grafana polls TimescaleDB every **5 seconds** to plot candlesticks, risk scores, alert logs, and anomaly markers.

### Project Demo & Screenshot

<p align="center">
  <img src="docs/grafana-dashboard-cropped.png" alt="Cropped Grafana BTC/USD OHLCV candlestick chart with 5s auto-refresh" width="900">
</p>

- **What the screenshot shows:** A live Grafana candlestick chart (`OHLCV-Oneday`) reading TimescaleDB candles for `BTC/USD` from `2026-09-30 23:01` to `2026-10-01 00:58` with **5-second auto-refresh** enabled. Each 5-minute candle summarizes open, high, low, and close prices between roughly **\$83,450** and **\$83,850** (green when close ≥ open, red when close < open). *(Note: anomaly annotation markers are configured via SQL in the [Grafana Dashboard SQL](#grafana-dashboard-sql) section and are not shown in this capture.)*
- **Quick demo run:**
  1. Start ingestion and ML scoring together in terminal 1:
     ```bash
     python main.py
     ```
  2. In terminal 2, inject a synthetic shock (`crash`, `pump`, or `volatility`) to test the pipeline without waiting for a real market move:
     ```bash
     python -m ml.simulator --symbol BTC/USD --type crash --steps 12
     ```
  3. Watch terminal 1 print the alert (type, score, price, 1m return, and Z-score) as `ml/worker.py` flags the shock and writes it to `market_anomalies`.

---

## Architecture

```mermaid
flowchart LR
    A["Twelve Data<br/>WebSocket API"] -->|"live price ticks"| B["Ingestion Layer<br/>(validate events)"]
    B -->|"INSERT"| C[("crypto_ticks<br/>hypertable")]
    C --> D["Continuous Aggregates<br/>(1m & 1d OHLCV)"]
    D -->|"lookback: 60 bars"| E["ML Worker<br/>(5s poll interval)"]
    E -->|"Isolation Forest<br/>+ threshold rules"| F[("market_anomalies<br/>hypertable")]
    D -->|"SQL"| G["Grafana Dashboard<br/>(5s auto-refresh)"]
    F -->|"scores & annotations"| G
```

| Layer | Files | Responsibility |
|---|---|---|
| **Orchestration** | `main.py` | Starts ingestion and the background ML worker thread (`--mode all \| ingest \| ml`) |
| **Ingestion** | `ingestion/tests/main.py`, `ingestion/websocket_server/websocket_test.py` | Connects to Twelve Data WebSocket, validates price ticks, writes single rows or batched inserts (`100` rows / `2s`) |
| **Storage** | `database/*.sql`, `database/connection.py`, `database/init_db.py` | Manages Tiger Cloud connection, hypertables, continuous aggregates, and refresh policy |
| **ML Engine** | `ml/features.py`, `ml/anomaly_detector.py`, `ml/worker.py`, `ml/backfill.py` | Engineers 6 rolling features, runs Isolation Forest scoring + classification rules every `5s`, backfills historical candles |
| **Testing / Demo** | `ml/simulator.py` | Injects synthetic `crash`, `pump`, or `volatility` ticks into `crypto_ticks` |
| **Visualization** | Grafana + SQL queries in `database/querys.sql` | Displays candlesticks, anomaly risk scores, alert logs, and chart annotations |

---

## Anomaly Detection Logic

The ML engine (`ml/anomaly_detector.py`) combines an unsupervised **Isolation Forest** with transparent rule-based thresholds so every alert has both a continuous risk score (`0.0` to `1.0`) and a human-readable label.

### Engineered Features (`ml/features.py`, 20-bar rolling window)

| Feature | Description |
|---|---|
| `return_pct` | Percentage close-to-close return |
| `hl_spread_pct` | Intrabar high–low range as a % of open price |
| `body_pct` | Absolute candle body (`\|close - open\|`) as a % of open price |
| `z_score` | Close price distance from rolling mean in standard deviations |
| `rolling_volatility` | Rolling standard deviation of log returns |
| `volume_surge_ratio` | Current volume divided by rolling average volume |

### Classification Rules

| Alert Type | Trigger Condition |
|---|---|
| `FLASH_CRASH` | `return_pct <= -1.5%` or `z_score <= -2.5` |
| `PUMP_SPIKE` | `return_pct >= +1.5%` or `z_score >= +2.5` |
| `VOLATILITY_BURST` | `hl_spread_pct >= 2.0%` |
| `VOLUME_SHOCK` | `volume_surge_ratio >= 4.0` and `\|return_pct\| > 0.5%` |
| `MULTIVARIATE_OUTLIER` | Isolation Forest mapped score `>= 0.65` |

### Saved Models (`ml/saved_models/`)

| Model File | Algorithm | Trees | Contamination | Features | Max Samples |
|---|---|---|---|---|---|
| `anomaly_btc_usd.joblib` | `IsolationForest` | `100` | `0.03` | `6` | `256` |
| `anomaly_aapl.joblib` | `IsolationForest` | `100` | `0.03` | `6` | `256` |

*(Training in `MarketAnomalyDetector.fit()` is configured to require at least `10,000` observations.)*

---

## Project Structure

```text
Real-Time-Crypto-Anomaly-Detection-System/
├── database/
│   ├── anomaly_schema.sql         # market_anomalies hypertable & symbol/time index
│   ├── connection.py              # Tiger Cloud psycopg connection helper
│   ├── continuous_aggregate.sql   # one_minute_candle continuous aggregate
│   ├── init_db.py                 # Runs SQL setup scripts in order
│   ├── one_day_aggregate.sql      # one_day_candle continuous aggregate
│   ├── one_minute_aggregate.sql   # Sample query for 1-minute candles
│   ├── query_test.sql             # Sample anomaly inspection query
│   ├── querys.sql                 # Inspection & Grafana dashboard SQL
│   ├── refresh_policy.sql         # Daily refresh policy for one_day_candle
│   └── schema.sql                 # crypto_assets table & schema check queries
├── docs/
│   ├── grafana-dashboard-cropped.png
│   ├── OHLCV Oneday-1790816352287.png
│   └── OHLCV Oneday-1790816472946.png
├── ingestion/
│   ├── tests/
│   │   ├── config.py              # Environment config & batch settings
│   │   ├── main.py                # Single-row WebSocket ingestion script
│   │   └── test_tiger_connection.py
│   └── websocket_server/
│       └── websocket_test.py      # Batched WebSocket ingestion (100 rows / 2s)
├── ml/
│   ├── saved_models/
│   │   ├── anomaly_aapl.joblib
│   │   └── anomaly_btc_usd.joblib
│   ├── anomaly_detector.py        # Isolation Forest + rule-based classifier
│   ├── backfill.py                # Batch-scores historical 1-minute candles
│   ├── features.py                # Rolling microstructure feature engineering
│   ├── simulator.py               # Synthetic flash crash / pump / volatility injector
│   └── worker.py                  # Real-time 5s polling & scoring worker
├── .env.example
├── .gitignore
├── main.py                        # Unified CLI entry point
├── requirements.txt
└── README.md
```

---

## Getting Started

### Prerequisites

- Python 3.10+
- A [Tiger Cloud (TimescaleDB)](https://www.tigerdata.com/) PostgreSQL service
- A [Twelve Data](https://twelvedata.com/) API key with WebSocket access
- [Grafana](https://grafana.com/) connected to Tiger Cloud via the PostgreSQL data source (optional, for dashboards)

### 1. Clone & Install

```bash
git clone https://github.com/souvix-codes/Real-Time-Crypto-Anomaly-Detection-System.git
cd Real-Time-Crypto-Anomaly-Detection-System

python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your credentials (`.env` is gitignored):

```env
TIMESCALE_SERVICE_URL=postgres://username:password@host:port/tsdb?sslmode=require
TWELVE_DATA_API_KEY=your_api_key_here
TIGERDB_HOST=your_host
TIGERDB_PORT=31241
TIGERDB_NAME=tsdb
TIGERDB_USER=tsdbadmin
TIGERDB_PASSWORD=your_password
```

### 3. Initialize the Database

```bash
python database/init_db.py
```

### 4. Run the Pipeline

```bash
# Run both WebSocket ingestion and the ML anomaly worker
python main.py

# Or run components separately
python main.py --mode ingest
python main.py --mode ml

# Backfill historical candles for BTC/USD and AAPL
python -m ml.backfill
```

### 5. Test Live Anomaly Detection with the Simulator

In a second terminal while `python main.py` is running:

```bash
# Options: --type crash | pump | volatility, --symbol BTC/USD | ETH/USD | AAPL | MSFT
python -m ml.simulator --symbol BTC/USD --type crash --steps 12
```

---

## Grafana Dashboard SQL

Connect Grafana to your Tiger Cloud database using the PostgreSQL data source and set auto-refresh to **5s**.

**1. Candlestick Panel**
```sql
SELECT
  bucket AS "time",
  open, high, low, close, day_volume
FROM one_minute_candle
WHERE symbol = 'BTC/USD'
  AND $__timeFilter(bucket)
ORDER BY bucket;
```

**2. Anomaly Annotations Overlay**
```sql
SELECT
  time,
  anomaly_type AS title,
  CONCAT(anomaly_type, ' | Score: ', ROUND(anomaly_score::numeric, 2), ' | Price: $', ROUND(price::numeric, 2)) AS text,
  'anomaly' AS tags
FROM market_anomalies
WHERE symbol = 'BTC/USD'
  AND is_anomaly = true
  AND $__timeFilter(time)
ORDER BY time;
```

**3. Anomaly Score Time Series (`0.0` to `1.0`)**
```sql
SELECT
  time,
  anomaly_score,
  z_score
FROM market_anomalies
WHERE symbol = 'BTC/USD'
  AND $__timeFilter(time)
ORDER BY time;
```

**4. Live Alerts Table**
```sql
SELECT
  time AS "Time",
  symbol AS "Symbol",
  anomaly_type AS "Alert Type",
  ROUND(anomaly_score::numeric, 2) AS "Score",
  CONCAT('$', ROUND(price::numeric, 2)) AS "Price",
  CONCAT(ROUND(return_pct::numeric, 2), '%') AS "1m Return",
  ROUND(z_score::numeric, 2) AS "Z-Score"
FROM market_anomalies
WHERE is_anomaly = true
  AND symbol = 'BTC/USD'
  AND $__timeFilter(time)
ORDER BY time DESC
LIMIT 20;
```

---

## Known Limitations & Planned Improvements

- **Continuous aggregate policy:** `database/refresh_policy.sql` currently configures a daily refresh policy for `one_day_candle`; adding an automated 1-minute refresh policy for `one_minute_candle` is recommended for live dashboards.
- **Ingestion resilience:** Adding WebSocket auto-reconnect with exponential backoff, retry buffering for failed DB batches, and event acceptance/rejection counters would improve reliability and observability.
- **Evaluation & benchmarking:** Adding an offline evaluation script (measuring precision/recall on labeled or simulated shocks) and `EXPLAIN ANALYZE` query benchmarks would provide repeatable quantitative metrics.
- **Schema DDL:** Include the original `CREATE TABLE crypto_ticks` + `create_hypertable('crypto_ticks', 'time')` statement in `database/schema.sql` for one-command fresh setup.

---

## Acknowledgements

- Built on top of the [Tiger Data real-time financial data ingestion tutorial](https://www.tigerdata.com/docs/learn/tutorials/ingest-real-time-financial-data)
- Market data provided by [Twelve Data](https://twelvedata.com/)
- Visualization powered by [Grafana](https://grafana.com/)

## License

MIT License
