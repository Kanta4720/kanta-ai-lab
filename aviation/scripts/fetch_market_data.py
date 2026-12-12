#!/usr/bin/env python3
# coding: utf-8
"""
航空業界関連マーケットデータを収集し market_data.json に書き出す
- リース会社株・主要航空株・製造会社株: yfinance
- SOFR: NY Fed 公開 API
- EURIBOR 3M: ECB 公開 API
- 米国債利回り: yfinance (^TNX, ^IRX)
- 為替 (EUR/USD, USD/JPY, USD/HKD): yfinance
- Brent / WTI 原油先物: yfinance
- ジェット燃料（米国ガルフコースト現物）: EIA / FRED
"""

import json
import math
import os
import csv
import requests
import yfinance as yf
from datetime import datetime, timezone, timedelta

JST = timezone(timedelta(hours=9))

LESSOR_STOCKS = [
    {"symbol": "AER",     "name": "AerCap",      "currency": "USD"},
    {"symbol": "AL",      "name": "Air Lease",   "currency": "USD"},
    {"symbol": "2588.HK", "name": "BOC Aviation","currency": "HKD"},
]

AIRLINE_STOCKS = [
    {"symbol": "UAL",    "name": "United",   "currency": "USD"},
    {"symbol": "DAL",    "name": "Delta",    "currency": "USD"},
    {"symbol": "AAL",    "name": "American", "currency": "USD"},
    {"symbol": "RYAAY",  "name": "Ryanair",  "currency": "USD"},
    {"symbol": "9202.T", "name": "ANA",      "currency": "JPY"},
    {"symbol": "9201.T", "name": "JAL",      "currency": "JPY"},
]

MFR_STOCKS = [
    {"symbol": "BA",     "name": "Boeing",  "currency": "USD"},
    {"symbol": "AIR.PA", "name": "Airbus",  "currency": "EUR"},
]

COMMODITY_TICKERS = [
    {"symbol": "BZ=F", "name": "Brent原油", "unit": "USD/bbl"},
    {"symbol": "CL=F", "name": "WTI原油",   "unit": "USD/bbl"},
]


JET_FUEL = {
    "name": "ジェット燃料",
    "symbol": "DJFUELUSGULF",
    "unit": "USD/gal",
    "source": "EIA / FRED",
    "source_url": "https://fred.stlouisfed.org/series/DJFUELUSGULF",
    "region": "米国ガルフコースト",
}


def fetch_jet_fuel(info):
    today = datetime.now(JST).date()
    response = requests.get(
        "https://fred.stlouisfed.org/graph/fredgraph.csv",
        params={"id": info["symbol"], "cosd": str(today - timedelta(days=45))},
        timeout=15,
    )
    response.raise_for_status()
    observations = {}
    for row in csv.DictReader(response.text.splitlines()):
        raw = row.get(info["symbol"])
        if not raw or raw == ".":
            continue
        day = datetime.strptime(row["observation_date"], "%Y-%m-%d").date()
        value = float(raw)
        if day <= today and math.isfinite(value) and value > 0:
            observations[day] = value
    dates = sorted(observations)
    latest = dates[-1]
    price = observations[latest]
    previous = observations[dates[-2]] if len(dates) > 1 else None
    return {
        **info,
        "price": price,
        "date": str(latest),
        "change_pct": round((price - previous) / previous * 100, 2) if previous else None,
    }


def fetch_stock(info):
    try:
        hist = yf.Ticker(info["symbol"]).history(period="5d")
        if hist.empty or len(hist) < 1:
            return None
        price_now  = float(hist.iloc[-1]["Close"])
        price_prev = float(hist.iloc[-2]["Close"]) if len(hist) >= 2 else None
        change     = round(price_now - price_prev, 2)        if price_prev else None
        change_pct = round(change / price_prev * 100, 2)     if price_prev else None
        return {
            "symbol":     info["symbol"],
            "name":       info["name"],
            "currency":   info["currency"],
            "price":      round(price_now, 2),
            "change":     change,
            "change_pct": change_pct,
            "date":       hist.index[-1].strftime("%Y-%m-%d"),
        }
    except Exception as e:
        print(f"  [SKIP stock] {info['symbol']}: {e}")
        return None


def fetch_commodity(info):
    try:
        hist = yf.Ticker(info["symbol"]).history(period="5d")
        if hist.empty or len(hist) < 1:
            return None
        price_now  = float(hist.iloc[-1]["Close"])
        price_prev = float(hist.iloc[-2]["Close"]) if len(hist) >= 2 else None
        change_pct = round((price_now - price_prev) / price_prev * 100, 2) if price_prev else None
        return {
            "name":       info["name"],
            "unit":       info["unit"],
            "price":      round(price_now, 2),
            "change_pct": change_pct,
            "date":       hist.index[-1].strftime("%Y-%m-%d"),
        }
    except Exception as e:
        print(f"  [SKIP commodity] {info['symbol']}: {e}")
        return None


FX_TICKERS = [
    {"symbol": "EURUSD=X", "name": "EUR/USD", "desc": "ユーロ/米ドル"},
    {"symbol": "JPY=X",    "name": "USD/JPY", "desc": "米ドル/円"},
    {"symbol": "USDHKD=X", "name": "USD/HKD", "desc": "米ドル/香港ドル"},
]


def fetch_fx(info):
    try:
        hist = yf.Ticker(info["symbol"]).history(period="5d")
        if hist.empty:
            return None
        price_now  = float(hist.iloc[-1]["Close"])
        price_prev = float(hist.iloc[-2]["Close"]) if len(hist) >= 2 else None
        change_pct = round((price_now - price_prev) / price_prev * 100, 3) if price_prev else None
        return {
            "symbol":     info["name"],
            "name":       info["desc"],
            "price":      round(price_now, 4),
            "change_pct": change_pct,
            "date":       hist.index[-1].strftime("%Y-%m-%d"),
        }
    except Exception as e:
        print(f"  [SKIP FX] {info['symbol']}: {e}")
        return None


def fetch_euribor_3m():
    url = "https://data-api.ecb.europa.eu/service/data/FM/M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA"
    response = requests.get(url, params={"format": "csvdata", "lastNObservations": 2}, timeout=15)
    response.raise_for_status()
    observations = sorted(
        (row["TIME_PERIOD"], float(row["OBS_VALUE"]))
        for row in csv.DictReader(response.text.splitlines())
        if row.get("OBS_VALUE")
    )
    date, value = observations[-1]
    datetime.strptime(date, "%Y-%m")
    change = value - observations[-2][1] if len(observations) >= 2 else None
    return {"name": "EURIBOR 3M", "frequency": "monthly", "value": value, "change": change, "unit": "%", "date": date}


def fetch_sofr():
    url = "https://markets.newyorkfed.org/api/rates/secured/sofr/last/1.json"
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    rate = response.json()["refRates"][0]
    date = rate["effectiveDate"]
    datetime.strptime(date, "%Y-%m-%d")
    return {"name": "SOFR", "value": float(rate["percentRate"]), "unit": "%", "date": date}


def fetch_yield(symbol, name):
    try:
        hist = yf.Ticker(symbol).history(period="5d")
        if hist.empty:
            return None
        value_now  = float(hist.iloc[-1]["Close"])
        value_prev = float(hist.iloc[-2]["Close"]) if len(hist) >= 2 else None
        change     = round(value_now - value_prev, 3) if value_prev else None
        return {
            "name":   name,
            "value":  round(value_now, 3),
            "unit":   "%",
            "change": change,
            "date":   hist.index[-1].strftime("%Y-%m-%d"),
        }
    except Exception as e:
        print(f"  [SKIP yield] {symbol}: {e}")
        return None


def sanitize(obj):
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    return obj


def collect(entries, fetch, field):
    results = []
    for entry in entries:
        try:
            record = sanitize(fetch(entry))
        except (requests.RequestException, KeyError, ValueError, IndexError, TypeError) as error:
            print(f"  [SKIP] {entry['name']}: {error}")
            record = None
        available = record is not None and isinstance(record.get(field), (int, float))
        print(f"  [{'OK' if available else 'UNAVAILABLE'}] {entry['name']}")
        results.append(record if available else {**entry, field: None, "status": "unavailable"})
    return results


def main():
    rates = [
        {"name": "SOFR", "unit": "%", "fetch": fetch_sofr},
        {"name": "EURIBOR 3M", "frequency": "monthly", "unit": "%", "fetch": fetch_euribor_3m},
        {"name": "米10年債", "unit": "%", "fetch": lambda: fetch_yield("^TNX", "米10年債")},
        {"name": "米3ヶ月債", "unit": "%", "fetch": lambda: fetch_yield("^IRX", "米3ヶ月債")},
    ]
    groups = {
        "lessor_stocks": collect(LESSOR_STOCKS, fetch_stock, "price"),
        "airline_stocks": collect(AIRLINE_STOCKS, fetch_stock, "price"),
        "mfr_stocks": collect(MFR_STOCKS, fetch_stock, "price"),
        "jet_fuel": collect([JET_FUEL], fetch_jet_fuel, "price"),
        "commodities": collect(COMMODITY_TICKERS, fetch_commodity, "price"),
        "fx_rates": collect(FX_TICKERS, fetch_fx, "price"),
        "rates": collect(rates, lambda rate: rate["fetch"](), "value"),
    }
    total = sum(record.get("status") != "unavailable" for group in groups.values() for record in group)
    if total == 0:
        print("::warning::マーケット指標を取得できませんでした。前回のデータを保持します。")
        return 3

    for record in groups["rates"]:
        record.pop("fetch", None)
    output = {"updated_at_jst": datetime.now(JST).strftime("%Y-%m-%d %H:%M"), **groups}
    script_dir = os.path.dirname(os.path.abspath(__file__))
    output_path = os.path.join(os.path.dirname(script_dir), "market_data.json")
    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(output, file, ensure_ascii=False, indent=2, allow_nan=False)
    print(f"Done. {total} items saved → {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
