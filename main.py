#!/usr/bin/env python3
"""Stocks race bot: per-asset recovery entries with a trailing stop.

Four tokenized stocks (NVDAX, QQQX, SPYX, TSLAX) against USDC, long only,
$1,000 paper start, 1-minute bars. Each asset is traded on its own: buy when
its close crosses up through its 90-bar low times 1.015, sell the whole
position when its close falls 1.5% below the best close since entry. Entries
are small ($250 at most) because a full round trip here costs about 42 bps
in fee, slippage and price impact, so a trade has to catch a bigger move
than a BTC bot would need. Deterministic: no clock, no randomness, no
network, standard library only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

LOOKBACK_BARS = 90
RECOVERY_BPS = 120          # entry trigger: 90-bar low * (1 + 1.2%)
TRAIL_BPS = 200             # trailing stop: 2.0% below the best close since entry
ENTRY_NOTIONAL = 250_000_000   # $250 in quote units (1 USDC = 1,000,000 units)
MAX_ENTRIES_PER_ASSET = 3
MAX_OPEN_POSITIONS = 4
COOLDOWN_BARS = 30
ENTRY_CUTOFF = 1380         # scored bars: no entries after this one
FALLBACK_NOTIONAL = 5_000_000  # $5, bought if nothing traded by the cutoff
DEPTH_FLOOR = 500_000_000_000  # $500k of pool depth (raw USDC units), per hop
MAX_SLIPPAGE_BPS = 200
MIN_NOTIONAL = 1_000_000    # $1, the harness minimum
LOSS_STOP = -15_000_000     # -$15 of realised PnL on an asset: no more entries there

ASSETS = ("NVDAX", "QQQX", "SPYX", "TSLAX")

# Per-asset state, built fresh in on_hello.
TRACK = {}
# True once any buy of ours has filled.
HAS_TRADED = False


def _fresh_track():
    """One per-asset record: bar history, entry state and realised PnL."""
    return {
        "lows": [],          # each bar's low, raw price units
        "closes": [],        # each bar's close, raw price units
        "prev_close": None,  # the previous batch's close
        "best": None,        # best close since the current entry
        "entries": 0,        # buys sent on this asset this trial
        "cooldown_until": -1,  # scored bar before which no new entry
        "realised": 0,       # realised PnL on this asset, quote units
        "cost": 0,           # cost basis of the open lots, quote units
        "qty": 0,            # open lots, raw units
    }


def _note_fill(fill):
    """Fold one filled order into the asset's realised PnL and cost basis."""
    global HAS_TRADED
    symbol = fill["symbol"]
    record = TRACK[symbol]
    qty = int(fill["qty"])
    notional = int(fill["notional_quote_units"])
    fee = int(fill["fee_quote_units"])
    if fill["side"] == "buy":
        HAS_TRADED = True
        record["cost"] += notional + fee
        record["qty"] += qty
    else:
        if record["qty"] > 0:
            average = record["cost"] // record["qty"]
            sold_cost = average * qty
            record["realised"] += (notional - fee) - sold_cost
            record["cost"] -= sold_cost
            record["qty"] -= qty
            if record["qty"] <= 0:
                record["cost"] = 0
                record["qty"] = 0


def _trigger(symbol):
    """The recovery line: the 90-bar low times (1 + 1.5%), or None."""
    record = TRACK[symbol]
    if len(record["lows"]) < LOOKBACK_BARS:
        return None
    low = min(record["lows"][-LOOKBACK_BARS:])
    return low * (10000 + RECOVERY_BPS) // 10000


def _deep_enough(state, symbol):
    """True when the pool is deep enough to take an entry against."""
    depth = state.depth_at(symbol)
    if depth is None:
        return False
    return min(depth) >= DEPTH_FLOOR


def _entry_size(state, symbol):
    """How much an entry may spend: $250 at most, capped by cash and weight."""
    size = min(ENTRY_NOTIONAL, state.cash, state.weight_room(symbol))
    return size if size >= MIN_NOTIONAL else 0


def on_hello(state):
    for symbol in ASSETS:
        TRACK[symbol] = _fresh_track()


def on_batch(state, batch):
    for fill in batch.get("fills", []):
        if fill.get("status") == "filled":
            _note_fill(fill)
    for bar in batch.get("bars", []):
        record = TRACK[bar["symbol"]]
        record["lows"].append(int(bar["l"]))
        record["closes"].append(int(bar["c"]))
    if state.warming_up:
        return []
    scored = state.seq - state.warmup_bars
    orders = []
    for symbol in ASSETS:
        record = TRACK[symbol]
        close = state.close(symbol)
        if close is None:
            continue
        holding = state.positions.get(symbol)
        if holding is None:
            record["best"] = None
        elif record["best"] is None:
            record["best"] = close
        if holding is not None:
            if close > record["best"]:
                record["best"] = close
            if close * 10000 < record["best"] * (10000 - TRAIL_BPS):
                orders.append({
                    "side": "sell", "symbol": symbol, "qty": holding.qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                })
                record["best"] = None
                record["cooldown_until"] = scored + COOLDOWN_BARS
                continue
        if (
            scored <= ENTRY_CUTOFF
            and record["entries"] < MAX_ENTRIES_PER_ASSET
            and record["realised"] > LOSS_STOP
            and scored > record["cooldown_until"]
            and (holding is not None or len(state.positions) < MAX_OPEN_POSITIONS)
            and _deep_enough(state, symbol)
        ):
            trigger = _trigger(symbol)
            prev = record["prev_close"]
            if trigger is not None and prev is not None and prev <= trigger < close:
                size = _entry_size(state, symbol)
                if size > 0:
                    orders.append({
                        "side": "buy", "symbol": symbol,
                        "notional_quote_units": size,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    })
                    record["entries"] += 1
    if scored == ENTRY_CUTOFF and not HAS_TRADED and not any(
        o["side"] == "buy" for o in orders
    ):
        strongest = None
        best_ratio = 0
        for symbol in ASSETS:
            close = state.close(symbol)
            trigger = _trigger(symbol)
            if close is None or trigger is None or trigger <= 0:
                continue
            ratio = close * 10000 // trigger
            if ratio > best_ratio and _deep_enough(state, symbol):
                strongest = symbol
                best_ratio = ratio
        if strongest is not None and state.cash >= FALLBACK_NOTIONAL:
            orders.append({
                "side": "buy", "symbol": strongest,
                "notional_quote_units": FALLBACK_NOTIONAL,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
            TRACK[strongest]["entries"] += 1
    for symbol in ASSETS:
        close = state.close(symbol)
        if close is not None:
            TRACK[symbol]["prev_close"] = close
    return orders


makefun_bars.run(on_batch, on_hello=on_hello)
