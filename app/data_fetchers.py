"""Fallback market indicators from Yahoo Finance.

EIA remains the primary energy-price source. This module is called only when
the EIA request fails; values are daily closes, not real-time quotes.
"""
from datetime import datetime, timezone


def fetch_energy_indicators():
    """Fetch daily closes for energy commodities and related ETFs."""
    import yfinance as yf

    energy_tickers = {
        "نفط برنت (Brent)": "BZ=F",
        "خام غرب تكساس (WTI)": "CL=F",
        "الغاز الطبيعي (Natural Gas)": "NG=F",
        "زيت التدفئة (Heating Oil)": "HO=F",
        "اليورانيوم (URA ETF)": "URA",
        "قطاع الطاقة (XLE ETF)": "XLE",
    }

    results = []
    for name, symbol in energy_tickers.items():
        try:
            history = yf.Ticker(symbol).history(period="5d", interval="1d", auto_adjust=False)
            if history is None or history.empty or "Close" not in history:
                continue
            closes = history["Close"].dropna()
            if len(closes) < 2:
                continue
            previous_close = float(closes.iloc[-2])
            current_close = float(closes.iloc[-1])
            if previous_close <= 0 or current_close <= 0:
                continue
            change_pct = ((current_close - previous_close) / previous_close) * 100
            observed = history.loc[closes.index[-1]].name
            if hasattr(observed, "to_pydatetime"):
                observed = observed.to_pydatetime()
            observed_at = observed.date().isoformat() + "T00:00:00+00:00"
            results.append({
                "name": name,
                "symbol": symbol,
                "price": round(current_close, 4),
                "change_pct": round(change_pct, 2),
                "trend": "up" if change_pct >= 0 else "down",
                "observed_at": observed_at,
            })
        except Exception:
            # One unavailable symbol must not prevent the other indicators.
            continue

    if not results:
        raise RuntimeError("Yahoo Finance لم يُرجع أي إغلاق يومي صالح")

    return {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "indicators": results,
    }
