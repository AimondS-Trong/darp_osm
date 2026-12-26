from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from config import LOAD_PROFILES, NEW_RESULTS_DIR, ORIG_DAILY_CSV

SCENARIO_ORDER = ["S0", "S1", "S2"]
SCENARIO_LABELS = {
    "S0": "S0 – AS-IS (18 xe)",
    "S1": "S1 – DARP chi phí (18 xe)",
    "S2": "S2 – DARP cân bằng (18 xe)",
}
SCENARIO_COLORS = {
    "S0": "#8C8C8C",
    "S1": "#2E75B6",
    "S2": "#1E8449",
}
LOAD_LABELS = {
    "LOW": "Thấp (LOW ×2.5)",
    "MEDIUM": "Trung bình (MED ×2.5)",
    "HIGH": "Cao (HIGH ×2.5)",
}


def _configure_plot_style() -> None:
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Times New Roman"]
    plt.rcParams["axes.edgecolor"] = "#CCCCCC"
    plt.rcParams["axes.linewidth"] = 0.8


def _plot_grouped_panel(
    ax: plt.Axes,
    df: pd.DataFrame,
    metric_col: str,
    title: str,
    ylabel: str,
    fmt: str = "{:.1f}",
) -> None:
    profiles = [p for p in LOAD_PROFILES.keys() if p in df["load_profile"].unique()]
    x = np.arange(len(profiles))
    width = 0.26

    max_top = 0.0
    series_data = []
    for idx, scen in enumerate(SCENARIO_ORDER):
        means, stds = [], []
        for prof in profiles:
            sub = df.loc[(df["load_profile"] == prof) & (df["scenario"] == scen), metric_col]
            m = float(sub.mean()) if len(sub) else 0.0
            s = float(sub.std(ddof=1)) if len(sub) > 1 else 0.0
            means.append(m)
            stds.append(s)
            max_top = max(max_top, m + s)
        series_data.append((idx, scen, means, stds))

    y_pad = max(1e-6, max_top * 0.018)
    for idx, scen, means, stds in series_data:
        offset = (idx - 1) * width
        bars = ax.bar(
            x + offset,
            means,
            width=width * 0.90,
            yerr=stds,
            capsize=3,
            color=SCENARIO_COLORS[scen],
            label=SCENARIO_LABELS[scen],
            alpha=0.92,
            error_kw={"elinewidth": 1.0, "ecolor": "#333333"},
        )
        for bar, val, err in zip(bars, means, stds):
            label_str = f"{val / 1000.0:.1f}k" if metric_col == "cost_per_pax_vnd" else fmt.format(val)
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                val + err + y_pad,
                label_str,
                ha="center",
                va="bottom",
                fontsize=7.8,
                fontweight="bold",
                color="#222222",
            )

    ax.set_ylim(0, max_top * 1.15 if max_top > 0 else 1.0)
    ax.set_title(title, fontsize=11, fontweight="bold", pad=10)
    ax.set_ylabel(ylabel, fontsize=10)
    ax.set_xticks(x)
    ax.set_xticklabels([LOAD_LABELS.get(p, p) for p in profiles], fontsize=9)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def _save_two_panel_chart(
    df: pd.DataFrame,
    left_spec: tuple[str, str, str, str],
    right_spec: tuple[str, str, str, str],
    suptitle: str,
    out_path: Path,
) -> Path:
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.6), dpi=200)
    _plot_grouped_panel(axes[0], df, *left_spec)
    _plot_grouped_panel(axes[1], df, *right_spec)

    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.93),
        ncol=3,
        frameon=False,
        fontsize=9.5,
    )
    fig.suptitle(suptitle, fontsize=13, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.87])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    return out_path


def save_baseline_vs_scale_chart(
    scale_df: pd.DataFrame,
    orig_daily_csv: Path = ORIG_DAILY_CSV,
    out_path: Path | None = None,
) -> Path:
    """Plot 4-panel direct comparison: Original 6-car S2 (1x) vs New 18-car S2 (3 zones, x2.5)."""
    orig_df = pd.read_csv(orig_daily_csv)
    orig_s2 = orig_df[orig_df["scenario"] == "S2"]
    scale_s2 = scale_df[scale_df["scenario"] == "S2"]

    profiles = ["LOW", "MEDIUM", "HIGH"]
    x = np.arange(len(profiles))
    width = 0.34

    panels = [
        ("cost_per_pax_vnd", "Chi phí bình quân / hành khách", "đồng/khách", "{:.1f}k"),
        ("p95_excess_ride_min", "Thời gian đi vòng P95", "phút", "{:.1f}"),
        ("on_time_3h_pct", "Tỷ lệ hoàn thành đúng chu kỳ 3h", "%", "{:.1f}"),
        ("demand_fulfillment_pct", "Tỷ lệ đáp ứng nhu cầu", "%", "{:.1f}"),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.2), dpi=200)
    axes_flat = axes.flatten()

    for ax, (col, title, ylabel, fmt) in zip(axes_flat, panels):
        m_orig = [float(orig_s2.loc[orig_s2["load_profile"] == p, col].mean()) for p in profiles]
        s_orig = [float(orig_s2.loc[orig_s2["load_profile"] == p, col].std(ddof=1)) for p in profiles]
        m_new = [float(scale_s2.loc[scale_s2["load_profile"] == p, col].mean()) for p in profiles]
        s_new = [float(scale_s2.loc[scale_s2["load_profile"] == p, col].std(ddof=1)) for p in profiles]

        b1 = ax.bar(x - width / 2, m_orig, width=width * 0.92, yerr=s_orig, capsize=3,
                    color="#64748B", label="Gốc S2 (6 xe · 1× khách)", alpha=0.92)
        b2 = ax.bar(x + width / 2, m_new, width=width * 0.92, yerr=s_new, capsize=3,
                    color="#0284C7", label="Mới S2 (18 xe · 3 vùng HN · ×2.5 khách)", alpha=0.92)

        max_top = max([v + e for v, e in zip(m_orig, s_orig)] + [v + e for v, e in zip(m_new, s_new)])
        y_pad = max(1e-6, max_top * 0.02)
        for bars, means, stds in ((b1, m_orig, s_orig), (b2, m_new, s_new)):
            for bar, val, err in zip(bars, means, stds):
                txt = f"{val / 1000.0:.1f}k" if col == "cost_per_pax_vnd" else fmt.format(val)
                ax.text(bar.get_x() + bar.get_width() / 2.0, val + err + y_pad, txt,
                        ha="center", va="bottom", fontsize=8.2, fontweight="bold", color="#1E293B")

        ax.set_ylim(0, max_top * 1.16 if max_top > 0 else 1.0)
        ax.set_title(title, fontsize=11, fontweight="bold", pad=9)
        ax.set_ylabel(ylabel, fontsize=9.5)
        ax.set_xticks(x)
        ax.set_xticklabels(profiles, fontsize=9.5)
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    handles, labels = axes_flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.955), ncol=2, frameon=False, fontsize=10)
    fig.suptitle("So sánh mô hình Gốc (6 xe · 1×) vs Mô hình Mở rộng (18 xe · 3 vùng · ×2.5) — 60 ngày OSRM",
                 fontsize=13, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.92])
    target = out_path or (NEW_RESULTS_DIR / "chart_5_so_sanh_6xe_vs_18xe.png")
    target.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(target, bbox_inches="tight")
    plt.close(fig)
    return target


def generate_all_charts(
    daily_df: pd.DataFrame | None = None,
    output_dir: Path | str | None = None,
) -> list[Path]:
    _configure_plot_style()
    out_dir = Path(output_dir) if output_dir else NEW_RESULTS_DIR
    if daily_df is None:
        daily_df = pd.read_csv(out_dir / "ket_qua_chi_tiet_60_ngay_18xe.csv")

    charts = [
        _save_two_panel_chart(
            daily_df,
            ("total_km_day", "Tổng quãng đường ngày (18 xe)", "km/ngày", "{:.0f}"),
            ("cost_per_pax_vnd", "Chi phí bình quân/hành khách", "đồng/khách", "{:,.0f}"),
            "Biểu đồ 1: Tổng quãng đường và chi phí bình quân — 18 xe / 3 vùng / ×2.5 khách",
            out_dir / "chart_1_km_va_chi_phi.png",
        ),
        _save_two_panel_chart(
            daily_df,
            ("avg_excess_ride_min", "Thời gian đi vòng trung bình", "phút", "{:.2f}"),
            ("p95_excess_ride_min", "Thời gian đi vòng P95", "phút", "{:.2f}"),
            "Biểu đồ 2: Chất lượng hành khách (đi vòng TB & P95) — 18 xe / 3 vùng / ×2.5 khách",
            out_dir / "chart_2_di_vong_hanh_khach.png",
        ),
        _save_two_panel_chart(
            daily_df,
            ("on_time_3h_pct", "Tỷ lệ đúng chu kỳ 3 giờ", "%", "{:.1f}"),
            ("avg_cascade_delay_min", "Độ trễ dây chuyền trung bình", "phút/lượt", "{:.2f}"),
            "Biểu đồ 3: Độ tin cậy chu kỳ 3 giờ & lan truyền trễ — 18 xe / ×2.5 khách",
            out_dir / "chart_3_dung_gio_va_tre.png",
        ),
        _save_two_panel_chart(
            daily_df,
            ("deadhead_ratio_pct", "Tỷ lệ chạy rỗng (Deadhead)", "%", "{:.2f}"),
            ("seat_km_load_factor_pct", "Hệ số lấp đầy ghế-km", "%", "{:.1f}"),
            "Biểu đồ 4: Hiệu suất khai thác 18 xe (chạy rỗng & lấp đầy ghế-km)",
            out_dir / "chart_4_hieu_suat_doi_xe.png",
        ),
        save_baseline_vs_scale_chart(
            daily_df,
            out_path=out_dir / "chart_5_so_sanh_6xe_vs_18xe.png",
        ),
    ]
    return charts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate charts for scaled 18-car experiment.")
    parser.add_argument("--input-csv", type=Path, default=NEW_RESULTS_DIR / "ket_qua_chi_tiet_60_ngay_18xe.csv")
    parser.add_argument("--out-dir", type=Path, default=NEW_RESULTS_DIR)
    args = parser.parse_args()
    for p in generate_all_charts(pd.read_csv(args.input_csv), args.out_dir):
        print("Saved:", p)
