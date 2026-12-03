"""Build the offline lab from the preserved run and fictional teaching fixtures."""

import ast
import csv
from io import StringIO
from dataclasses import asdict, replace
import json
from pathlib import Path

import pandas as pd

from autopsy.checks.ledger_check import check_ledger
from autopsy.checks.lookahead import check_lookahead
from autopsy.ledger import replay
from autopsy.types import Fill, RunRecord
from cases.oracle.run_case import run_oracle_case

ROOT = Path(__file__).resolve().parents[2]


def _source():
    path = ROOT / "cases/oracle/original/oracle_env.py"
    source = path.read_text()
    tree = ast.parse(source)
    result = []
    for method, operator in (("_open_position", ast.Sub), ("_close_position", ast.Add)):
        fn = next(node for node in ast.walk(tree)
                  if isinstance(node, ast.FunctionDef) and node.name == method)
        node, = [node for node in ast.walk(fn)
                 if isinstance(node, ast.AugAssign) and isinstance(node.op, operator)
                 and ast.unparse(node.target) == "self.balance"]
        result.append({"method": method, "line": node.lineno,
                       "text": ast.get_source_segment(source, node)})
    return result


def _check(result):
    return json.loads(json.dumps(asdict(result), default=lambda obj: obj.isoformat()
                                 if isinstance(obj, pd.Timestamp) else asdict(obj)))


def _teaching_inputs():
    times = pd.date_range("2025-01-01", periods=4, tz="Asia/Kolkata")
    prices = pd.DataFrame({"symbol": "FICTION", "open": [100., 100., 100., 105.],
                           "high": [100., 100., 100., 105.],
                           "low": [100., 100., 100., 105.],
                           "close": [100., 100., 100., 105.], "volume": 10.}, index=times)
    fills = [Fill(times[1], "FICTION", "BUY", 1, 100., 1.),
             Fill(times[2], "FICTION", "SELL", 1, 100., 1.)]
    return prices, fills


def teaching_cases():
    """Small explicit defective reporters, with the same independent checks as Oracle."""
    prices, fills = _teaching_inputs()
    times = prices.index
    reference = replay(fills, prices, 1000.).equity

    def causal(frame):
        return frame[["close"]].rename(columns={"close": "signal"})

    def future(frame):
        return causal(frame).shift(-1)

    # The invented reporter credits the entry principal a second time at exit.
    duplicate = reference.copy()
    duplicate.loc[times[2]:] += fills[0].qty * fills[0].price
    no_fees = replay([replace(fill, fee=0.) for fill in fills], prices, 1000.).equity
    cases = [
        ("A: Round trip", "fees", no_fees, causal,
         "The reporter reconstructs the account with all execution fees set to zero."),
        ("B: Four bars", "clean", reference, causal,
         "The reporter uses the recorded fees and only the current close for its feature."),
        ("C: Same close", "principal", duplicate, causal,
         "The reporter adds the entry principal again at exit."),
        ("D: Second account", "future", reference, future,
         "The feature reads the next close: signal = close.shift(-1)."),
    ]
    for title, answer, reported, feature, explanation in cases:
        record = RunRecord(fills, reported, prices, 1000.)
        temporal = check_lookahead(feature, prices)
        full = feature(prices)
        prefix = feature(prices.iloc[:1])
        yield {"title": title, "answer": answer, "explanation": explanation,
               "ledger": _check(check_ledger(record)), "lookahead": _check(temporal),
               "bars": [{"bar": i, "close": float(prices.close.iloc[i]),
                         "reported": float(reported.iloc[i]),
                         "reference": float(reference.iloc[i]),
                         "fee": sum(f.fee for f in fills if f.time == t),
                         "signal": None if pd.isna(full.iloc[i, 0]) else float(full.iloc[i, 0])}
                        for i, t in enumerate(times)],
               "prefix_signal": None if pd.isna(prefix.iloc[0, 0]) else float(prefix.iloc[0, 0])}


def evidence():
    case = run_oracle_case()
    record = case["record"]
    reference = replay(record.fills, record.prices, record.start_cash)
    fills_by_time = {}
    for fill in record.fills:
        fills_by_time.setdefault(fill.time, []).append(
            {"side": fill.side, "qty": fill.qty, "price": fill.price, "fee": fill.fee})
    rows = []
    for i, (time, account) in enumerate(reference.iterrows()):
        rows.append({"bar": i, "date": time.date().isoformat(),
                     "reported": float(record.reported_equity.loc[time]),
                     "reference": float(account.equity), "cash": float(account.cash),
                     "holdings": float(account.holdings_value),
                     "shares": sum(account.positions.values()),
                     "close": float(record.prices.loc[time, "close"]),
                     "fills": fills_by_time.get(time, [])})
    return {"oracle": {"rows": rows, "start_cash": record.start_cash,
                       "ledger": _check(case["ledger"]),
                       "lookahead": _check(case["lookahead"]),
                       "drawdown": {"reported": case["oracle_drawdown"],
                                    "reference": case["true_drawdown"]},
                       "source": _source()},
            "casebook": list(teaching_cases())}


def build_html():
    payload = json.dumps(evidence(), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return Path(__file__).with_name("template.html").read_text(encoding="utf-8").replace(
        "__EVIDENCE__", payload.replace("<", "\\u003c"))


def sample_csvs():
    """Export the duplicated-principal case as standalone CSV inputs."""
    prices, fills = _teaching_inputs()
    case = next(case for case in teaching_cases() if case["answer"] == "principal")

    def encode(header, rows):
        stream = StringIO()
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
        return stream.getvalue()

    return {
        "prices.csv": encode(["time", *prices.columns], (
            [time.isoformat(), *row] for time, row in prices.iterrows())),
        "fills.csv": encode(["time", "symbol", "side", "qty", "price", "fee"], (
            [f.time.isoformat(), f.symbol, f.side, f.qty, f.price, f.fee] for f in fills)),
        "equity.csv": encode(["time", "equity"], (
            [time.isoformat(), row["reported"]] for time, row in zip(prices.index, case["bars"]))),
    }


if __name__ == "__main__":
    output = ROOT / "docs/lab/index.html"
    output.write_text(build_html(), encoding="utf-8")
    print("Wrote docs/lab/index.html")
    for name, content in sample_csvs().items():
        (ROOT / "docs/audit-sample" / name).write_text(content, encoding="utf-8")
    print("Wrote docs/audit-sample CSVs")
