"""Root Orchestrator for Real-Time Finance Ingestion and ML Anomaly Detection.

Runs the live market data stream (Twelve Data) and the real-time ML Anomaly Detection
worker concurrently.
"""

import argparse
import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from ml.worker import AnomalyWorker
from ingestion.tests.main import main as run_ingestion


def start_ml_worker():
    print("[INIT] Starting ML Anomaly Detection Worker...")
    worker = AnomalyWorker(poll_interval_seconds=5)
    worker.start()


def main():
    parser = argparse.ArgumentParser(description="Real-Time Finance Ingestion & ML Platform")
    parser.add_argument(
        "--mode",
        choices=["all", "ingest", "ml"],
        default="all",
        help="Run mode: 'all' (ingestion + ML), 'ingest' (only WebSocket), 'ml' (only ML detector)",
    )
    args = parser.parse_args()

    if args.mode == "ml":
        start_ml_worker()
    elif args.mode == "ingest":
        print("[INIT] Starting WebSocket ingestion only...")
        run_ingestion()
    else:
        print("[INIT] Starting End-to-End Platform (Ingestion + Real-Time ML)...")
        # Run ML worker in background thread
        ml_thread = threading.Thread(target=start_ml_worker, daemon=True, name="ML-Worker-Thread")
        ml_thread.start()

        # Run ingestion in main thread
        try:
            run_ingestion()
        except KeyboardInterrupt:
            print("\nShutting down platform...")


if __name__ == "__main__":
    main()
