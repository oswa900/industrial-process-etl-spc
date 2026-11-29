# ETL Execution Summary

- **Run Timestamp:** 2026-11-29 14:06:26
- **Bronze (Raw):** 3,051 rows
- **Silver (Clean):** 2,844 rows (93.2%)
- **Quarantined:** 207 rows

## Data Quality Audit

| Rule | Rejected Rows |
|---|---|
| Duplicate batch_id | 51 |
| Null measurement or cycle_time | 71 |
| Negative/zero cycle_time_sec | 34 |
| Extreme sensor spike (>50% dev) | 51 |
