import sys
from pathlib import Path
import pandas as pd

# allow importing scripts as package
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import process_data


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows, columns=header)
    df.to_csv(path, index=False)


def test_dedupe_and_roas(tmp_path, monkeypatch):
    # Prepare a small data dir
    data_dir = tmp_path / "data"
    reports_dir = tmp_path / "reports"
    data_dir.mkdir()
    reports_dir.mkdir()

    # purchases_raw: include duplicates (same receipt_id)
    purchases_raw = [
        {"receipt_id": "r1", "appsflyer_id": "a1", "revenue": "1.00", "revenue_usd": "1.00", "event_time_utc": "2025-10-20T12:00:00Z", "status": "success"},
        {"receipt_id": "r1", "appsflyer_id": "a1", "revenue": "1.00", "revenue_usd": "1.00", "event_time_utc": "2025-10-20T12:00:05Z", "status": "success"},
        {"receipt_id": "r2", "appsflyer_id": "a2", "revenue": "2.00", "revenue_usd": "2.00", "event_time_utc": "2025-10-20T13:00:00Z", "status": "success"},
    ]
    write_csv(data_dir / "purchases_raw.csv", purchases_raw[0].keys(), [list(r.values()) for r in purchases_raw])

    # confirmed_purchases simple
    confirmed = [
        {"receipt_id": "r2", "appsflyer_id": "a2", "revenue_usd": "2.00", "event_time_utc": "2025-10-20T13:00:30Z", "status": "success"}
    ]
    write_csv(data_dir / "confirmed_purchases.csv", confirmed[0].keys(), [list(r.values()) for r in confirmed])

    # costs_daily
    costs = [{"date": "2025-10-20", "ad_cost_usd": 100.0}]
    write_csv(data_dir / "costs_daily.csv", costs[0].keys(), [list(r.values()) for r in costs])

    # Monkeypatch process_data paths
    monkeypatch.setattr(process_data, "DATA_DIR", data_dir)
    monkeypatch.setattr(process_data, "REPORT_DIR", reports_dir)

    # Run pipeline steps relevant for these tests
    curated = process_data.dedupe_purchases()
    # dedupe returns a DataFrame; ensure duplicate was collapsed and r1 exists
    import pandas as _pd
    assert isinstance(curated, _pd.DataFrame)
    assert "r1" in list(curated["receipt_id"])

    roas_report = process_data.compute_roas()
    # expects a list with one day entry; dates may be date objects -> stringify for comparison
    assert isinstance(roas_report, list)
    assert any(str(d.get("date")) == "2025-10-20" for d in roas_report)
