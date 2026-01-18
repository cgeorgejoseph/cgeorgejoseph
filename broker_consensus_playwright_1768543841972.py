#!/usr/bin/env python3
"""
Stage 3 — Broker Consensus Confirmation (Institutional Validation)
-----------------------------------------------------------------

This script is designed to be used AFTER:
  - Stage 1: technical scan produces outputs/ISSSE_signals_ledger.csv
  - Stage 2: shortlist / recommendation step produces a candidate list

It enriches each candidate with Bing Finance "Analyst recommendation" using
a real browser renderer (Playwright) and filters to STRONG BUY.

Typical usage:
  python broker_consensus_playwright_1768543841972.py \
      --in_csv outputs/recommend_candidates.csv \
      --symbol_col Ticker \
      --out_csv outputs/recommend_candidates_STRONG_BUY.csv

If you don't have a Stage-2 candidate file yet, you can point --in_csv to:
  outputs/ISSSE_signals_ledger.csv
and it will process unique tickers from that file.

Requirements (one-time):
  pip install playwright
  playwright install chromium

Notes:
- Bing entitydetails pages can be client-side rendered, hence Playwright.
- The extraction is intentionally tolerant (label-based + regex fallback).
"""

import argparse
import csv
import re
import sys
import time
import urllib.parse
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
except Exception as e:
    print("ERROR: Playwright is not available. Install with: pip install playwright", file=sys.stderr)
    raise

# Optional (best-effort) company name resolution
try:
    import yfinance as yf  # type: ignore
except Exception:
    yf = None


RATING_WORDS = r"(Strong\s+buy|Buy|Hold|Sell|Strong\s+sell)"


def normalize_rating(x: Optional[str]) -> Optional[str]:
    if not x:
        return None
    v = re.sub(r"\s+", " ", str(x)).strip().lower()
    mapping = {
        "strong buy": "STRONG BUY",
        "strongly buy": "STRONG BUY",
        "buy": "BUY",
        "hold": "HOLD",
        "sell": "SELL",
        "strong sell": "STRONG SELL",
        "strongly sell": "STRONG SELL",
    }
    for k, out in mapping.items():
        if k in v:
            return out
    return v.upper()


def resolve_company_query(symbol: str, exchange_hint: str = "NSE") -> str:
    """
    Build a robust Bing query string. Prefer company name if yfinance available.
    exchange_hint helps disambiguate (e.g., NSE/BSE/India).
    """
    sym = symbol.strip().upper()

    # Prefer a company name (best-effort)
    name = None
    if yf is not None:
        try:
            info = yf.Ticker(f"{sym}.NS").info or {}
            name = info.get("shortName") or info.get("longName")
        except Exception:
            name = None

    base = name or sym
    # Add mild disambiguation keywords; avoid over-specifying.
    return f"{base} share price {exchange_hint}".strip()


def build_entitydetails_url(query: str) -> str:
    params = {
        "q": query,
        "wt": "FinanceGenericL3TabModule",
        "ocid": "ansMSNMoney11",
    }
    return "https://www.bing.com/entitydetails?" + urllib.parse.urlencode(params)


def extract_rating_from_text(text: str) -> Optional[str]:
    if not text:
        return None
    t = re.sub(r"\s+", " ", text)

    # Prefer rating near analyst label
    near_label = re.search(
        rf"(Analyst\s+(recommendation|rating|consensus)[^A-Za-z]{{0,100}}){RATING_WORDS}",
        t,
        flags=re.IGNORECASE,
    )
    if near_label:
        return normalize_rating(near_label.group(3))

    # Some UIs show "Recommendation" without "Analyst"
    near_rec = re.search(
        rf"(Recommendation[^A-Za-z]{{0,100}}){RATING_WORDS}",
        t,
        flags=re.IGNORECASE,
    )
    if near_rec:
        return normalize_rating(near_rec.group(2))

    # Fallback: first rating token in the page
    fallback = re.search(rf"\b{RATING_WORDS}\b", t, flags=re.IGNORECASE)
    if fallback:
        return normalize_rating(fallback.group(1))

    return None


@dataclass
class BingResult:
    symbol: str
    query: str
    url: str
    rating: Optional[str]
    method: str
    error: Optional[str] = None


class BingAnalystRecommender:
    """
    Reusable Playwright session to query multiple symbols efficiently.
    """

    def __init__(self, headless: bool = True, timeout_ms: int = 20000):
        self.headless = headless
        self.timeout_ms = timeout_ms
        self._p = None
        self._browser = None
        self._context = None
        self._page = None

    def __enter__(self):
        self._p = sync_playwright().start()
        self._browser = self._p.chromium.launch(headless=self.headless)
        self._context = self._browser.new_context(
            locale="en-US",
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        self._page = self._context.new_page()
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if self._context:
                self._context.close()
        finally:
            if self._browser:
                self._browser.close()
            if self._p:
                self._p.stop()

    def get_rating(self, query: str) -> Tuple[Optional[str], str]:
        """
        Returns (rating, method). method indicates which extraction path succeeded.
        """
        assert self._page is not None
        url = build_entitydetails_url(query)

        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)

            # Let JS render the module; some pages never truly go idle.
            try:
                self._page.wait_for_load_state("networkidle", timeout=self.timeout_ms)
            except PlaywrightTimeoutError:
                pass

            # 1) DOM-based attempt: locate "Analyst recommendation" label and read nearby text
            try:
                label = self._page.locator("text=/Analyst\\s+(recommendation|rating|consensus)/i").first
                if label.count() > 0:
                    # Parent container often includes the value
                    container_text = label.locator("xpath=..").inner_text(timeout=3000)
                    r = extract_rating_from_text(container_text)
                    if r:
                        return r, "dom:label-parent"
            except Exception:
                pass

            # 2) Visible body text
            try:
                body_text = self._page.inner_text("body", timeout=5000)
                r = extract_rating_from_text(body_text)
                if r:
                    return r, "dom:body-text"
            except Exception:
                body_text = ""

            # 3) Full HTML fallback (sometimes values appear in embedded JSON)
            try:
                html = self._page.content()
                r = extract_rating_from_text(html)
                if r:
                    return r, "html:fallback"
            except Exception:
                pass

            return None, "none"
        except Exception as e:
            return None, f"error:{type(e).__name__}"


def load_symbols_from_csv(path: str, symbol_col: str) -> List[str]:
    df = pd.read_csv(path)
    if symbol_col not in df.columns:
        raise ValueError(f"symbol_col '{symbol_col}' not found in CSV columns: {list(df.columns)}")
    syms = (
        df[symbol_col]
        .astype(str)
        .str.strip()
        .str.upper()
        .replace({"": pd.NA})
        .dropna()
        .unique()
        .tolist()
    )
    return syms


def main():
    ap = argparse.ArgumentParser(description="Stage 3: Bing analyst recommendation filter (STRONG BUY) using Playwright.")
    ap.add_argument("--in_csv", default="outputs/ISSSE_signals_ledger.csv", help="Input CSV with candidate tickers.")
    ap.add_argument("--symbol_col", default="Ticker", help="Column name that contains the ticker symbol.")
    ap.add_argument("--out_csv", default="outputs/broker_consensus_STRONG_BUY.csv", help="Output CSV (filtered).")
    ap.add_argument("--out_all_csv", default="outputs/broker_consensus_ALL.csv", help="Output CSV (all with ratings).")
    ap.add_argument("--exchange_hint", default="NSE", help="Hint keyword for query disambiguation (e.g., NSE/BSE/India).")
    ap.add_argument("--headless", action="store_true", help="Run Chromium headless (default true).")
    ap.add_argument("--no_headless", action="store_true", help="Run Chromium with UI (debug).")
    ap.add_argument("--sleep", type=float, default=0.2, help="Sleep seconds between queries (politeness).")
    ap.add_argument("--timeout_ms", type=int, default=20000, help="Per-navigation timeout in ms.")
    ap.add_argument("--keep_only_strong_buy", action="store_true", help="If set, output only STRONG BUY in out_csv.")
    args = ap.parse_args()

    headless = True
    if args.no_headless:
        headless = False
    elif args.headless:
        headless = True

    symbols = load_symbols_from_csv(args.in_csv, args.symbol_col)
    if not symbols:
        print("No symbols found. Check your --in_csv and --symbol_col.", file=sys.stderr)
        sys.exit(2)

    rows_all: List[Dict[str, str]] = []
    rows_sb: List[Dict[str, str]] = []

    print(f"Loaded {len(symbols)} symbols from {args.in_csv} (col: {args.symbol_col})")
    print("Launching Playwright Chromium...")

    with BingAnalystRecommender(headless=headless, timeout_ms=args.timeout_ms) as bing:
        for i, sym in enumerate(symbols, start=1):
            query = resolve_company_query(sym, exchange_hint=args.exchange_hint)
            url = build_entitydetails_url(query)

            rating, method = bing.get_rating(query)
            rating_norm = normalize_rating(rating) if rating else None
            rating_norm = rating_norm or "UNKNOWN"

            print(f"[{i:>3}/{len(symbols)}] {sym}: {rating_norm} ({method})")

            row = {
                "symbol": sym,
                "query": query,
                "bing_url": url,
                "analyst_recommendation": rating_norm,
                "extract_method": method,
            }
            rows_all.append(row)

            if rating_norm == "STRONG BUY":
                rows_sb.append(row)

            if args.sleep > 0:
                time.sleep(args.sleep)

    # Write all results
    pd.DataFrame(rows_all).to_csv(args.out_all_csv, index=False)

    # Write filtered results
    filtered = rows_sb if args.keep_only_strong_buy else rows_all
    pd.DataFrame(filtered).to_csv(args.out_csv, index=False)

    print("\nDone.")
    print(f"All ratings: {args.out_all_csv}")
    if args.keep_only_strong_buy:
        print(f"STRONG BUY only: {args.out_csv} (count={len(rows_sb)})")
    else:
        print(f"Ratings output (same as all): {args.out_csv}")


if __name__ == "__main__":
    main()
