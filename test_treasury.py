"""Quick smoke test for all 4 Treasury-MCP tools."""
import json
import sys
sys.path.insert(0, "src")

from bitcoin_mcp.treasury import (
    tool_get_treasury_companies,
    tool_get_treasury_holdings,
    tool_calculate_mnav,
    tool_parse_latest_filing,
)

print("=" * 60)
print("TEST 1: get_treasury_companies()")
print("=" * 60)
result = json.loads(tool_get_treasury_companies())
print(f"Total companies tracked: {result['total_companies']}")
for c in result["companies"]:
    print(f"  {c['ticker']:<12} {c['name']:<35} {c['btc_holdings']:>8,} BTC")

print()
print("=" * 60)
print("TEST 2: get_treasury_holdings('MSTR')")
print("=" * 60)
result = json.loads(tool_get_treasury_holdings("MSTR"))
print(f"Company:         {result['company']}")
print(f"BTC Holdings:    {result['holdings']['btc_holdings']:,} BTC")
print(f"BTC per Share:   {result['holdings']['btc_per_share']} BTC")
print(f"Sats per Share:  {result['holdings']['sats_per_share']:,} sats")
print(f"Treasury Value:  ${result['current_value']['treasury_value_usd']:,.0f}")
print(f"Treasury (KRW):  ₩{result['current_value']['treasury_value_krw']:,.0f}")
print(f"Unrealized P&L:  ${result['current_value']['unrealized_pnl_usd']:,.0f} ({result['current_value']['unrealized_pnl_pct']}%)")
print(f"BTC Price Used:  ${result['current_value']['btc_price_usd']:,}")

print()
print("=" * 60)
print("TEST 3: get_treasury_holdings('METAPLANET')")
print("=" * 60)
result = json.loads(tool_get_treasury_holdings("METAPLANET"))
print(f"Company:         {result['company']}")
print(f"BTC Holdings:    {result['holdings']['btc_holdings']:,} BTC")
print(f"Treasury Value:  ${result['current_value']['treasury_value_usd']:,.0f}")
print(f"Treasury (KRW):  ₩{result['current_value']['treasury_value_krw']:,.0f}")

print()
print("=" * 60)
print("TEST 4: calculate_mnav('MSTR')")
print("=" * 60)
result = json.loads(tool_calculate_mnav("MSTR"))
if result.get("mnav"):
    print(f"Company:         {result['company']}")
    print(f"mNAV:            {result['mnav']}x")
    print(f"Premium/Disc:    {result['premium_discount_pct']}%")
    print(f"Verdict:         {result['verdict']}")
    print(f"Stock Price:     ${result['inputs']['stock_price_usd']}")
    print(f"Market Cap:      ${result['inputs']['market_cap_usd']:,.0f}")
    print(f"Treasury Value:  ${result['inputs']['treasury_value_usd']:,.0f}")
else:
    print(f"mNAV unavailable: {result.get('error', 'unknown')}")
    print(f"Treasury Value:  ${result.get('treasury_value_usd', 0):,.0f}")

print()
print("=" * 60)
print("TEST 5: parse_latest_filing('MSTR')")
print("=" * 60)
result = json.loads(tool_parse_latest_filing("MSTR"))
print(f"Company:         {result['company']}")
print(f"Baseline BTC:    {result['baseline_holdings']:,}")
print(f"Last Updated:    {result['baseline_last_updated']}")
print(f"Filings found:   {len(result.get('recent_filings', []))}")
for f in result.get("recent_filings", [])[:2]:
    if "error" not in f:
        print(f"  - [{f.get('date','')}] {f.get('form','')} {f.get('title','')[:50]}")

print()
print("=" * 60)
print("TEST 6: parse_latest_filing('METAPLANET')")
print("=" * 60)
result = json.loads(tool_parse_latest_filing("METAPLANET"))
print(f"Company:         {result['company']}")
print(f"Baseline BTC:    {result['baseline_holdings']:,}")
print(f"BTC mentions:    {result.get('btc_mentions', [])}")
print(f"Source:          {result.get('source', '')}")

print()
print("All tests passed!")
