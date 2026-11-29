"""
Generador de logs crudos de proceso industrial (Raw / Bronze Layer).
Introduce intencionalmente problemas reales de calidad de datos:
- Formatos de fecha inconsistentes
- Valores nulos en mediciones críticas
- Filas duplicadas
- Outliers físicos (picos de sensor o tiempos negativos)
- Espacios y mayúsculas inconsistentes en nombres de estación/turno
"""

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

RANDOM_SEED = 108

STATIONS = {
    "ST-01_TORQUE": {"target_mm": 50.00, "usl": 50.50, "lsl": 49.50, "sigma": 0.12},
    "ST-02_PRESS": {"target_mm": 120.00, "usl": 120.80, "lsl": 119.20, "sigma": 0.22},
    "ST-03_LASER": {"target_mm": 10.00, "usl": 10.15, "lsl": 9.85, "sigma": 0.045},
}

SHIFTS = ["Turno_1", "Turno_2", "Turno_3"]


def generate_raw_logs(n_records: int = 3000, output_path: Path | None = None) -> Path:
    random.seed(RANDOM_SEED)

    if output_path is None:
        output_path = Path(__file__).resolve().parent.parent / "data" / "raw" / "station_logs_raw.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    base_date = datetime(2026, 10, 1, 6, 0, 0)
    rows = []

    for i in range(n_records):
        ts = base_date + timedelta(minutes=i * 12)
        station = random.choice(list(STATIONS.keys()))
        cfg = STATIONS[station]
        shift = random.choice(SHIFTS)

        # Turno 3 tiene ligera deriva de proceso para que el análisis estadístico la detecte
        drift = cfg["sigma"] * 0.65 if shift == "Turno_3" else 0.0
        measurement = random.gauss(cfg["target_mm"] + drift, cfg["sigma"])
        cycle_time_sec = random.gauss(14.5, 1.2)

        # Inyectar suciedad realista (~8% de los registros)
        ts_str = ts.strftime("%Y-%m-%d %H:%M:%S")
        station_str = station
        meas_str = f"{measurement:.4f}"
        cycle_str = f"{cycle_time_sec:.2f}"

        roll = random.random()
        if roll < 0.02:
            ts_str = ts.strftime("%d/%m/%Y %H:%M")  # Formato de fecha mixto
        elif roll < 0.04:
            meas_str = ""  # Valor nulo
        elif roll < 0.055:
            cycle_str = f"{-abs(cycle_time_sec):.2f}"  # Tiempo negativo imposible
        elif roll < 0.07:
            meas_str = f"{cfg['target_mm'] * 3.5:.4f}"  # Outlier extremo de sensor
        elif roll < 0.085:
            station_str = f"  {station.lower()} "  # Espacios y minúsculas

        row = {
            "batch_id": f"B-{10000 + i}",
            "timestamp": ts_str,
            "station_id": station_str,
            "shift": shift,
            "measurement_mm": meas_str,
            "cycle_time_sec": cycle_str,
            "operator_id": f"OP-{random.randint(101, 118)}",
        }
        rows.append(row)

        # Inyectar duplicados (~1.5%)
        if random.random() < 0.015:
            rows.append(row.copy())

    with open(output_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    return output_path


if __name__ == "__main__":
    out = generate_raw_logs(n_records=3000)
    print(f"Logs crudos generados en: {out}")
