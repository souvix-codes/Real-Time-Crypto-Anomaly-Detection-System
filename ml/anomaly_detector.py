import os
from pathlib import Path
from typing import Dict, Any, Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
import joblib

if __package__:
    from .features import compute_microstructure_features, FEATURE_COLUMNS
else:
    from features import compute_microstructure_features, FEATURE_COLUMNS

MODELS_DIR = Path(__file__).resolve().parent / "saved_models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)


class MarketAnomalyDetector:
    def __init__(self, contamination: float = 0.03, score_threshold: float = 0.65):
        self.contamination = contamination
        self.score_threshold = score_threshold
        self.model: Optional[IsolationForest] = None
        self.is_fitted = False

    def fit(self, df_history: pd.DataFrame, model_path: Optional[Path] = None):
        """Train the Isolation Forest on clean historical candle/tick data."""
        df_feat = compute_microstructure_features(df_history)
        X = df_feat[FEATURE_COLUMNS].replace([np.inf, -np.inf], np.nan).fillna(0.0).values

        if len(X) < 10000:
            return False

        self.model = IsolationForest(
            n_estimators=100,
            contamination=self.contamination,
            random_state=42,
            n_jobs=-1
        )
        self.model.fit(X)
        self.is_fitted = True

        if model_path:
            joblib.dump(self.model, model_path)
            print(f"[ML] Model successfully saved to {model_path}")

        return True

    def load_model(self, model_path: Path) -> bool:
        """Load pre-trained model from disk."""
        if model_path.exists():
            self.model = joblib.load(model_path)
            self.is_fitted = True
            print(f"[ML] Model loaded from {model_path}")
            return True
        return False

    def score_latest(self, df_recent: pd.DataFrame) -> Dict[str, Any]:
        """Compute real-time anomaly metrics for the most recent observation in df_recent."""
        if df_recent.empty:
            raise ValueError("Recent data DataFrame is empty.")

        df_feat = compute_microstructure_features(df_recent)
        latest_row = df_feat.iloc[-1]

        price = float(latest_row["close"])
        return_pct = float(latest_row["return_pct"])
        z_score = float(latest_row["z_score"])
        volatility = float(latest_row["rolling_volatility"])
        hl_spread = float(latest_row["hl_spread_pct"])
        vol_surge = float(latest_row["volume_surge_ratio"])

        # 1. Isolation Forest Scoring
        if_score = 0.0
        if self.is_fitted and self.model is not None:
            X_latest = latest_row[FEATURE_COLUMNS].replace([np.inf, -np.inf], np.nan).fillna(0.0).values.reshape(1, -1)
            # decision_function gives negative for outliers, positive for inliers
            raw_score = self.model.decision_function(X_latest)[0]
            # Map raw score (~ -0.3 to +0.2) to [0.0, 1.0] where 1.0 is maximum anomaly
            # Sigmoid / MinMax approximation
            if_score = float(1.0 / (1.0 + np.exp(raw_score * 8.0)))
        else:
            # Fallback if model not yet fitted: calculate anomaly score based on Z-score & Volatility
            z_factor = min(abs(z_score) / 4.0, 1.0)
            ret_factor = min(abs(return_pct) / 3.0, 1.0)
            if_score = float(0.6 * z_factor + 0.4 * ret_factor)

        # 2. Market Classification Rules (Extreme Value Theory)
        anomaly_type = "NORMAL"
        rule_triggered = False

        if return_pct <= -1.5 or z_score <= -2.5:
            anomaly_type = "FLASH_CRASH"
            rule_triggered = True
        elif return_pct >= 1.5 or z_score >= 2.5:
            anomaly_type = "PUMP_SPIKE"
            rule_triggered = True
        elif hl_spread >= 2.0:
            anomaly_type = "VOLATILITY_BURST"
            rule_triggered = True
        elif vol_surge >= 4.0 and abs(return_pct) > 0.5:
            anomaly_type = "VOLUME_SHOCK"
            rule_triggered = True
        elif if_score >= self.score_threshold:
            anomaly_type = "MULTIVARIATE_OUTLIER"
            rule_triggered = True

        # Combine score: ensure that if a severe rule fires, the anomaly score reflects it
        if rule_triggered:
            final_score = max(if_score, 0.70 + min(abs(z_score) * 0.08, 0.28))
        else:
            final_score = min(if_score, 0.64)  # keep below threshold if normal

        final_score = round(float(np.clip(final_score, 0.0, 1.0)), 4)
        is_anomaly = bool(final_score >= self.score_threshold or rule_triggered)

        return {
            "time": latest_row["time"],
            "symbol": latest_row["symbol"],
            "price": price,
            "anomaly_score": final_score,
            "is_anomaly": is_anomaly,
            "anomaly_type": anomaly_type,
            "z_score": round(z_score, 3),
            "return_pct": round(return_pct, 4),
            "volatility": round(volatility, 6),
            "details": {
                "hl_spread_pct": round(hl_spread, 3),
                "volume_surge_ratio": round(vol_surge, 2),
                "rule_triggered": rule_triggered,
                "if_raw_score": round(if_score, 4),
            },
        }


if __name__ == "__main__":
    print("Starting Market Anomaly Detector...")

    detector = MarketAnomalyDetector()

    print("Detector created.")
    print(f"Contamination: {detector.contamination}")
    print(f"Score threshold: {detector.score_threshold}")

    print("ML engine is ready.")