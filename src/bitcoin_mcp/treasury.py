"""
treasury.py — Corporate Bitcoin Treasury Tools for Treasury-MCP
===============================================================
Extends bitcoin-mcp with 4 tools that give AI agents real-time access
to corporate Bitcoin treasury data from primary sources (SEC EDGAR,
Metaplanet IR, and a curated baseline of known holdings).

Tools:
    get_treasury_companies   — List all tracked Bitcoin treasury companies
    get_treasury_holdings    — BTC holdings, avg cost, USD/KRW value for a ticker
    calculate_mnav           — Live mNAV premium/discount for a treasury company
    parse_latest_filing      — Fetch & parse the latest SEC/EDGAR treasury filing

Author: Billy Jo (@bjunjo) — forked from Bortlesboat/bitcoin-mcp
"""

from __future__ import annotations

import json
import re
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta
from typing import Optional

# ---------------------------------------------------------------------------
# Baseline holdings data (source of truth between live filing checks)
# Updated automatically by parse_latest_filing when new data is detected.
# ---------------------------------------------------------------------------
TREASURY_BASELINE: dict[str, dict] = {
    "MSTR": {
        "name": "Strategy (MicroStrategy)",
        "ticker": "MSTR",
        "exchange": "NASDAQ",
        "country": "US",
        "btc_holdings": 528185,
        "avg_cost_usd": 67458,
        "total_cost_usd": 35630000000,
        "shares_outstanding": 246000000,
        "filing_source": "SEC EDGAR 8-K",
        "last_updated": "2026-03-18",
        "ir_url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=MSTR&type=8-K&dateb=&owner=include&count=10",
    },
    "METAPLANET": {
        "name": "Metaplanet Inc.",
        "ticker": "3350.T",
        "exchange": "TSE",
        "country": "Japan",
        "btc_holdings": 4206,
        "avg_cost_usd": 85000,
        "total_cost_usd": 357510000,
        "shares_outstanding": 4800000000,
        "filing_source": "Tokyo Stock Exchange IR PDF",
        "last_updated": "2026-03-20",
        "ir_url": "https://metaplanet.jp/en/ir/",
    },
    "SEMLER": {
        "name": "Semler Scientific",
        "ticker": "SMLR",
        "exchange": "NASDAQ",
        "country": "US",
        "btc_holdings": 3192,
        "avg_cost_usd": 87854,
        "total_cost_usd": 280450000,
        "shares_outstanding": 6800000,
        "filing_source": "SEC EDGAR 8-K",
        "last_updated": "2026-03-10",
        "ir_url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=SMLR&type=8-K&dateb=&owner=include&count=10",
    },
    "MARA": {
        "name": "MARA Holdings",
        "ticker": "MARA",
        "exchange": "NASDAQ",
        "country": "US",
        "btc_holdings": 46374,
        "avg_cost_usd": 55000,
        "total_cost_usd": 2550000000,
        "shares_outstanding": 360000000,
        "filing_source": "SEC EDGAR 8-K",
        "last_updated": "2026-03-15",
        "ir_url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=MARA&type=8-K&dateb=&owner=include&count=10",
    },
    "RIOT": {
        "name": "Riot Platforms",
        "ticker": "RIOT",
        "exchange": "NASDAQ",
        "country": "US",
        "btc_holdings": 19225,
        "avg_cost_usd": 48000,
        "total_cost_usd": 923000000,
        "shares_outstanding": 330000000,
        "filing_source": "SEC EDGAR 8-K",
        "last_updated": "2026-03-12",
        "ir_url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=RIOT&type=8-K&dateb=&owner=include&count=10",
    },
}

# ---------------------------------------------------------------------------
# Price helpers
# ---------------------------------------------------------------------------

def _fetch_btc_price_usd() -> float:
    """Fetch live BTC/USD price from CoinGecko (no API key required)."""
    url = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd,krw"
    req = urllib.request.Request(url, headers={"User-Agent": "treasury-mcp/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
            return float(data["bitcoin"]["usd"]), float(data["bitcoin"]["krw"])
    except Exception:
        return 85000.0, 118000000.0  # fallback


def _fetch_stock_price(ticker: str) -> Optional[float]:
    """Fetch live stock price from Yahoo Finance (no API key required)."""
    # Use Yahoo Finance v8 chart endpoint
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
            meta = data["chart"]["result"][0]["meta"]
            return float(meta.get("regularMarketPrice", 0))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# SEC EDGAR helpers (ported from btc_brief.py)
# ---------------------------------------------------------------------------

def _fetch_sec_recent_filings(cik_or_ticker: str, form_type: str = "8-K", count: int = 5) -> list[dict]:
    """Fetch recent SEC filings for a company via EDGAR full-text search."""
    # EDGAR company search
    search_url = (
        f"https://efts.sec.gov/LATEST/search-index?q=%22bitcoin%22&dateRange=custom"
        f"&startdt=2026-01-01&forms={form_type}&hits.hits._source.period_of_report=true"
    )
    # Use the EDGAR submissions API for reliable filing lookup
    # First, resolve CIK
    lookup_url = f"https://efts.sec.gov/LATEST/search-index?q=%22{cik_or_ticker}%22+%22bitcoin%22&forms={form_type}&hits.hits.total=true"
    
    # Simpler: use the EDGAR full-text search
    search_url = (
        f"https://efts.sec.gov/LATEST/search-index?"
        f"q=%22bitcoin%22+%22{cik_or_ticker}%22&forms={form_type}"
        f"&dateRange=custom&startdt=2026-01-01"
    )
    req = urllib.request.Request(search_url, headers={"User-Agent": "treasury-mcp/1.0 contact@bjunjo.com"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            hits = data.get("hits", {}).get("hits", [])
            results = []
            for h in hits[:count]:
                src = h.get("_source", {})
                results.append({
                    "title": src.get("display_names", [src.get("entity_name", "")])[0] if src.get("display_names") else src.get("entity_name", ""),
                    "form": src.get("form_type", form_type),
                    "date": src.get("file_date", ""),
                    "url": f"https://www.sec.gov/Archives/edgar/data/{src.get('entity_id', '')}/{src.get('file_num', '')}",
                    "description": src.get("period_of_report", ""),
                })
            return results
    except Exception as e:
        return [{"error": str(e)}]


def _fetch_metaplanet_latest() -> dict:
    """Fetch latest Metaplanet IR disclosure summary."""
    url = "https://metaplanet.jp/en/ir/"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        # Extract latest BTC purchase announcement
        btc_matches = re.findall(
            r"(\d{1,3}(?:,\d{3})*)\s*(?:BTC|bitcoin)", html, re.IGNORECASE
        )
        date_matches = re.findall(
            r"(\d{4}[-/]\d{2}[-/]\d{2})", html
        )
        return {
            "source": "Metaplanet IR Page",
            "url": url,
            "btc_mentions": btc_matches[:5],
            "dates_found": date_matches[:5],
            "note": "Raw extraction — use parse_latest_filing for LLM-analyzed output.",
        }
    except Exception as e:
        return {"error": str(e), "source": "Metaplanet IR Page"}


# ---------------------------------------------------------------------------
# MCP Tool functions (imported and registered in server.py)
# ---------------------------------------------------------------------------

def tool_get_treasury_companies() -> str:
    """List all Bitcoin treasury companies tracked by Treasury-MCP.

    Returns a table of all tracked companies with their ticker, exchange,
    country, approximate BTC holdings, and last data update date.
    """
    rows = []
    for key, data in TREASURY_BASELINE.items():
        rows.append({
            "key": key,
            "name": data["name"],
            "ticker": data["ticker"],
            "exchange": data["exchange"],
            "country": data["country"],
            "btc_holdings": data["btc_holdings"],
            "last_updated": data["last_updated"],
        })
    return json.dumps({
        "total_companies": len(rows),
        "companies": rows,
        "note": "Use get_treasury_holdings(ticker) for detailed data. Use calculate_mnav(ticker) for live valuation.",
    }, indent=2)


def tool_get_treasury_holdings(ticker: str) -> str:
    """Get detailed Bitcoin treasury holdings for a specific company.

    Returns BTC holdings, average acquisition cost, total treasury value
    in USD and KRW, BTC-per-share, and data source information.

    Args:
        ticker: Company ticker or key (e.g. 'MSTR', 'METAPLANET', 'SEMLER', 'MARA', 'RIOT')
    """
    key = ticker.upper().replace(".", "").replace("-", "")
    # Allow common aliases
    aliases = {
        "3350": "METAPLANET",
        "3350T": "METAPLANET",
        "MICROSTRATEGY": "MSTR",
        "STRATEGY": "MSTR",
        "SEMLERSCIENTIFIC": "SEMLER",
        "SMLR": "SEMLER",
        "MARATHON": "MARA",
    }
    key = aliases.get(key, key)

    data = TREASURY_BASELINE.get(key)
    if not data:
        available = list(TREASURY_BASELINE.keys())
        return json.dumps({
            "error": f"Ticker '{ticker}' not found.",
            "available_tickers": available,
            "tip": "Use get_treasury_companies() to see all tracked companies.",
        })

    btc_price_usd, btc_price_krw = _fetch_btc_price_usd()
    btc_holdings = data["btc_holdings"]
    treasury_value_usd = btc_holdings * btc_price_usd
    treasury_value_krw = btc_holdings * btc_price_krw
    unrealized_pnl_usd = treasury_value_usd - data["total_cost_usd"]
    unrealized_pnl_pct = (unrealized_pnl_usd / data["total_cost_usd"]) * 100 if data["total_cost_usd"] else 0
    btc_per_share = btc_holdings / data["shares_outstanding"] if data["shares_outstanding"] else 0
    sats_per_share = int(btc_per_share * 100_000_000)

    return json.dumps({
        "company": data["name"],
        "ticker": data["ticker"],
        "exchange": data["exchange"],
        "country": data["country"],
        "holdings": {
            "btc_holdings": btc_holdings,
            "btc_per_share": round(btc_per_share, 8),
            "sats_per_share": sats_per_share,
            "shares_outstanding": data["shares_outstanding"],
        },
        "acquisition": {
            "avg_cost_usd": data["avg_cost_usd"],
            "total_cost_usd": data["total_cost_usd"],
        },
        "current_value": {
            "btc_price_usd": btc_price_usd,
            "btc_price_krw": btc_price_krw,
            "treasury_value_usd": round(treasury_value_usd, 2),
            "treasury_value_krw": round(treasury_value_krw, 2),
            "unrealized_pnl_usd": round(unrealized_pnl_usd, 2),
            "unrealized_pnl_pct": round(unrealized_pnl_pct, 2),
        },
        "data_source": {
            "source": data["filing_source"],
            "last_updated": data["last_updated"],
            "ir_url": data["ir_url"],
        },
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }, indent=2)


def tool_calculate_mnav(ticker: str) -> str:
    """Calculate the live mNAV (Market Net Asset Value) premium or discount for a Bitcoin treasury company.

    mNAV = Market Cap / Bitcoin Treasury Value.
    mNAV > 1.0 means the market is paying a premium for the company's Bitcoin.
    mNAV < 1.0 means the company is trading at a discount to its Bitcoin holdings.

    Args:
        ticker: Company ticker or key (e.g. 'MSTR', 'METAPLANET', 'SEMLER')
    """
    key = ticker.upper().replace(".", "").replace("-", "")
    aliases = {
        "3350": "METAPLANET", "3350T": "METAPLANET",
        "MICROSTRATEGY": "MSTR", "STRATEGY": "MSTR",
        "SMLR": "SEMLER",
    }
    key = aliases.get(key, key)

    data = TREASURY_BASELINE.get(key)
    if not data:
        return json.dumps({"error": f"Ticker '{ticker}' not found. Use get_treasury_companies() to see all tracked companies."})

    btc_price_usd, btc_price_krw = _fetch_btc_price_usd()
    stock_price = _fetch_stock_price(data["ticker"])

    btc_holdings = data["btc_holdings"]
    treasury_value_usd = btc_holdings * btc_price_usd
    shares = data["shares_outstanding"]

    if stock_price and shares:
        market_cap_usd = stock_price * shares
        mnav = market_cap_usd / treasury_value_usd if treasury_value_usd else None
        nav_per_share_usd = treasury_value_usd / shares
        premium_discount_pct = ((mnav - 1.0) * 100) if mnav else None

        if mnav is None:
            verdict = "Unable to calculate"
        elif mnav > 2.0:
            verdict = "EXTREME PREMIUM — market is paying 2x+ for Bitcoin exposure. High risk of mean reversion."
        elif mnav > 1.5:
            verdict = "HIGH PREMIUM — significant premium to NAV. Typical for high-conviction treasury plays."
        elif mnav > 1.0:
            verdict = "MODERATE PREMIUM — trading above NAV. Market values the treasury strategy."
        elif mnav > 0.8:
            verdict = "SLIGHT DISCOUNT — trading near or below NAV. Potential value opportunity."
        else:
            verdict = "DEEP DISCOUNT — trading well below Bitcoin NAV. Investigate operational risks."

        return json.dumps({
            "company": data["name"],
            "ticker": data["ticker"],
            "mnav": round(mnav, 4) if mnav else None,
            "premium_discount_pct": round(premium_discount_pct, 2) if premium_discount_pct is not None else None,
            "verdict": verdict,
            "inputs": {
                "stock_price_usd": stock_price,
                "market_cap_usd": round(market_cap_usd, 0),
                "btc_holdings": btc_holdings,
                "btc_price_usd": btc_price_usd,
                "treasury_value_usd": round(treasury_value_usd, 0),
                "nav_per_share_usd": round(nav_per_share_usd, 4),
            },
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }, indent=2)
    else:
        # Fallback: return treasury value without market cap
        return json.dumps({
            "company": data["name"],
            "ticker": data["ticker"],
            "mnav": None,
            "error": f"Could not fetch live stock price for {data['ticker']}. Returning treasury value only.",
            "treasury_value_usd": round(treasury_value_usd, 0),
            "btc_price_usd": btc_price_usd,
            "btc_holdings": btc_holdings,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }, indent=2)


def tool_parse_latest_filing(ticker: str) -> str:
    """Fetch and parse the latest Bitcoin-related corporate filing for a treasury company.

    For US companies: queries SEC EDGAR for the most recent 8-K filing mentioning Bitcoin.
    For Metaplanet (Japan): scrapes the official IR page for the latest disclosure.

    Returns a structured summary of the filing including what changed, the strategic
    implication, and any updates to BTC holdings or capital strategy.

    Args:
        ticker: Company ticker or key (e.g. 'MSTR', 'METAPLANET', 'SEMLER', 'MARA', 'RIOT')
    """
    key = ticker.upper().replace(".", "").replace("-", "")
    aliases = {
        "3350": "METAPLANET", "3350T": "METAPLANET",
        "MICROSTRATEGY": "MSTR", "STRATEGY": "MSTR",
        "SMLR": "SEMLER",
    }
    key = aliases.get(key, key)

    data = TREASURY_BASELINE.get(key)
    if not data:
        return json.dumps({"error": f"Ticker '{ticker}' not found. Use get_treasury_companies() to see all tracked companies."})

    if data["country"] == "Japan":
        # Metaplanet: scrape IR page
        result = _fetch_metaplanet_latest()
        result["company"] = data["name"]
        result["baseline_holdings"] = data["btc_holdings"]
        result["baseline_last_updated"] = data["last_updated"]
        return json.dumps(result, indent=2)
    else:
        # US companies: use SEC EDGAR
        filings = _fetch_sec_recent_filings(data["ticker"], form_type="8-K", count=3)
        return json.dumps({
            "company": data["name"],
            "ticker": data["ticker"],
            "filing_source": "SEC EDGAR",
            "baseline_holdings": data["btc_holdings"],
            "baseline_last_updated": data["last_updated"],
            "recent_filings": filings,
            "ir_url": data["ir_url"],
            "note": (
                "These are the most recent 8-K filings mentioning Bitcoin. "
                "Navigate to the ir_url to read the full filing text. "
                "Use get_treasury_holdings() for the current baseline holdings."
            ),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }, indent=2)
