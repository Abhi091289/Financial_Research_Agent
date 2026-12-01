"""Simple score built from the fetched data.

Fundamental 50 + Technical 30 + Sentiment 15 = 95 points.
A parameter with no data is skipped, and the total is scaled to 100 using only the points
that could be scored. Not included (kept simple): veto rules, entry gates, stop-loss and targets.

Re-score saved data while tuning the ladders:   python -m research.scoring TCS
"""
import json
import sys

from .util import normalize_symbol, save_json


def score_high(value, steps):
    """Higher is better. steps = [(minimum, points), ...], best first. A boundary value gets the better band."""
    for minimum, points in steps:
        if value >= minimum:
            return points
    return 0


def score_low(value, steps):
    """Lower is better. steps = [(maximum, points), ...], best first."""
    for maximum, points in steps:
        if value <= maximum:
            return points
    return 0


def decision_for(total: float, missing: int) -> str:
    if missing >= 3:
        return "INSUFFICIENT DATA"
    for minimum, label in ((75, "STRONG BUY"), (60, "BUY"), (45, "HOLD"), (30, "SELL")):
        if total >= minimum:
            return label
    return "STRONG SELL"


def compute_score(fund: dict, tech: dict, sent: dict, symbol: str = "") -> dict:
    rows = []

    def add(code, name, value, max_points, scorer, unit=""):
        """Score one parameter. No value -> points stay None (skipped)."""
        if value is None:
            rows.append({"code": code, "name": name, "value": "N/A", "points": None, "max": max_points})
        else:
            rows.append({"code": code, "name": name, "value": f"{value:.2f}{unit}",
                         "points": scorer(value), "max": max_points})

    income, ratios, valuation = fund["Income"], fund["Ratios"], fund["Valuation"]

    # ---------- FUNDAMENTAL (50)
    growth = income.get("Revenue Growth (YoY, info)")
    revenue_growth = growth * 100 if growth is not None else None

    eps_now, eps_before = income.get("Diluted EPS"), income.get("Diluted EPS same quarter last year")
    eps_growth = (eps_now / eps_before - 1) * 100 if eps_now is not None and eps_before and eps_before > 0 else None

    debt_to_equity = ratios.get("Debt to Equity")
    if fund["About"].get("sector") == "Financial Services":
        debt_to_equity = None            # banks and NBFCs borrow by design, so D/E is not a fair test

    roe = ratios.get("ROE (TTM)")
    roe = roe * 100 if roe is not None else None
    roce = ratios.get("ROCE (TTM)")
    roce = roce * 100 if roce is not None else None

    pe = valuation.get("trailingPE")
    pe = pe if pe and pe > 0 else None   # loss-making companies have no P/E

    def roe_points(value):
        points = score_high(value, [(25, 10), (20, 8), (15, 6), (10, 4), (0, 2)])
        if roce is not None and roce < 12:
            points = min(points, 4)      # low ROCE caps the ROE score
        return points

    growth_ladder = [(25, 10), (20, 8), (15, 6), (10, 4), (1, 2)]
    add("F1", "Revenue growth (YoY)", revenue_growth, 10, lambda v: score_high(v, growth_ladder), "%")
    add("F2", "EPS growth (YoY)", eps_growth, 10, lambda v: score_high(v, growth_ladder), "%")
    add("F3", "Debt to equity", debt_to_equity, 10, lambda v: score_low(v, [(0.3, 10), (0.5, 8), (1.0, 6), (1.5, 3), (2.0, 1)]), "x")
    add("F4", "ROE (TTM)", roe, 10, roe_points, "%")
    add("F5", "P/E (no peer data, absolute ladder)", pe, 10, lambda v: score_low(v, [(15, 10), (20, 8), (25, 6), (35, 4), (50, 2)]), "x")

    # ---------- TECHNICAL (30)
    rsi = tech.get("RSI 14")
    macd, signal = tech.get("MACD"), tech.get("MACD signal")
    macd_gap = macd - signal if macd is not None and signal is not None else None
    expanding = tech.get("Histogram expanding 2+ sessions")
    direction = tech.get("Price direction (20 days)")
    volume_ratio = tech.get("Volume vs 20 day avg (%)") if direction else None

    def rsi_points(v):
        if 45 <= v <= 60: return 10
        if 35 <= v < 45: return 8
        if 60 < v <= 65: return 7
        if 25 <= v < 35: return 5
        if 65 < v <= 70: return 4
        if 70 < v <= 80: return 2
        return 0

    def macd_points(gap):
        if gap > 0:                       # MACD above its signal line
            return 5 if expanding else 3
        return 0 if expanding else 1      # below the signal line

    def volume_points(v):
        if direction == "up":
            return 5 if v >= 150 else 3 if v >= 100 else 2
        if direction == "flat":
            return 2
        return 1 if v < 100 else 0        # falling price: heavy volume is the worst case

    add("T1", "Price vs 200 DMA", tech.get("% from 200 DMA"), 10, lambda v: score_high(v, [(10, 10), (5, 8), (0, 6), (-5, 3)]), "%")
    add("T2", "RSI (14)", rsi, 10, rsi_points)
    add("T3", "MACD minus signal", macd_gap, 5, macd_points)
    add("T4", "Volume vs 20-day average", volume_ratio, 5, volume_points, "%")

    # ---------- SENTIMENT (15) - analyst view only, a stand-in for promoter / FII / MF data
    analysts = sent.get("numberOfAnalystOpinions")
    enough_analysts = analysts is not None and analysts >= 5      # ignore thin coverage
    rating = sent.get("recommendationMean") if enough_analysts else None
    target, price = sent.get("targetMeanPrice"), tech.get("Close")
    upside = (target / price - 1) * 100 if enough_analysts and target and price else None

    add("S1", "Analyst rating (1 = strong buy, 5 = sell)", rating, 10, lambda v: score_low(v, [(1.5, 10), (2.0, 8), (2.5, 6), (3.0, 4), (4.0, 2)]))
    add("S2", "Upside to analyst target price", upside, 5, lambda v: score_high(v, [(20, 5), (10, 4), (0, 2)]), "%")

    # ---------- TOTALS
    blocks = {}
    for letter, label in (("F", "Fundamental"), ("T", "Technical"), ("S", "Sentiment")):
        scored = [r for r in rows if r["code"].startswith(letter) and r["points"] is not None]
        blocks[label] = {"earned": sum(r["points"] for r in scored), "possible": sum(r["max"] for r in scored)}

    earned = sum(b["earned"] for b in blocks.values())
    possible = sum(b["possible"] for b in blocks.values())
    total = earned / possible * 100 if possible else 0
    missing = [r["code"] for r in rows if r["points"] is None]

    return {"symbol": symbol, "total": round(total, 1), "earned": earned, "possible": possible,
            "decision": decision_for(total, len(missing)), "blocks": blocks,
            "parameters": rows, "skipped": missing}


def format_report(score: dict) -> str:
    lines = [f"SCORE FOR {score['symbol']}", "-" * 62]
    for r in score["parameters"]:
        points = "skipped" if r["points"] is None else f"{r['points']}/{r['max']}"
        lines.append(f"{r['code']}  {r['name']:<42} {r['value']:>10}   {points}")
    lines.append("-" * 62)
    for label, b in score["blocks"].items():
        lines.append(f"{label:<12} {b['earned']}/{b['possible']}")
    lines.append(f"TOTAL        {score['total']:.1f}/100   (scaled from {score['earned']}/{score['possible']} scorable points)")
    lines.append(f"DECISION     {score['decision']}")
    if score["skipped"]:
        lines.append("Skipped (no data): " + ", ".join(score["skipped"]))
    return "\n".join(lines)


def main():
    symbol = normalize_symbol(sys.argv[1] if len(sys.argv) > 1 else "TCS")

    def load(name):
        with open(f"output/{symbol}_{name}.json", encoding="utf-8") as f:
            return json.load(f)

    score = compute_score(load("fundamental"), load("technical"), load("sentiment"), symbol)
    print(format_report(score))
    save_json(f"output/{symbol}_score.json", score)
    print(f"\nSaved output/{symbol}_score.json")


if __name__ == "__main__":
    main()
