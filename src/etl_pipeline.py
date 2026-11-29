"""
Pipeline ETL Medallion (Bronze -> Silver -> Gold) en SQLite.
- Bronze: Ingesta exacta del CSV crudo.
- Silver: Limpieza, estandarización, deduplicación y cuarentena de anomalías físicas.
- Gold: Agregados diarios por estación y turno + Auditoría de Calidad de Datos (DQ).
"""

import sqlite3
from pathlib import Path
import pandas as pd

from src.generate_raw_logs import STATIONS

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_CSV = BASE_DIR / "data" / "raw" / "station_logs_raw.csv"
DB_PATH = BASE_DIR / "data" / "process_analytics.db"


def run_etl(raw_csv: Path = RAW_CSV, db_path: Path = DB_PATH) -> dict:
    df_raw = pd.read_csv(raw_csv, dtype=str)
    total_raw = len(df_raw)

    # --- BRONZE ---
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        df_raw.to_sql("bronze_logs", conn, if_exists="replace", index=False)

    # --- SILVER (Limpieza & Cuarentena) ---
    df = df_raw.copy()
    audit_records = []

    # 1. Estandarizar texto
    df["station_id"] = df["station_id"].astype(str).str.strip().str.upper()
    df["shift"] = df["shift"].astype(str).str.strip()

    # 2. Deduplicar por batch_id
    dup_mask = df.duplicated(subset=["batch_id"], keep="first")
    if dup_mask.any():
        audit_records.append({"rule": "Duplicate batch_id", "rejected_rows": int(dup_mask.sum())})
        df = df[~dup_mask].copy()

    # 3. Parsear fechas mixtas
    df["timestamp"] = pd.to_datetime(df["timestamp"], format="mixed", dayfirst=True, errors="coerce")
    bad_ts = df["timestamp"].isna()
    if bad_ts.any():
        audit_records.append({"rule": "Invalid timestamp", "rejected_rows": int(bad_ts.sum())})
        df = df[~bad_ts].copy()

    # 4. Convertir numéricos y filtrar nulos
    df["measurement_mm"] = pd.to_numeric(df["measurement_mm"], errors="coerce")
    df["cycle_time_sec"] = pd.to_numeric(df["cycle_time_sec"], errors="coerce")
    null_mask = df["measurement_mm"].isna() | df["cycle_time_sec"].isna()
    if null_mask.any():
        audit_records.append({"rule": "Null measurement or cycle_time", "rejected_rows": int(null_mask.sum())})
        df = df[~null_mask].copy()

    # 5. Filtrar tiempos de ciclo negativos
    neg_cycle = df["cycle_time_sec"] <= 0
    if neg_cycle.any():
        audit_records.append({"rule": "Negative/zero cycle_time_sec", "rejected_rows": int(neg_cycle.sum())})
        df = df[~neg_cycle].copy()

    # 6. Filtrar outliers extremos de sensor (>50% desviación del target)
    def is_physical_spike(row) -> bool:
        target = STATIONS.get(row["station_id"], {}).get("target_mm")
        if target is None:
            return True
        return abs(row["measurement_mm"] - target) > (target * 0.5)

    spike_mask = df.apply(is_physical_spike, axis=1)
    if spike_mask.any():
        audit_records.append({"rule": "Extreme sensor spike (>50% dev)", "rejected_rows": int(spike_mask.sum())})
        df = df[~spike_mask].copy()

    # Marcar conformidad contra especificaciones (USL / LSL)
    df["usl"] = df["station_id"].map(lambda s: STATIONS[s]["usl"])
    df["lsl"] = df["station_id"].map(lambda s: STATIONS[s]["lsl"])
    df["in_spec"] = ((df["measurement_mm"] >= df["lsl"]) & (df["measurement_mm"] <= df["usl"])).astype(int)
    df["date"] = df["timestamp"].dt.strftime("%Y-%m-%d")

    audit_df = pd.DataFrame(audit_records)

    # --- GOLD (Agregados Analíticos) ---
    gold_daily = (
        df.groupby(["date", "station_id", "shift"], as_index=False)
        .agg(
            total_parts=("batch_id", "count"),
            in_spec_parts=("in_spec", "sum"),
            mean_mm=("measurement_mm", "mean"),
            std_mm=("measurement_mm", "std"),
            avg_cycle_sec=("cycle_time_sec", "mean"),
        )
    )
    gold_daily["yield_pct"] = (gold_daily["in_spec_parts"] / gold_daily["total_parts"]) * 100

    with sqlite3.connect(db_path) as conn:
        df.to_sql("silver_logs", conn, if_exists="replace", index=False)
        gold_daily.to_sql("gold_station_daily", conn, if_exists="replace", index=False)
        audit_df.to_sql("dq_audit_log", conn, if_exists="replace", index=False)

    return {
        "total_raw": total_raw,
        "total_silver": len(df),
        "rejected": total_raw - len(df),
        "audit": audit_df,
    }


if __name__ == "__main__":
    summary = run_etl()
    print(f"Bronze: {summary['total_raw']} | Silver: {summary['total_silver']} | Cuarentena: {summary['rejected']}")
    print(summary["audit"].to_string(index=False))
