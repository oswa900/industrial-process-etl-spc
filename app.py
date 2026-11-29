"""
Plataforma de Digitalización de Procesos y Control Estadístico (SPC).
Ejecutar con: python -m streamlit run app.py
"""

import sqlite3
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.etl_pipeline import DB_PATH, RAW_CSV, run_etl
from src.generate_raw_logs import generate_raw_logs
from src.spc_analytics import compare_shifts_hypothesis, compute_spc_stats

st.set_page_config(
    page_title="Process ETL & SPC Monitor",
    layout="wide",
    initial_sidebar_state="expanded",
)


def apply_theme(dark_mode: bool) -> dict:
    if dark_mode:
        bg, surface, border, text, muted, template = (
            "#0B0F14", "#121820", "#1F2937", "#E5E7EB", "#9CA3AF", "plotly_dark"
        )
    else:
        bg, surface, border, text, muted, template = (
            "#F4F6F8", "#FFFFFF", "#E5E7EB", "#111827", "#6B7280", "plotly_white"
        )

    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500;700&display=swap');
        #MainMenu, footer {{visibility: hidden;}}
        header {{background: transparent !important;}}
        .stApp {{
            background-color: {bg};
            color: {text};
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        }}
        .kpi-card {{
            background-color: {surface};
            border: 1px solid {border};
            border-top: 3px solid #007BC0;
            border-radius: 8px;
            padding: 16px 18px;
        }}
        .kpi-card.alert {{ border-top-color: #E20015; }}
        .kpi-label {{
            color: {muted};
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            margin-bottom: 6px;
        }}
        .kpi-value {{
            color: {text};
            font-family: 'JetBrains Mono', monospace;
            font-size: 1.85rem;
            font-weight: 700;
            line-height: 1.1;
        }}
        .kpi-sub {{
            color: {muted};
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.78rem;
            margin-top: 6px;
        }}
        .status-bar {{
            background-color: {surface};
            border: 1px solid {border};
            border-left: 4px solid #007BC0;
            border-radius: 6px;
            padding: 12px 16px;
            font-size: 0.9rem;
            margin: 12px 0 18px 0;
        }}
        .status-bar.crit {{ border-left-color: #E20015; }}
        </style>
        """,
        unsafe_allow_html=True,
    )
    return {"template": template, "surface": surface, "muted": muted}


def render_kpi(label: str, value: str, sub: str = "", alert: bool = False) -> None:
    cls = "kpi-card alert" if alert else "kpi-card"
    st.markdown(
        f"""
        <div class="{cls}">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            <div class="kpi-sub">{sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data
def load_warehouse():
    if not RAW_CSV.exists():
        generate_raw_logs(n_records=3000, output_path=RAW_CSV)
    if not DB_PATH.exists():
        run_etl(RAW_CSV, DB_PATH)

    with sqlite3.connect(DB_PATH) as conn:
        bronze_cnt = pd.read_sql_query("SELECT COUNT(*) AS c FROM bronze_logs", conn)["c"].iloc[0]
        silver_df = pd.read_sql_query("SELECT * FROM silver_logs", conn)
        gold_df = pd.read_sql_query("SELECT * FROM gold_station_daily", conn)
        audit_df = pd.read_sql_query("SELECT * FROM dq_audit_log", conn)

    silver_df["timestamp"] = pd.to_datetime(silver_df["timestamp"])
    return int(bronze_cnt), silver_df, gold_df, audit_df


bronze_cnt, silver_df, gold_df, audit_df = load_warehouse()

# --- Sidebar ---
st.sidebar.markdown("**APARIENCIA**")
dark_mode = st.sidebar.toggle("Modo Oscuro", value=True)
theme = apply_theme(dark_mode)

st.sidebar.divider()
st.sidebar.markdown("**ESTACIÓN DE PROCESO**")
stations = sorted(silver_df["station_id"].unique())
selected_station = st.sidebar.selectbox("Seleccionar Estación", stations)

st.sidebar.divider()
st.sidebar.markdown("**COMPARATIVA DE TURNOS**")
shift_a = st.sidebar.selectbox("Turno Base", ["Turno_1", "Turno_2", "Turno_3"], index=0)
shift_b = st.sidebar.selectbox("Turno a Comparar", ["Turno_1", "Turno_2", "Turno_3"], index=2)

# --- Header ---
st.markdown("## PROCESS DIGITALIZATION & SPC ANALYTICS")
st.caption("Pipeline Medallion (Bronze → Silver → Gold) · Control Estadístico de Procesos · Pruebas de Hipótesis")

station_df = silver_df[silver_df["station_id"] == selected_station].sort_values("timestamp")
spc = compute_spc_stats(station_df, selected_station)
hyp = compare_shifts_hypothesis(station_df, shift_a, shift_b)

tab1, tab2, tab3 = st.tabs(["SPC & Capability (Cpk)", "Hypothesis Testing (Shift Drift)", "ETL & Data Quality Audit"])

# === TAB 1: SPC & Cpk ===
with tab1:
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi("Cpk (Capacidad Real)", f"{spc['cpk']:.2f}", "Target >= 1.33", alert=(spc["cpk"] < 1.33))
    with c2:
        render_kpi("Cp (Capacidad Potencial)", f"{spc['cp']:.2f}", f"σ = {spc['std']:.4f} mm")
    with c3:
        render_kpi("Media del Proceso", f"{spc['mean']:.3f} mm", f"Spec: [{spc['lsl']}, {spc['usl']}]")
    with c4:
        render_kpi("Puntos Fuera de Control", f"{spc['ooc_count']}", "Regla 3-Sigma (UCL/LCL)", alert=(spc["ooc_count"] > 0))

    st.markdown("<br>", unsafe_allow_html=True)

    df_plot = spc["data"].tail(250)
    fig_spc = go.Figure()
    fig_spc.add_trace(go.Scatter(
        x=df_plot["timestamp"], y=df_plot["measurement_mm"],
        mode="lines+markers", name="Medición (mm)",
        line=dict(color="#007BC0", width=1.5), marker=dict(size=4)
    ))
    ooc = df_plot[df_plot["out_of_control"]]
    if not ooc.empty:
        fig_spc.add_trace(go.Scatter(
            x=ooc["timestamp"], y=ooc["measurement_mm"],
            mode="markers", name="Fuera de Control (3σ)",
            marker=dict(color="#E20015", size=8, symbol="x")
        ))
    fig_spc.add_hline(y=spc["ucl"], line_dash="dash", line_color="#E20015", annotation_text="UCL (+3σ)")
    fig_spc.add_hline(y=spc["lcl"], line_dash="dash", line_color="#E20015", annotation_text="LCL (-3σ)")
    fig_spc.add_hline(y=spc["mean"], line_dash="dot", line_color=theme["muted"], annotation_text="Media")
    fig_spc.update_layout(
        template=theme["template"],
        title=f"Gráfica de Control Individual — {selected_station} (Últimas 250 muestras)",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=10, t=45, b=10),
    )
    st.plotly_chart(fig_spc, use_container_width=True)

# === TAB 2: Hypothesis Testing ===
with tab2:
    h1, h2, h3 = st.columns(3)
    with h1:
        render_kpi("Diferencia de Medias", f"{hyp['diff_mean']:+.4f} mm", f"{shift_b} vs {shift_a}")
    with h2:
        render_kpi("Estadístico t (Welch)", f"{hyp['t_stat']:.3f}", "Prueba bilateral")
    with h3:
        render_kpi("p-value", f"{hyp['p_value']:.2e}", "α = 0.05", alert=hyp["significant"])

    if hyp["significant"]:
        st.markdown(
            f'<div class="status-bar crit"><strong>DERIVA ESTADÍSTICA DETECTADA (p = {hyp["p_value"]:.2e} &lt; 0.05)</strong> — Existe diferencia significativa entre {shift_a} y {shift_b} en {selected_station}.</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div class="status-bar"><strong>SIN DERIVA SIGNIFICATIVA (p = {hyp["p_value"]:.4f} ≥ 0.05)</strong> — El proceso es estadísticamente consistente entre {shift_a} y {shift_b}.</div>',
            unsafe_allow_html=True,
        )

    fig_box = px.box(
        station_df, x="shift", y="measurement_mm", color="shift",
        template=theme["template"],
        title=f"Distribución por Turno — {selected_station}",
        color_discrete_sequence=["#64748B", "#0EA5E9", "#007BC0"],
    )
    fig_box.add_hline(y=spc["usl"], line_dash="dot", line_color="#E20015", annotation_text="USL")
    fig_box.add_hline(y=spc["lsl"], line_dash="dot", line_color="#E20015", annotation_text="LSL")
    fig_box.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False, margin=dict(l=10, r=10, t=45, b=10),
    )
    st.plotly_chart(fig_box, use_container_width=True)

# === TAB 3: ETL & Data Quality Audit ===
with tab3:
    e1, e2, e3 = st.columns(3)
    rejected = bronze_cnt - len(silver_df)
    pct_clean = (len(silver_df) / bronze_cnt) * 100
    with e1:
        render_kpi("Bronze (Raw)", f"{bronze_cnt:,}", "Registros ingresados")
    with e2:
        render_kpi("Silver (Clean)", f"{len(silver_df):,}", f"{pct_clean:.1f}% tasa de calidad")
    with e3:
        render_kpi("Cuarentena", f"{rejected:,}", "Anomalías aisladas", alert=(rejected > 0))

    st.markdown("<br>", unsafe_allow_html=True)
    col_a1, col_a2 = st.columns((3, 2))
    with col_a1:
        fig_dq = px.bar(
            audit_df.sort_values("rejected_rows", ascending=True),
            x="rejected_rows", y="rule", orientation="h",
            template=theme["template"],
            title="Registros Rechazados por Regla de Calidad",
            color_discrete_sequence=["#E20015"],
        )
        fig_dq.update_layout(
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            margin=dict(l=10, r=10, t=45, b=10),
        )
        st.plotly_chart(fig_dq, use_container_width=True)
    with col_a2:
        st.markdown("**Resumen Gold Layer (Últimos días)**")
        st.dataframe(gold_df.sort_values("date", ascending=False).head(15), use_container_width=True)
        st.download_button(
            "Exportar Gold Layer (CSV)",
            data=gold_df.to_csv(index=False).encode("utf-8"),
            file_name="gold_station_daily.csv",
            mime="text/csv",
        )
