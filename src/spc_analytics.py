"""
Motor de Control Estadístico de Procesos (SPC) y Pruebas de Hipótesis.
Calcula límites de control (UCL/LCL 3-sigma), índices de capacidad (Cp, Cpk)
y pruebas t de Welch entre turnos para detectar deriva significativa.
"""

import numpy as np
import pandas as pd
from scipy import stats

from src.generate_raw_logs import STATIONS


def compute_spc_stats(df_station: pd.DataFrame, station_id: str) -> dict:
    """Calcula Cp, Cpk, UCL, LCL y marca puntos fuera de control."""
    cfg = STATIONS[station_id]
    usl, lsl = cfg["usl"], cfg["lsl"]

    vals = df_station["measurement_mm"].dropna()
    mean = float(vals.mean())
    std = float(vals.std(ddof=1))

    ucl = mean + 3.0 * std
    lcl = mean - 3.0 * std

    cp = (usl - lsl) / (6.0 * std) if std > 0 else 0.0
    cpk = min((usl - mean) / (3.0 * std), (mean - lsl) / (3.0 * std)) if std > 0 else 0.0

    df_out = df_station.copy()
    df_out["out_of_control"] = (df_out["measurement_mm"] > ucl) | (df_out["measurement_mm"] < lcl)

    # Western Electric Rule 2: 7+ puntos consecutivos del mismo lado de la media
    above = (df_out["measurement_mm"] > mean).astype(int)
    below = (df_out["measurement_mm"] < mean).astype(int)
    run_above = above.groupby((above != above.shift()).cumsum()).cumsum() >= 7
    run_below = below.groupby((below != below.shift()).cumsum()).cumsum() >= 7
    df_out["run_rule_violation"] = run_above | run_below

    return {
        "mean": mean,
        "std": std,
        "ucl": ucl,
        "lcl": lcl,
        "usl": usl,
        "lsl": lsl,
        "cp": cp,
        "cpk": cpk,
        "ooc_count": int(df_out["out_of_control"].sum()),
        "data": df_out,
    }


def compare_shifts_hypothesis(df_station: pd.DataFrame, shift_a: str = "Turno_1", shift_b: str = "Turno_3") -> dict:
    """Prueba t de Welch para validar si existe deriva estadística entre dos turnos."""
    a = df_station[df_station["shift"] == shift_a]["measurement_mm"].dropna()
    b = df_station[df_station["shift"] == shift_b]["measurement_mm"].dropna()

    if len(a) < 5 or len(b) < 5:
        return {"t_stat": 0.0, "p_value": 1.0, "significant": False, "diff_mean": 0.0}

    t_stat, p_val = stats.ttest_ind(a, b, equal_var=False)
    return {
        "t_stat": float(t_stat),
        "p_value": float(p_val),
        "significant": bool(p_val < 0.05),
        "diff_mean": float(b.mean() - a.mean()),
    }
