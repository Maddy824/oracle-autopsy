"""Strict, data-only local CSV ingestion and independent accounting audit."""

import csv
from dataclasses import asdict
from math import isfinite
from pathlib import Path
import re

import numpy as np
import pandas as pd

from autopsy.checks import CheckResult
from autopsy.checks.ledger_check import check_ledger
from autopsy.ledger import replay
from autopsy.types import Fill, RunRecord, _validate_start_cash

PRICE_FIELDS = ["time", "symbol", "open", "high", "low", "close", "volume"]
FILL_FIELDS = ["time", "symbol", "side", "qty", "price", "fee"]
EQUITY_FIELDS = ["time", "equity"]
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})")


def _rows(path, fields, label):
    """Require exact column set, no short/long rows or blank cells."""
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if not reader.fieldnames or sorted(reader.fieldnames) != sorted(fields):
            raise ValueError(f"{label}: expected columns {', '.join(fields)}")
        for row in reader:
            if None in row or any(value is None or not value.strip() for value in row.values()):
                raise ValueError(f"{label}: missing or extra value on line {reader.line_num}")
            yield row


def _time(value):
    if not _ISO.fullmatch(value):
        raise ValueError("time must be ISO 8601 with explicit timezone and seconds")
    try:
        return pd.Timestamp(value).tz_convert("Asia/Kolkata")
    except (ValueError, OverflowError, TypeError) as exc:
        raise ValueError("invalid timestamp") from exc


def _number(value):
    number = float(value)
    if not isfinite(number):
        raise ValueError("numbers must be finite")
    return number


def _prices(path):
    rows, times = [], []
    for row in _rows(path, PRICE_FIELDS, "prices"):
        time = _time(row.pop("time"))
        numbers = {name: _number(row[name]) for name in PRICE_FIELDS[2:]}
        o, h, low, c, v = (numbers[name] for name in PRICE_FIELDS[2:])
        if not (0 < low <= min(o, c) <= max(o, c) <= h and v >= 0):
            raise ValueError("invalid OHLCV bar")
        times.append(time)
        rows.append({"symbol": row["symbol"], **numbers})
    return pd.DataFrame(rows, columns=PRICE_FIELDS[1:],
                        index=pd.DatetimeIndex(times, tz="Asia/Kolkata")).astype(
        {name: float for name in PRICE_FIELDS[2:]})


def _fills(path):
    fills = []
    for row in _rows(path, FILL_FIELDS, "fills"):
        if not re.fullmatch(r"[0-9]+", row["qty"]):
            raise ValueError("qty must be a positive whole-share integer")
        fills.append(Fill(_time(row["time"]), row["symbol"], row["side"],
                          int(row["qty"]), _number(row["price"]), _number(row["fee"])))
    return fills


def _equity(path):
    times, values = [], []
    for row in _rows(path, EQUITY_FIELDS, "equity"):
        times.append(_time(row["time"]))
        values.append(_number(row["equity"]))
    series = pd.Series(values, index=pd.DatetimeIndex(times, tz="Asia/Kolkata"), dtype=float)
    if series.index.has_duplicates:
        raise ValueError("duplicate equity timestamp")
    return series


def audit_csv(prices_path, fills_path, equity_path, *, start_cash, complete=False, tol=0.01):
    """Replay executed fills; an attestation is required to conclude accounting."""
    _validate_start_cash(start_cash)
    if not isfinite(tol) or tol < 0:
        raise ValueError("tol must be finite and nonnegative")
    prices, fills, equity = _prices(prices_path), _fills(fills_path), _equity(equity_path)
    record = RunRecord(fills, equity, prices, start_cash)
    try:
        reference = replay(record.fills, record.prices, record.start_cash)
    except OverflowError as exc:
        raise ValueError("accounting overflow") from exc
    if not np.isfinite(reference[["cash", "holdings_value", "equity"]]).all().all():
        raise ValueError("accounting overflow")
    check = check_ledger(record, tol=tol)
    if check.verdict == "FAIL" and not isfinite(check.evidence["gap"]):
        raise ValueError("equity gap overflow")
    if not complete:
        check = CheckResult("ledger", "CAN'T TELL", {
            "reason": "complete fill history and starting-state assumptions not confirmed",
            "conditional_replay": asdict(check),
        })
    return {
        "ledger": asdict(check),
        "lookahead": asdict(CheckResult("lookahead", "CAN'T TELL", {
            "reason": "CSV exports alone cannot show how features or decisions were generated",
        })),
        "inputs": {"price_rows": len(prices), "fills": len(fills), "equity_rows": len(equity),
                   "start_cash": start_cash, "tolerance": tol, "complete_confirmed": complete},
        "notice": "Accounting only under documented assumptions. Not investment advice. Never places orders.",
    }
