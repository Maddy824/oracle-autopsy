# Audit a local backtest export

`autopsy audit` reads three **local, UTF-8 CSV files** as data and independently reconstructs equity from executed fills. It produces a JSON report on standard output with the first discrepant bar, reported and reference equity, gap (reported minus reference), and the fills since the preceding bar. It does not execute strategy code, fetch prices, connect to a broker, or place orders.

## Try a fictional example

From the repository root with the package installed:

```sh
autopsy audit --prices docs/audit-sample/prices.csv \
  --fills docs/audit-sample/fills.csv --equity docs/audit-sample/equity.csv \
  --start-cash 1000 --complete
```

The sample is the fictional duplicated-principal case from the investigation lab. A single share is bought and sold for ₹100, and each execution costs ₹1. It reports ₹1,098 at bar 2 instead of ₹998. The ledger returns `FAIL` with a ₹100 gap. Look-ahead remains `CAN'T TELL`. Remove `--complete` to see the conditional replay without an accounting verdict.

## CSV format

Column names are exact (order is flexible). Use ISO 8601 timestamps with seconds and a timezone offset or `Z`, e.g. `2025-01-02T00:00:00+05:30`. Equivalent instants are normalized to Asia/Kolkata; input rows need not be chronologically sorted. Fill row order is retained within a timestamp.

| File | Columns | Constraints |
| --- | --- | --- |
| Prices | `time,symbol,open,high,low,close,volume` | Unique symbol/time pairs; finite positive OHLC with low ≤ open/close ≤ high; nonnegative volume |
| Fills | `time,symbol,side,qty,price,fee` | Exact symbol/time match to a price bar; BUY or SELL; positive integer shares and finite positive execution price; finite nonnegative fee |
| Equity | `time,equity` | Unique timestamp; finite account equity after all fills at that bar |

Use a header even for an empty fill history. Repeated identical fill rows are treated as separate executions; exports must not contain accidental duplicates. Missing, duplicate or malformed cells and unsupported columns are rejected. A valid but empty price history, or a reported equity series that does not cover every distinct price timestamp exactly, cannot establish a ledger verdict.

## Accounting assumptions

Use `--complete` **only** if all the following hold:

- Starting holdings are zero; `--start-cash` is the exact cash before the first bar.
- All executed fills, including partial executions and their complete costs, are supplied. The files cover the same account and time interval.
- There are no deposits, withdrawals, dividends, interest, splits, financing charges, taxes outside the provided fees, or other non-fill cash/share changes.
- All symbols share one currency and use whole shares, without contract multipliers or currency conversions. SELL reduces signed holdings (possibly short); BUY increases them.
- Equity is valued after all fills at each price timestamp, using close prices. For multiple symbols, the latest observed close is carried forward when a symbol has no row for that timestamp.
- Execution prices already include slippage if applicable. This is a cash-and-holdings identity, not a check of whether fills were executable, settled, or within margin or position limits.

The default absolute tolerance is 0.01 currency units; override with `--tolerance`. A mismatch under these assumptions is evidence of an accounting discrepancy, not proof of fraud or its specific cause. The command cannot verify whether fills were omitted or whether the stated assumptions are true. Without confirmation, the ledger is `CAN'T TELL` and any comparison is explicitly conditional. Features, signals, execution timing realism and temporal leakage cannot be established from these exports alone.

| Exit code | Ledger result |
| --- | --- |
| 0 | PASS — agreement for the supplied data and assumptions |
| 1 | FAIL — unexplained difference beyond tolerance |
| 2 | Invalid inputs or unreadable files |
| 3 | CAN'T TELL — incomplete evidence |

**Paper only. Never places orders. Not investment advice.**
