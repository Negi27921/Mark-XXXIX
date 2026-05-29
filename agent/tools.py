"""Financial tools — call the One Piece API."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx
from langchain_core.tools import tool

from settings import get_settings

log = logging.getLogger(__name__)
_settings = get_settings()
_BASE = _settings.one_piece_api_url.rstrip("/")
_TIMEOUT = 8.0


async def _get(path: str, params: dict | None = None) -> dict | list:
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as c:
            r = await c.get(f"{_BASE}{path}", params=params or {})
            r.raise_for_status()
            return r.json()
    except Exception as e:
        log.warning("Tool fetch failed %s: %s", path, e)
        return {}


# ── Market tools ──────────────────────────────────────────────────────────────

@tool
async def get_market_overview() -> str:
    """Get live Indian market overview: Nifty50, BankNifty, NiftyIT, Sensex, top movers, and today's FII/DII flows."""
    indices, fii_dii, movers = await asyncio.gather(
        _get("/api/market/indices"),
        _get("/api/market/fii-dii/today"),
        _get("/api/market/movers", {"limit": 5}),
    )

    parts: list[str] = []

    if isinstance(indices, list):
        for idx in indices[:4]:
            name = idx.get("name", "")
            price = idx.get("price", 0)
            chg = idx.get("change_pct", 0)
            sign = "+" if chg >= 0 else ""
            parts.append(f"{name}: {price:,.2f} ({sign}{chg:.2f}%)")

    if isinstance(fii_dii, dict) and fii_dii:
        fii = fii_dii.get("fii_net_cr", 0) or 0
        dii = fii_dii.get("dii_net_cr", 0) or 0
        parts.append(
            f"FII: {'bought' if fii >= 0 else 'sold'} ₹{abs(fii):,.0f} Cr, "
            f"DII: {'bought' if dii >= 0 else 'sold'} ₹{abs(dii):,.0f} Cr"
        )

    if isinstance(movers, dict):
        gainers = movers.get("gainers", [])[:3]
        if gainers:
            g_str = ", ".join(
                f"{g.get('ticker','')} +{g.get('change_pct',0):.1f}%" for g in gainers
            )
            parts.append(f"Top gainers: {g_str}")

    return " | ".join(parts) if parts else "Market data temporarily unavailable."


@tool
async def get_stock_quote(ticker: str) -> str:
    """Get live price and basic info for a specific NSE stock ticker (e.g. RELIANCE, HDFCBANK, INFY)."""
    ticker = ticker.upper().replace(".NS", "").replace(".BO", "")
    data = await _get("/api/market/quote", {"tickers": ticker})
    if isinstance(data, list) and data:
        q = data[0]
    elif isinstance(data, dict) and data:
        q = data
    else:
        return f"No quote data found for {ticker}."

    price = q.get("price") or q.get("ltp") or 0
    chg = q.get("change_pct") or q.get("change") or 0
    high = q.get("day_high") or q.get("high") or 0
    low = q.get("day_low") or q.get("low") or 0
    sign = "+" if chg >= 0 else ""
    return (
        f"{ticker} is trading at ₹{price:,.2f} ({sign}{chg:.2f}% today). "
        f"Day range: ₹{low:,.2f} – ₹{high:,.2f}."
    )


@tool
async def get_fii_dii_flows(days: int = 7) -> str:
    """Get FII and DII institutional flow history for the last N days (default 7)."""
    data = await _get("/api/market/fii-dii")
    if not isinstance(data, list) or not data:
        return "FII/DII flow data unavailable."

    recent = data[-min(days, len(data)):]
    fii_net = sum(d.get("fii_net_cr", 0) or 0 for d in recent)
    dii_net = sum(d.get("dii_net_cr", 0) or 0 for d in recent)
    trend = "bullish (net buying)" if fii_net > 0 else "bearish (net selling)"

    return (
        f"Over the last {len(recent)} sessions: FII net ₹{fii_net:,.0f} Cr ({trend}), "
        f"DII net ₹{dii_net:,.0f} Cr. "
        f"{'DII are absorbing FII selling.' if fii_net < 0 < dii_net else ''}"
    )


@tool
async def get_sector_performance() -> str:
    """Get today's NSE sector performance — which sectors are leading and lagging."""
    data = await _get("/api/market/sectors")
    if not isinstance(data, list) or not data:
        return "Sector data unavailable."

    sorted_s = sorted(data, key=lambda x: x.get("change_pct", 0), reverse=True)
    top = sorted_s[:3]
    bot = sorted_s[-3:]

    t_str = ", ".join(f"{s.get('name','')} +{s.get('change_pct',0):.1f}%" for s in top)
    b_str = ", ".join(f"{s.get('name','')} {s.get('change_pct',0):.1f}%" for s in bot)
    return f"Leading: {t_str}. Lagging: {b_str}."


# ── Screener tools ────────────────────────────────────────────────────────────

@tool
async def screen_stocks(strategy: str = "multibagger", min_confidence: int = 70) -> str:
    """
    Run the stock screener and return top picks.
    strategy: vcp | ipo_base | rocket_base | breakout | rsi_reversal | golden_cross | multibagger
    min_confidence: 0-100 (default 70)
    """
    data = await _get(
        "/api/screener/results",
        {"strategy": strategy, "universe": "nifty500", "min_confidence": min_confidence},
    )
    results = data.get("results", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])

    if not results:
        return f"No {strategy} signals above {min_confidence}% confidence right now. Cache may still be warming."

    top = results[:5]
    picks = []
    for r in top:
        ticker = r.get("ticker", "")
        conf = r.get("confidence", 0)
        price = r.get("ltp") or r.get("price") or 0
        picks.append(f"{ticker} (₹{price:,.0f}, {conf}% confidence)")

    return (
        f"Top {len(top)} {strategy.replace('_', ' ').title()} signals: "
        + ", ".join(picks)
        + f". All above {min_confidence}% confidence."
    )


# ── Portfolio tools ───────────────────────────────────────────────────────────

@tool
async def get_portfolio_status() -> str:
    """Get current paper trading portfolio: open positions, P&L, and equity curve."""
    summary, positions = await asyncio.gather(
        _get("/api/portfolio/summary"),
        _get("/api/portfolio/paper-positions"),
    )

    parts: list[str] = []

    if isinstance(summary, dict) and summary:
        nav = summary.get("nav") or summary.get("total_value") or 0
        pnl = summary.get("total_pnl") or summary.get("pnl") or 0
        pnl_pct = summary.get("total_pnl_pct") or summary.get("pnl_pct") or 0
        sign = "+" if pnl >= 0 else ""
        parts.append(f"Portfolio NAV ₹{nav:,.0f} ({sign}₹{pnl:,.0f}, {sign}{pnl_pct:.1f}%)")

    open_trades = []
    if isinstance(positions, list):
        open_trades = [p for p in positions if p.get("status") == "open"]
    elif isinstance(positions, dict):
        open_trades = positions.get("positions", [])

    parts.append(f"{len(open_trades)} open paper trades")

    if open_trades[:3]:
        best = sorted(open_trades, key=lambda x: x.get("pnl_pct", 0), reverse=True)[:2]
        b_str = ", ".join(
            f"{t.get('ticker','')} {'+' if (t.get('pnl_pct') or 0) >= 0 else ''}{t.get('pnl_pct', 0):.1f}%"
            for t in best
        )
        parts.append(f"Best performers: {b_str}")

    return ". ".join(parts) + "." if parts else "Portfolio data unavailable."


@tool
async def get_pnl_summary() -> str:
    """Get P&L statistics: win rate, average gain/loss, recent trade performance."""
    data = await _get("/api/portfolio/pnl-stats")
    if not isinstance(data, dict) or not data:
        return "P&L statistics unavailable."

    win_rate = data.get("win_rate") or data.get("win_rate_pct") or 0
    avg_gain = data.get("avg_gain_pct") or 0
    avg_loss = data.get("avg_loss_pct") or 0
    total = data.get("total_trades") or 0

    return (
        f"Paper trading stats: {total} trades, {win_rate:.0f}% win rate. "
        f"Average gain +{avg_gain:.1f}%, average loss {avg_loss:.1f}%."
    )


# ── Risk tools ────────────────────────────────────────────────────────────────

@tool
async def get_risk_status() -> str:
    """Get portfolio risk metrics: drawdown, Sharpe ratio, VaR, kill switch status."""
    data = await _get("/api/risk/metrics")
    if not isinstance(data, dict) or not data:
        return "Risk metrics unavailable."

    drawdown = data.get("max_drawdown") or data.get("current_drawdown") or 0
    sharpe = data.get("sharpe_ratio") or data.get("sharpe") or 0
    daily_loss = data.get("daily_loss_pct") or data.get("daily_pnl_pct") or 0
    kill_switch = data.get("kill_switch_active") or data.get("kill_switch") or False

    status = "KILL SWITCH ACTIVE" if kill_switch else "All clear"
    return (
        f"Risk status: {status}. "
        f"Current drawdown {drawdown:.1f}%, daily P&L {daily_loss:+.1f}%, "
        f"Sharpe ratio {sharpe:.2f}."
    )


# ── Earnings tools ────────────────────────────────────────────────────────────

@tool
async def get_latest_earnings(rating: str = "") -> str:
    """
    Get latest quarterly earnings results with ratings.
    rating filter: Excellent | Great | Good | Ok | Weak (empty = all)
    """
    params: dict[str, Any] = {"limit": 10}
    if rating:
        params["rating"] = rating

    data = await _get("/api/earnings/results", params)
    results = data.get("results", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])

    if not results:
        return f"No recent earnings results{' rated ' + rating if rating else ''}."

    top = results[:4]
    items = []
    for r in top:
        ticker = r.get("ticker", "")
        co = r.get("company", ticker)
        rat = r.get("pulse_rating", "")
        pat_chg = r.get("pat_yoy_pct")
        chg_str = f" PAT {'+' if (pat_chg or 0) >= 0 else ''}{pat_chg:.0f}% YoY" if pat_chg else ""
        items.append(f"{co} ({rat}{chg_str})")

    return "Recent earnings: " + "; ".join(items) + "."


# ── All tools list ─────────────────────────────────────────────────────────────

ALL_TOOLS = [
    get_market_overview,
    get_stock_quote,
    get_fii_dii_flows,
    get_sector_performance,
    screen_stocks,
    get_portfolio_status,
    get_pnl_summary,
    get_risk_status,
    get_latest_earnings,
]
