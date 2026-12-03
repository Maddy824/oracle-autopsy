from pathlib import Path

import pytest

from autopsy.adapters.csv_audit import audit_csv
from autopsy.cli import main

SAMPLE = Path(__file__).resolve().parents[1] / "docs/audit-sample"


def audit(prices=None, fills=None, equity=None, **kwargs):
    return audit_csv(prices or SAMPLE / "prices.csv", fills or SAMPLE / "fills.csv",
                     equity or SAMPLE / "equity.csv", start_cash=1000, **kwargs)


def test_sample_and_cli(capsys):
    report = audit(complete=True)
    assert report["ledger"]["verdict"] == "FAIL"
    assert report["ledger"]["evidence"]["first_bad_bar"] == 2
    assert report["ledger"]["evidence"]["gap"] == 100
    assert report["lookahead"]["verdict"] == "CAN'T TELL"
    args = ["audit", "--prices", str(SAMPLE / "prices.csv"), "--fills", str(SAMPLE / "fills.csv"),
            "--equity", str(SAMPLE / "equity.csv"), "--start-cash", "1000"]
    assert main(args) == 3
    assert "CAN'T TELL" in capsys.readouterr().out
    assert main(args + ["--complete"]) == 1
    assert '"first_bad_bar": 2' in capsys.readouterr().out


def test_clean_and_incomplete(tmp_path):
    path = tmp_path / "equity.csv"
    path.write_text((SAMPLE / "equity.csv").read_text().replace("1098", "998"))
    assert audit(equity=path, complete=True)["ledger"]["verdict"] == "PASS"
    assert audit(equity=path)["ledger"]["verdict"] == "CAN'T TELL"
    path.write_text("\n".join(path.read_text().splitlines()[:-1]) + "\n")
    assert audit(equity=path, complete=True)["ledger"]["verdict"] == "CAN'T TELL"


@pytest.mark.parametrize("old,new", [
    ("2025-01-02T00:00:00+05:30", "2025-01-02"),
    (",BUY,1,", ",BUY,1.5,"),
    (",BUY,1,", ",BUY,-1,"),
    (",BUY,1,", ",BAD,1,"),
    (",BUY,1,100.0,1.0", ",BUY,1,100.0,nan"),
    ("2025-01-02T00:00:00+05:30", "2025-02-02T00:00:00+05:30"),
])
def test_invalid_fills(tmp_path, old, new):
    path = tmp_path / "fills.csv"
    source = (SAMPLE / "fills.csv").read_text()
    assert old in source
    path.write_text(source.replace(old, new))
    with pytest.raises(ValueError):
        audit(fills=path, complete=True)


def test_no_network_and_cli_json(monkeypatch, capsys):
    import json
    import socket

    def forbidden(*args, **kwargs):
        pytest.fail("audit attempted network access")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    args = ["audit", "--prices", str(SAMPLE / "prices.csv"), "--fills", str(SAMPLE / "fills.csv"),
            "--equity", str(SAMPLE / "equity.csv"), "--start-cash", "1000", "--complete"]
    assert main(args) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ledger"]["evidence"]["fills_since_previous_bar"][0]["side"] == "SELL"
    assert report["ledger"]["evidence"]["first_bad_time"] == "2025-01-03T00:00:00+05:30"


@pytest.mark.parametrize("file", ["prices", "equity"])
def test_duplicate_time_rejected(tmp_path, file):
    source = (SAMPLE / f"{file}.csv").read_text()
    path = tmp_path / f"{file}.csv"
    path.write_text(source + source.splitlines()[1] + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        audit(**{file: path}, complete=True)


@pytest.mark.parametrize("old,new", [
    ("100.0,100.0,100.0,100.0,10.0", "100.0,90.0,100.0,100.0,10.0"),
    ("100.0,100.0,100.0,100.0,10.0", "100.0,100.0,100.0,inf,10.0"),
    ("100.0,100.0,100.0,100.0,10.0", "100.0,100.0,100.0,100.0,-1.0"),
])
def test_invalid_price_bars(tmp_path, old, new):
    path = tmp_path / "prices.csv"
    path.write_text((SAMPLE / "prices.csv").read_text().replace(old, new))
    with pytest.raises(ValueError):
        audit(prices=path, complete=True)


def test_empty_evidence_and_header_only_fills(tmp_path):
    prices = tmp_path / "prices.csv"
    fills = tmp_path / "fills.csv"
    equity = tmp_path / "equity.csv"
    for path in (prices, fills, equity):
        path.write_text((SAMPLE / path.name).read_text().splitlines()[0] + "\n")
    assert audit(prices=prices, fills=fills, equity=equity, complete=True)["ledger"]["verdict"] == "CAN'T TELL"
    equity.write_text((SAMPLE / "equity.csv").read_text().replace("999.0", "1000.0").replace("1098.0", "1000.0"))
    assert audit(fills=fills, equity=equity, complete=True)["ledger"]["verdict"] == "PASS"
