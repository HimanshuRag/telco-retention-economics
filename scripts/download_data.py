#!/usr/bin/env python3
"""Download the canonical IBM Telco Customer Churn extract and verify its shape.

The file is the real public IBM Telco Customer Churn dataset
(WA_Fn-UseC_-Telco-Customer-Churn.csv): 7,043 customers, 21 columns.
"""
from __future__ import annotations

import csv
import hashlib
import io
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data" / "raw" / "WA_Fn-UseC_-Telco-Customer-Churn.csv"

# Canonical filename mirrors. The treselle copy is LF; the plotly copy is the
# same content with CRLF line endings. Both are accepted after newline normalisation.
SOURCES = [
    "https://raw.githubusercontent.com/treselle-systems/customer_churn_analysis/master/WA_Fn-UseC_-Telco-Customer-Churn.csv",
    "https://raw.githubusercontent.com/plotly/datasets/master/telco-customer-churn-by-IBM.csv",
]

EXPECTED_ROWS = 7043
EXPECTED_COLS = 21
EXPECTED_HEADER = [
    "customerID", "gender", "SeniorCitizen", "Partner", "Dependents", "tenure",
    "PhoneService", "MultipleLines", "InternetService", "OnlineSecurity",
    "OnlineBackup", "DeviceProtection", "TechSupport", "StreamingTV",
    "StreamingMovies", "Contract", "PaperlessBilling", "PaymentMethod",
    "MonthlyCharges", "TotalCharges", "Churn",
]


def validate_csv_bytes(payload: bytes) -> tuple[int, int]:
    text = payload.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise ValueError("Downloaded file is empty")
    header = rows[0]
    data = [r for r in rows[1:] if r]
    if header != EXPECTED_HEADER:
        raise ValueError(f"Unexpected header: {header}")
    if len(data) != EXPECTED_ROWS or len(header) != EXPECTED_COLS:
        raise ValueError(f"Unexpected shape: {len(data)} rows x {len(header)} columns")
    if any(len(r) != EXPECTED_COLS for r in data):
        raise ValueError("At least one data row does not have 21 columns")
    return len(data), len(header)


def download() -> tuple[bytes, str]:
    errors = []
    for url in SOURCES:
        try:
            with urllib.request.urlopen(url, timeout=60) as resp:
                payload = resp.read()
            validate_csv_bytes(payload)
            return payload, url
        except Exception as exc:  # noqa: BLE001 - try the next public mirror
            errors.append(f"{url}: {exc}")
    raise RuntimeError("Could not download a valid dataset:\n" + "\n".join(errors))


def main() -> int:
    RAW_PATH.parent.mkdir(parents=True, exist_ok=True)
    if RAW_PATH.exists():
        try:
            rows, cols = validate_csv_bytes(RAW_PATH.read_bytes())
            digest = hashlib.sha256(RAW_PATH.read_bytes()).hexdigest()
            print(f"Local dataset verified: {RAW_PATH}")
            print(f"Rows: {rows} | Columns: {cols} | SHA-256: {digest}")
            return 0
        except ValueError as exc:
            print(f"Local dataset failed validation ({exc}); downloading again.")

    payload, url = download()
    # Store LF-normalised canonical content so the committed file is stable.
    text = payload.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    RAW_PATH.write_text(text, encoding="utf-8", newline="\n")
    rows, cols = validate_csv_bytes(RAW_PATH.read_bytes())
    digest = hashlib.sha256(RAW_PATH.read_bytes()).hexdigest()
    print(f"Downloaded from: {url}")
    print(f"Saved: {RAW_PATH}")
    print(f"Rows: {rows} | Columns: {cols} | SHA-256: {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
