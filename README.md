# Industrial Process Digitalization & SPC Analytics

[![CI](https://github.com/oswa900/industrial-process-etl-spc/actions/workflows/ci.yml/badge.svg)](https://github.com/oswa900/industrial-process-etl-spc/actions/workflows/ci.yml)

End-to-end **Medallion ETL pipeline (Bronze → Silver → Gold)** and **Statistical Process Control (SPC)** platform built to transform noisy shop-floor logs into actionable quality and process engineering insights.

## Architecture

1. **Bronze Layer (`src/generate_raw_logs.py`):** Simulates raw station logs with real-world data quality issues (mixed date formats, duplicate batch IDs, null measurements, negative cycle times, and extreme sensor spikes).
2. **Silver & Gold Layers (`src/etl_pipeline.py`):**
   - Standardizes text, parses mixed timestamps, deduplicates records, and quarantines physical anomalies into a **Data Quality Audit Log (`dq_audit_log`)** in SQLite.
   - Aggregates daily station yield and cycle-time KPIs into `gold_station_daily`.
3. **Statistical Engine (`src/spc_analytics.py`):**
   - Computes **3-sigma Control Limits (UCL/LCL)** and flags out-of-control points.
   - Calculates **Process Capability ($C_p$, $C_{pk}$)** against engineering specification limits (USL/LSL).
   - Runs **Welch's t-test** (`scipy.stats`) to detect statistically significant process drift across shifts.
4. **Interactive Monitor (`app.py`):** Industrial-grade Streamlit + Plotly dashboard with Dark/Light mode.

## How to Run

```bash
python -m pip install -r requirements.txt
python -m src.generate_raw_logs
python -m src.etl_pipeline
python -m streamlit run app.py
```

## Testing

```bash
python -m unittest discover -s tests -v
```
