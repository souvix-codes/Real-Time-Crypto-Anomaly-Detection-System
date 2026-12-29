import numpy as np
import pandas as pd


def compute_microstructure_features(df: pd.DataFrame, rolling_window: int = 20) -> pd.DataFrame:
    """Compute financial market microstructure and technical features from candles.
    
    Expects df with columns: ['time' or 'bucket', 'symbol', 'open', 'high', 'low', 'close', 'day_volume'/'volume']
    """
    if df.empty or len(df) < 2:
        return df

    df = df.copy()
    
    # Standardize column names
    if "bucket" in df.columns and "time" not in df.columns:
        df["time"] = df["bucket"]

    # Ensure numeric types
    for col in ["open", "high", "low", "close"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Volume handling (crypto_ticks might have day_volume or volume)
    vol_col = "day_volume" if "day_volume" in df.columns else ("volume" if "volume" in df.columns else None)
    if vol_col and vol_col in df.columns:
        df["volume"] = pd.to_numeric(df[vol_col], errors="coerce").fillna(0.0)
    else:
        df["volume"] = 0.0

    # Sort chronologically
    df = df.sort_values("time").reset_index(drop=True)

    # 1. Price Returns
    df["prev_close"] = df["close"].shift(1)
    df["return_pct"] = (df["close"] - df["prev_close"]) / df["prev_close"].replace(0, np.nan) * 100.0
    df["log_return"] = np.log(df["close"] / df["prev_close"].replace(0, np.nan))
    
    # 2. Intrabar Volatility & Candle Structure
    df["hl_spread_pct"] = ((df["high"] - df["low"]) / df["open"].replace(0, np.nan)) * 100.0
    #body_pct-Strength of the Candle Structure
    df["body_pct"] = (np.abs(df["close"] - df["open"]) / df["open"].replace(0, np.nan)) * 100.0
    
    # 3. Rolling Statistics & Z-Score(Statistical Abnormality Measurement)
    effective_window = min(rolling_window, len(df))
    rolling_mean = df["close"].rolling(window=effective_window, min_periods=2).mean()
    rolling_std = df["close"].rolling(window=effective_window, min_periods=2).std().replace(0, np.nan)
    
    df["z_score"] = (df["close"] - rolling_mean) / rolling_std
    df["rolling_volatility"] = df["log_return"].rolling(window=effective_window, min_periods=2).std()

    # 4. Volume Surges
    rolling_vol_mean = df["volume"].rolling(window=effective_window, min_periods=2).mean()
    df["volume_surge_ratio"] = df["volume"] / (rolling_vol_mean + 1e-5)

    # Fill NaNs
    df["return_pct"] = df["return_pct"].fillna(0.0)
    df["log_return"] = df["log_return"].fillna(0.0)
    df["hl_spread_pct"] = df["hl_spread_pct"].fillna(0.0)
    df["body_pct"] = df["body_pct"].fillna(0.0)
    df["z_score"] = df["z_score"].fillna(0.0)
    df["rolling_volatility"] = df["rolling_volatility"].fillna(0.0)
    df["volume_surge_ratio"] = df["volume_surge_ratio"].fillna(1.0)

    return df


FEATURE_COLUMNS = [
    "return_pct",
    "hl_spread_pct",
    "body_pct",
    "z_score",
    "rolling_volatility",
    "volume_surge_ratio",
]
