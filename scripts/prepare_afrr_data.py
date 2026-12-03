"""aFRR capacity prices and volumes for France from the ENTSO-E Transparency Platform.

ENTSO-E article 17.1.C ("price of reserved balancing reserves") and 17.1.B ("amount"), process type
A51 (aFRR), daily market agreement (A01), upward and downward. RTE reopened the daily aFRR capacity
auction in June 2024; months without data are kept empty.

    python scripts/prepare_afrr_data.py
writes data/processed/afrr_capacity.csv (hourly, UTC; prices in EUR/MW/h, volumes in MW; not committed)
and results/afrr_inputs.csv (monthly means).
"""

import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
from entsoe.exceptions import NoMatchingDataError

from bvf.data import RAW_DIR, _entsoe_client, entsoe_monthly

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
YEARS = (2024, 2025, 2026)


def fetcher(kind: str, direction: str):
    def fetch(start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        c = _entsoe_client()
        query = c.query_contracted_reserve_prices if kind == "price" else c.query_contracted_reserve_amount
        try:
            df = query("FR", process_type="A51", type_marketagreement_type="A01", start=start, end=end)
        except NoMatchingDataError:
            return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="Europe/Paris"))
        return df[direction] if direction in df else pd.Series(dtype=float, index=df.index[:0])
    return fetch


def per_mw_hour(name: str) -> pd.Series:
    """Hourly price in EUR per MW and hour, from the cached series at its native resolution.

    ENTSO-E gives the price per MW and per market time unit (30 min until 2024, 15 min from
    2025-01-01): the hourly mean of the native values is multiplied by the number of units per hour.
    Evidence for this reading is in docs/assumptions.md.
    """
    parts = [pd.read_csv(f, index_col="utc", parse_dates=True).iloc[:, 0]
             for f in sorted((RAW_DIR / "entsoe" / "extra" / name).glob("*.csv"))]
    s = pd.concat(parts).dropna().sort_index()
    s = s[~s.index.duplicated()]
    step = pd.Series(s.index, index=s.index).diff().dt.total_seconds().div(60)
    minutes = step[step > 0].groupby(s.index[step > 0].date).agg(lambda x: x.mode().iloc[0])
    per_hour = pd.Series(s.index.date, index=s.index).map(60 / minutes).bfill()
    return (s * per_hour).resample("h").mean()


def main() -> None:
    jobs = [(f"afrr_{k}_{d.lower()}", k, d, y) for k in ("price", "amount") for d in ("Up", "Down") for y in YEARS]
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        series = list(pool.map(lambda j: (j[0], entsoe_monthly(j[0], fetcher(j[1], j[2]), j[3])), jobs))
    cols = {}
    for name, s in series:
        cols[name] = pd.concat([cols[name], s]) if name in cols else s
    for name in ("afrr_price_up", "afrr_price_down"):
        cols[name] = per_mw_hour(name)
    df = pd.DataFrame({k: v[~v.index.duplicated()] for k, v in cols.items()}).sort_index()
    df = df[df.index < pd.Timestamp("2026-12-01", tz="Europe/Paris")]
    df.index.name = "time_utc"
    out = ROOT / "data" / "processed" / "afrr_capacity.csv"
    df.to_csv(out)
    monthly = df.groupby(df.index.tz_convert("Europe/Paris").strftime("%Y-%m")).mean()
    monthly["hours_with_price"] = df["afrr_price_up"].notna().groupby(
        df.index.tz_convert("Europe/Paris").strftime("%Y-%m")).sum()
    monthly.index.name = "month"
    monthly.round(3).to_csv(ROOT / "results" / "afrr_inputs.csv")
    print(monthly.round(2).to_string())


if __name__ == "__main__":
    main()
