"""
Pipeline ETL Medallion (Bronze -> Silver -> Gold) en SQLite.
- Bronze: Ingesta exacta del CSV crudo.
- Silver: Limpieza, estandarización, deduplicación, Z-score y cuarentena trazable.
- Gold: Agregados diarios por estación/turno con PPM, media móvil 3D y reporte automático.
"""

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)
import numpy as np
import pandas as pd

from src.generate_raw_logs import STATIONS

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_CSV = BASE_DIR / "data" / "raw" / "station_logs_raw.csv"
DB_PATH = BASE_DIR / "data" / "process_analytics.db"
REPORT_PATH = BASE_DIR / "reports" / "etl_summary.md"


def run_etl(raw_csv: Path = RAW_CSV, db_path: Path = DB_PATH) -> dict:
    df_raw = pd.read_csv(raw_csv, dtype=str)
    total_raw = len(df_raw)

    # --- BRONZE ---
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        df_raw.to_sql("bronze_logs", conn, if_exists="replace", index=False)

    # --- SILVER (Limpieza & Cuarentena Trazable) ---
    df = df_raw.copy()
    audit_records = []
    quarantine_frames = []

    def quarantine(mask: pd.Series, reason: str) -> None:
        nonlocal df
        if mask.any():
            q = df[mask].copy()
            q["rejection_reason"] = reason
            quarantine_frames.append(q)
            audit_records.append({"rule": reason, "rejected_rows": int(mask.sum())})
            df = df[~mask].copy()

    # 1. Estandarizar texto
    df["station_id"] = df["station_id"].astype(str).str.strip().str.upper()
    df["shift"] = df["shift"].astype(str).str.strip()

    # 2. Deduplicar por batch_id
    quarantine(df.duplicated(subset=["batch_id"], keep="first"), "Duplicate batch_id")

    # 3. Parsear fechas mixtas
    df["timestamp"] = pd.to_datetime(df["timestamp"], format="mixed", dayfirst=True, errors="coerce")
    quarantine(df["timestamp"].isna(), "Invalid timestamp")

    # 4. Convertir numéricos y filtrar nulos
    df["measurement_mm"] = pd.to_numeric(df["measurement_mm"], errors="coerce")
    df["cycle_time_sec"] = pd.to_numeric(df["cycle_time_sec"], errors="coerce")
    quarantine(df["measurement_mm"].isna() | df["cycle_time_sec"].isna(), "Null measurement or cycle_time")

    # 5. Filtrar tiempos de ciclo negativos o cero
    quarantine(df["cycle_time_sec"] <= 0, "Negative/zero cycle_time_sec")

    # 6. Filtrar outliers físicos extremos (>50% desviación del target)
    def is_physical_spike(row) -> bool:
        target = STATIONS.get(row["station_id"], {}).get("target_mm")
        return True if target is None else abs(row["measurement_mm"] - target) > (target * 0.5)

    quarantine(df.apply(is_physical_spike, axis=1), "Extreme sensor spike (>50% dev)")

    # 7. Filtrar outliers estadísticos por estación (|Z-score| > 4.0)
    z_scores = df.groupby("station_id")["measurement_mm"].transform(
        lambda s: (s - s.mean()) / s.std(ddof=1) if s.std(ddof=1) > 0 else 0.0
    )
    quarantine(z_scores.abs() > 4.0, "Statistical outlier (|Z| > 4.0)")

    # Marcar conformidad contra especificaciones (USL / LSL)
    df["usl"] = df["station_id"].map(lambda s: STATIONS[s]["usl"])
    df["lsl"] = df["station_id"].map(lambda s: STATIONS[s]["lsl"])
    df["in_spec"] = ((df["measurement_mm"] >= df["lsl"]) & (df["measurement_mm"] <= df["usl"])).astype(int)
    df["date"] = df["timestamp"].dt.strftime("%Y-%m-%d")

    audit_df = pd.DataFrame(audit_records)
    quarantine_df = pd.concat(quarantine_frames, ignore_index=True) if quarantine_frames else pd.DataFrame()

    # --- GOLD (Agregados Analíticos + PPM + Rolling 3D) ---
    gold_daily = (
        df.groupby(["date", "station_id", "shift"], as_index=False)
        .agg(
            total_parts=("batch_id", "count"),
            in_spec_parts=("in_spec", "sum"),
            mean_mm=("measurement_mm", "mean"),
            std_mm=("measurement_mm", "std"),
            avg_cycle_sec=("cycle_time_sec", "mean"),
        )
        .sort_values(["station_id", "shift", "date"])
    )
    gold_daily["yield_pct"] = (gold_daily["in_spec_parts"] / gold_daily["total_parts"]) * 100
    gold_daily["defect_ppm"] = ((gold_daily["total_parts"] - gold_daily["in_spec_parts"]) / gold_daily["total_parts"]) * 1_000_000
    gold_daily["rolling_3d_yield_pct"] = (
        gold_daily.groupby(["station_id", "shift"])["yield_pct"]
        .transform(lambda s: s.rolling(window=3, min_periods=1).mean())
    )

    with sqlite3.connect(db_path) as conn:
        df.to_sql("silver_logs", conn, if_exists="replace", index=False)
        gold_daily.to_sql("gold_station_daily", conn, if_exists="replace", index=False)
        audit_df.to_sql("dq_audit_log", conn, if_exists="replace", index=False)
        if not quarantine_df.empty:
            quarantine_df["timestamp"] = quarantine_df["timestamp"].astype(str)
            quarantine_df.to_sql("quarantine_logs", conn, if_exists="replace", index=False)

    # Generar reporte Markdown automático
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    md_rows = "\n".join(
        f"| {r['rule']} | {r['rejected_rows']} |" for _, r in audit_df.iterrows()
    )
    report_md = (
        f"# ETL Execution Summary\n\n"
        f"- **Run Timestamp:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"- **Bronze (Raw):** {total_raw:,} rows\n"
        f"- **Silver (Clean):** {len(df):,} rows ({len(df)/total_raw*100:.1f}%)\n"
        f"- **Quarantined:** {total_raw - len(df):,} rows\n\n"
        f"## Data Quality Audit\n\n"
        f"| Rule | Rejected Rows |\n|---|---|\n{md_rows}\n"
    )
    REPORT_PATH.write_text(report_md, encoding="utf-8")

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
