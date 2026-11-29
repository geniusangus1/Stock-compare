import datetime
import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf
from etf_config import ROLLING_WINDOWS

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_full_history(ticker: str) -> pd.Series:
    # 改用明確的 start 日期取代 period="max"，避免 Yahoo API 出現 query exceeds 1000 bytes 錯誤
    end_dt = datetime.date.today() + datetime.timedelta(days=1)
    try:
        t_obj = yf.Ticker(ticker)
        data = t_obj.history(start="2000-01-01", end=end_dt.strftime("%Y-%m-%d"), auto_adjust=True)
    except Exception:
        return pd.Series(dtype=float)

    if data is None or data.empty or "Close" not in data.columns:
        return pd.Series(dtype=float)

    series_close = data["Close"].squeeze().dropna()
    if series_close.empty:
        return pd.Series(dtype=float)

    series_close.index = pd.to_datetime(series_close.index).tz_localize(None)
    return series_close


def calc_rolling_stats(full_series: pd.Series, display_name: str, rolling_curves: dict) -> dict:
    roll_row = {
        "標的": display_name,
        "起始日": full_series.index[0].strftime("%Y-%m-%d"),
    }
    for win_label, cfg in ROLLING_WINDOWS.items():
        days, yrs = cfg["days"], cfg["years"]
        if len(full_series) > days:
            raw_ret = full_series.pct_change(periods=days).dropna()
            r_pct = (((1 + raw_ret) ** (1.0 / yrs) - 1) * 100) if yrs >= 1.0 else (raw_ret * 100)
            roll_row[f"{win_label} 平均"] = f"{float(r_pct.mean()):+.2f}%"
            roll_row[f"{win_label} 勝率"] = f"{float((r_pct > 0).mean() * 100):.1f}%"
            roll_row[f"{win_label} 高/低"] = f"{float(r_pct.max()):+.1f}% / {float(r_pct.min()):+.1f}%"
            rolling_curves[win_label][display_name] = r_pct
        else:
            roll_row[f"{win_label} 平均"] = "資料不足"
            roll_row[f"{win_label} 勝率"] = "-"
            roll_row[f"{win_label} 高/低"] = "-"
    return roll_row

def calc_period_metrics(series_close: pd.Series, display_name: str, rf_rate: float = 0.015):
    start_actual_date = series_close.index[0]
    end_actual_date = series_close.index[-1]
    start_price = float(series_close.iloc[0])
    end_price = float(series_close.iloc[-1])

    roi = (end_price / start_price - 1) * 100
    holding_days = (end_actual_date - start_actual_date).days
    cagr = ((end_price / start_price) ** (365 / holding_days) - 1) * 100 if holding_days > 0 else 0.0

    daily_ret = series_close.pct_change().dropna()
    ann_ret = float(daily_ret.mean()) * 252 if len(daily_ret) > 0 else 0.0
    std_daily = float(daily_ret.std()) if len(daily_ret) > 1 else 0.0
    ann_vol = (std_daily * np.sqrt(252) * 100) if std_daily > 0 else 0.0
    sharpe = ((ann_ret - rf_rate) / (std_daily * np.sqrt(252))) if std_daily > 0 else 0.0

    downside_diff = np.minimum(0.0, daily_ret - (rf_rate / 252))
    downside_std_ann = float(np.sqrt((downside_diff ** 2).mean()) * np.sqrt(252)) if len(daily_ret) > 1 else 0.0
    sortino = ((ann_ret - rf_rate) / downside_std_ann) if downside_std_ann > 0 else 0.0

    rolling_max = series_close.cummax()
    drawdown_pct = ((series_close - rolling_max) / rolling_max) * 100
    max_drawdown = float(drawdown_pct.min())
    calmar = (cagr / abs(max_drawdown)) if max_drawdown < 0 else 0.0

    summary_row = {
        "標的": display_name,
        "起始日": start_actual_date.strftime("%Y-%m-%d"),
        "起始價": round(start_price, 2),
        "結束價": round(end_price, 2),
        "總報酬 (%)": round(roi, 2),
        "年化 CAGR (%)": round(cagr, 2),
        "最大回撤 (%)": round(max_drawdown, 2),
        "波動度 (%)": round(ann_vol, 2),
        "夏普 Sharpe": round(sharpe, 2),
        "索提諾 Sortino": round(sortino, 2),
        "卡瑪 Calmar": round(calmar, 2)
    }
    roi_series = (series_close / start_price - 1) * 100
    return summary_row, roi_series, drawdown_pct

def calc_yearly_returns(full_series: pd.Series, display_name: str) -> pd.Series:
    # 依日曆年度分組，計算每年首個交易日至最後交易日的含息報酬率 (%)
    yearly_groups = full_series.groupby(full_series.index.year)
    yr_ret = {}
    for year, group in yearly_groups:
        if len(group) >= 2:
            ret = (float(group.iloc[-1]) / float(group.iloc) - 1) * 100
            yr_ret[str(year)] = round(ret, 2)
    return pd.Series(yr_ret, name=display_name)
