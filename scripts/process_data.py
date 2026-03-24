#!/usr/bin/env python3
"""Simple ETL for data reliability tasks:
- Deduplicate purchases_raw.csv
- Reconcile raw vs confirmed purchases within ±10 minutes
- Compute ROAS and flag anomalies (D-1 vs 7-day avg)
- Compute DAU and ARPDAU for D-1

Outputs are written to `reports/`.
"""
from pathlib import Path
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import json

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
REPORT_DIR = ROOT / "reports"
REPORT_DIR.mkdir(exist_ok=True)


def read_csv(name: str):
    p = DATA_DIR / name
    if not p.exists():
        return pd.DataFrame()
    return pd.read_csv(p)


def normalize_revenue(x):
    if pd.isna(x):
        return np.nan
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip()
    s = s.replace(',', '.')
    try:
        return float(s)
    except Exception:
        return np.nan


def dedupe_purchases():
    df = read_csv("purchases_raw.csv")
    if df.empty:
        print("purchases_raw.csv not found or empty")
        return pd.DataFrame()

    # normalize revenue and timestamps
    df["revenue_usd"] = df["revenue_usd"].apply(normalize_revenue)
    df["event_time_utc"] = pd.to_datetime(df["event_time_utc"], utc=True, errors="coerce")

    # Canonicalize receipt_id where possible
    df["receipt_id"] = df["receipt_id"].astype(str)

    # Remove exact duplicate rows
    before = len(df)
    df = df.drop_duplicates()

    # Deduplicate by receipt_id prioritizing non-chargeback and highest revenue
    def choose_group(g):
        if len(g) == 1:
            return g.iloc[0:1]
        # prefer status != chargeback
        non_cb = g[g["status"] != "chargeback"]
        if not non_cb.empty:
            # if multiple, pick first with max revenue
            idx = non_cb["revenue_usd"].idxmax()
            return g.loc[[idx]]
        # otherwise pick the one with max revenue
        idx = g["revenue_usd"].idxmax()
        return g.loc[[idx]]

    df_curated = df.groupby("receipt_id", dropna=False, group_keys=False).apply(lambda g: choose_group(g)).reset_index(drop=True)

    # remove negative or zero revenue rows unless they are legitimate (keep for audit) - here we drop negatives
    df_curated = df_curated[df_curated["revenue_usd"].fillna(0) > 0]

    print(f"dedupe: before={before}, after={len(df_curated)}")
    out_path = REPORT_DIR / "purchases_curated.csv"
    df_curated.to_csv(out_path, index=False)
    return df_curated


def reconcile(raw: pd.DataFrame):
    confirmed = read_csv("confirmed_purchases.csv")
    if confirmed.empty:
        print("confirmed_purchases.csv not found or empty")
        return {}

    confirmed["revenue_usd"] = confirmed["revenue_usd"].apply(normalize_revenue)
    confirmed["event_time_utc"] = pd.to_datetime(confirmed["event_time_utc"], utc=True, errors="coerce")
    confirmed["receipt_id"] = confirmed["receipt_id"].astype(str)

    # Exact match by receipt_id
    raw_map = raw.set_index("receipt_id")
    confirmed_map = confirmed.set_index("receipt_id")

    results = []

    matched_receipts = set(raw_map.index).intersection(set(confirmed_map.index))
    for r in matched_receipts:
        rr = raw_map.loc[r]
        cr = confirmed_map.loc[r]
        results.append({"receipt_id": r, "status": "matched", "raw_time": str(rr["event_time_utc"]), "confirmed_time": str(cr["event_time_utc"]), "raw_revenue": float(rr["revenue_usd"]), "confirmed_revenue": float(cr["revenue_usd"] )})

    # raw-only
    for r in set(raw_map.index) - matched_receipts:
        rr = raw_map.loc[r]
        results.append({"receipt_id": r, "status": "af_only", "raw_time": str(rr["event_time_utc"]), "raw_revenue": float(rr["revenue_usd"])})

    # confirmed-only
    for r in set(confirmed_map.index) - matched_receipts:
        cr = confirmed_map.loc[r]
        # try fuzzy match by appsflyer_id + time window ±10m
        af_id = cr.get("appsflyer_id")
        time = cr.get("event_time_utc")
        window = (raw["appsflyer_id"] == af_id) & (raw["event_time_utc"] >= (time - pd.Timedelta(minutes=10))) & (raw["event_time_utc"] <= (time + pd.Timedelta(minutes=10))) & (raw["revenue_usd"] == cr.get("revenue_usd"))
        candidates = raw[window]
        if not candidates.empty:
            # consider matched via fuzzy
            rr = candidates.iloc[0]
            results.append({"receipt_id": cr.name if hasattr(cr, 'name') else str(cr.get('receipt_id')), "status": "matched_fuzzy", "raw_receipt": rr["receipt_id"], "raw_time": str(rr["event_time_utc"]), "confirmed_time": str(cr["event_time_utc"])})
        else:
            results.append({"receipt_id": cr.get("receipt_id"), "status": "confirmed_only", "confirmed_time": str(cr["event_time_utc"]), "confirmed_revenue": float(cr["revenue_usd"])})

    # Save reconciliation
    out_json = REPORT_DIR / "reconciliation.json"
    with open(out_json, "w") as f:
        json.dump(results, f, indent=2)

    return results


def compute_roas():
    confirmed = read_csv("confirmed_purchases.csv")
    costs = read_csv("costs_daily.csv")
    if confirmed.empty or costs.empty:
        print("confirmed_purchases.csv or costs_daily.csv missing")
        return {}

    confirmed["event_time_utc"] = pd.to_datetime(confirmed["event_time_utc"], utc=True, errors="coerce")
    confirmed["date"] = confirmed["event_time_utc"].dt.date
    rev_by_date = confirmed.groupby("date")["revenue_usd"].sum().reset_index()
    costs["date"] = pd.to_datetime(costs["date"]).dt.date
    merged = rev_by_date.merge(costs.groupby("date")["ad_cost_usd"].sum().reset_index(), on="date", how="left").fillna(0)
    merged["roas"] = merged.apply(lambda r: (r["revenue_usd"] / r["ad_cost_usd"]) if r["ad_cost_usd"] > 0 else None, axis=1)

    # 7-day rolling average of roas (skip nulls)
    merged_sorted = merged.sort_values("date")
    merged_sorted["roas_7d_avg"] = merged_sorted["roas"].rolling(7, min_periods=1).mean()

    # flag days where roas < 50% of 7d avg
    merged_sorted["anomaly"] = merged_sorted.apply(lambda r: True if (r["roas"] is not None and r["roas_7d_avg"] is not None and r["roas"] < 0.5 * r["roas_7d_avg"]) else False, axis=1)

    out = merged_sorted.to_dict(orient="records")
    with open(REPORT_DIR / "roas_report.json", "w") as f:
        json.dump(out, f, default=str, indent=2)

    anomalies = [r for r in out if r.get("anomaly")]
    with open(REPORT_DIR / "roas_anomalies.json", "w") as f:
        json.dump(anomalies, f, default=str, indent=2)

    return out


def compute_arpdau():
    sessions = read_csv("sessions.csv")
    confirmed = read_csv("confirmed_purchases.csv")
    if sessions.empty:
        print("sessions.csv missing")
        return {}

    sessions["event_timestamp_utc"] = pd.to_datetime(sessions["event_timestamp_utc"], utc=True, errors="coerce")
    sessions["date"] = sessions["event_timestamp_utc"].dt.date
    dau = sessions.groupby("date")["user_id"].nunique().reset_index().rename(columns={"user_id": "dau"})

    if not confirmed.empty:
        confirmed["event_time_utc"] = pd.to_datetime(confirmed["event_time_utc"], utc=True, errors="coerce")
        confirmed["date"] = confirmed["event_time_utc"].dt.date
        revenue = confirmed.groupby("date")["revenue_usd"].sum().reset_index()
    else:
        revenue = pd.DataFrame(columns=["date", "revenue_usd"])

    merged = dau.merge(revenue, on="date", how="left").fillna(0)
    merged["arpdau"] = merged.apply(lambda r: (r["revenue_usd"] / r["dau"]) if r["dau"] > 0 else None, axis=1)

    out = merged.to_dict(orient="records")
    with open(REPORT_DIR / "arpdau_report.json", "w") as f:
        json.dump(out, f, default=str, indent=2)

    # D-1 report
    if not merged.empty:
        latest_date = max(merged["date"])
        d1 = latest_date - timedelta(days=1)
        row = merged[merged["date"] == d1]
        if not row.empty:
            with open(REPORT_DIR / "arpdau_d1.json", "w") as f:
                json.dump(row.to_dict(orient="records"), f, default=str, indent=2)

    return out


def run_all():
    curated = dedupe_purchases()
    recon = reconcile(curated)
    roas = compute_roas()
    arpdau = compute_arpdau()
    print("Done. Reports written to", REPORT_DIR)


if __name__ == "__main__":
    run_all()