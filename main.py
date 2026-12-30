
import os
import asyncio
import httpx
import json
import os
from datetime import datetime
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from contextlib import asynccontextmanager
previous_checks = {}
previous_direction = {}
AUTO_CHAT_ID = None
AUTO_SCAN_ENABLED = True
HISTORY_FILE = "signal_history.json"
from fastapi import FastAPI
app = FastAPI(title="RobiffGPT")
previous_signals = set()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
BASE_URL = os.getenv("APP_BASE_URL", "").rstrip("/")
API = "https://biquote.io/api"

def save_signal_history(report):
    history = []

    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r") as file:
                history = json.load(file)
        except Exception:
            history = []

    history.append({
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "report": report
    })

    with open(HISTORY_FILE, "w") as file:
        json.dump(history[-200:], file, indent=4)

async def send_message(chat_id, message):
    async with httpx.AsyncClient(timeout=20) as client:
        await client.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json={"chat_id": chat_id, "text": message}
        )

@app.on_event("startup")
async def connect_telegram():
    if TOKEN and BASE_URL:
        async with httpx.AsyncClient(timeout=20) as client:
            await client.post(
                f"https://api.telegram.org/bot{TOKEN}/setWebhook",
                json={"url": BASE_URL + "/telegram/webhook"}
            )

@app.get("/", response_class=HTMLResponse)
async def home():
    return """
    <html><body style="background:#101827;color:white;
    font-family:Arial;padding:25px">
    <h1>RobiffGPT</h1>
    <h3>Forex and Gold Scanner</h3>
    <p>Status: Online</p>
    <p>Markets: EURUSD and XAUUSD</p>
    <p>Scan frequency: Manual only</p>
    <p>Send /scan on Telegram to check candles.</p>
    </body></html>
    """

@app.get("/health")
async def health():
    return {"status": "online"}

async def get_candles(symbol, timeframe):
    url = f"{API}/{symbol}/ohlc"

    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.get(
            url,
            params={"interval": timeframe, "limit": 100}
        )
        response.raise_for_status()
        data = response.json()

    bars = data.get("bars", [])
    closed = [
        bar for bar in bars
        if not bar.get("isOpen", False)
    ]

    closed.sort(
        key=lambda bar: bar.get("openTime", 0),
        reverse=True
    )

    return closed

from datetime import datetime
from zoneinfo import ZoneInfo

NY_ZONE = ZoneInfo("America/New_York")

MACRO_WINDOWS = [
    ("02:00", "03:00"),
    ("09:30", "10:30"),
    ("13:30", "14:30"),
]





def get_snr(candles, current_price=None):
    if not candles or len(candles) < 100:
        return None

    recent = candles[:100]

    highs = [float(c["high"]) for c in recent]
    lows = [float(c["low"]) for c in recent]

    resistance_levels = []
    support_levels = []

    
    for i in range(3, len(recent) - 3):
        if highs[i] >= max(highs[i-3:i]) and highs[i] > max(highs[i+1:i+4]):
            resistance_levels.append(highs[i])

        if lows[i] <= min(lows[i-3:i]) and lows[i] < min(lows[i+1:i+4]):
            support_levels.append(lows[i])


    def group_zones(levels):
        zones = []

        for price in sorted(levels):
            if not zones or price - zones[-1][-1] > 1.5:
                zones.append([price])
            else:
                zones[-1].append(price)

        
        return [
            {
                "price": round(sum(zone) / len(zone), 3),
                "strength": len(zone)
            }
            for zone in zones
        ]


    resistance_zones = group_zones(resistance_levels)
    support_zones = group_zones(support_levels)

    if current_price is None:
        current_price = float(recent[0]["close"])

    # Select nearest H4 resistance and support zones

    all_resistance = sorted(
        [zone["price"] for zone in resistance_zones]
    )

    all_support = sorted(
        [zone["price"] for zone in support_zones]
    )

    resistance_above = [
        price for price in all_resistance
        if price > current_price
    ]

    support_below = [
        price for price in all_support
        if price < current_price
    ]

    resistance = (
        resistance_above[0]
        if resistance_above
        else (all_resistance[-1] if all_resistance else None)
    )

    support = (
        support_below[-1]
        if support_below
        else (all_support[0] if all_support else None)
    )

    if resistance is None or support is None:
        print("SNR DEBUG: No valid zones")
        print("Resistance zones:", resistance_zones)
        print("Support zones:", support_zones)
        return None

    if support >= resistance:
        print("SNR DEBUG: Invalid SNR pair")
        print("Resistance:", resistance)
        print("Support:", support)
        return None
    
    support_levels_near = sorted(
        all_support,
        key=lambda price: abs(price - current_price)
    )

    broken_support = None

    if recent[0]["close"] < support:
        broken_support = support

    retest_resistance = broken_support

    return {
        "resistance": resistance,
        "support": support,

        "resistance_1": resistance_above[0] if len(resistance_above) > 0 else None,
        "resistance_2": resistance_above[1] if len(resistance_above) > 1 else None,
        "resistance_3": resistance_above[2] if len(resistance_above) > 2 else None,

        "support_1": support_levels_near[0] if len(support_levels_near) > 0 else None,
        "support_2": support_levels_near[1] if len(support_levels_near) > 1 else None,
        "support_3": support_levels_near[2] if len(support_levels_near) > 2 else None,

        "resistance_zones": resistance_zones,
        "support_zones": support_zones,
        "broken_support": broken_support,
        "retest_resistance": retest_resistance
    }




def get_swings(candles):
    swings = []

    chronological = list(reversed(candles))

    for i in range(2, len(chronological) - 2):
        current = chronological[i]

        left = chronological[i-2:i]
        right = chronological[i+1:i+3]

        if all(
            float(current["high"]) > float(c["high"])
            for c in left + right
        ):
            swings.append(("high", float(current["high"])))

        if all(
            float(current["low"]) < float(c["low"])
            for c in left + right
        ):
            swings.append(("low", float(current["low"])))

    return swings



def detect_mss(candles):
    if len(candles) < 6:
        return None

    # Exclude currently forming candle
    completed = candles[1:]

    swings = get_swings(completed)

    if not swings:
        return None

    latest = completed[0]
    close = float(latest["close"])

    highs = [
        price for kind, price in swings
        if kind == "high"
    ]

    lows = [
        price for kind, price in swings
        if kind == "low"
    ]

    # Bullish MSS
    if highs and close > highs[-1]:
        return "BUY"

    # Bearish MSS
    if lows and close < lows[-1]:
        return "SELL"

    return None


MACRO_WINDOWS = [
    ("London Macro 1", "02:33", "03:00"),
    ("London Macro 2", "04:03", "04:30"),
    ("NY Pre-market", "08:50", "09:10"),
    ("NY Macro 1", "09:50", "10:10"),
    ("NY Macro 2", "10:50", "11:10"),
    ("NY Lunch", "11:50", "12:10"),
    ("NY PM", "13:10", "13:40"),
    ("Last Hour", "15:15", "15:45"),
]

def get_active_macro():
    now = datetime.now(NY_ZONE)
    current = now.strftime("%H:%M")

    for name, start, end in MACRO_WINDOWS:
        if start <= current < end:
            return name

    return None
    


def detect_fvg(candles):
    if len(candles) < 4:
        return None

    # Convert newest-first candles to chronological order
    bars = list(reversed(candles))

    # Search recent completed candles, newest first
    start = max(2, len(bars) - 20)

    for i in range(len(bars) - 2, start - 1, -1):
        first = bars[i - 2]
        third = bars[i]

        first_high = float(first["high"])
        first_low = float(first["low"])
        third_high = float(third["high"])
        third_low = float(third["low"])

        # Bullish FVG
        if third_low > first_high:
            return {
                "type": "bullish",
                "low": first_high,
                "high": third_low
            }

        # Bearish FVG
        if third_high < first_low:
            return {
                "type": "bearish",
                "low": third_high,
                "high": first_low
            }

    return None




def detect_sweep(candles):
    if len(candles) < 7:
        return None

    # Exclude currently forming candle
    completed = candles[1:]

    swings = get_swings(completed)

    if not swings:
        return None

    candle = completed[0]

    low = float(candle["low"])
    high = float(candle["high"])
    close = float(candle["close"])

    swing_lows = [
        p for k, p in swings if k == "low"
    ]

    swing_highs = [
        p for k, p in swings if k == "high"
    ]

    # BUY: sweep below swing low and close back above
    if swing_lows:
        recent_low = swing_lows[-1]

        if low < recent_low and close > recent_low:
            return "BUY"

    # SELL: sweep above swing high and close back below
    if swing_highs:
        recent_high = swing_highs[-1]

        if high > recent_high and close < recent_high:
            return "SELL"

    return None


def get_sweep_levels(candles, direction):
    if not candles or len(candles) < 7:
        return None

    completed = candles[1:]
    candle = completed[0]

    if not candle:
        return None

    sweep_direction = detect_sweep(candles)

    if sweep_direction != direction:
        return None

    try:
        if direction == "BUY":
            entry_reference = float(candle["close"])
            sweep_extreme = float(candle["low"])

        elif direction == "SELL":
            entry_reference = float(candle["close"])
            sweep_extreme = float(candle["high"])

        else:
            return None

        return {
            "entry_reference": entry_reference,
            "sweep_extreme": sweep_extreme
        }

    except (KeyError, TypeError, ValueError):
        return None





def calculate_trade_levels(entry, stop_loss, direction):
    if entry is None or stop_loss is None:
        return None

    risk = abs(entry - stop_loss)

    if risk <= 0:
        return None

    if direction == "BUY":
        tp1 = entry + risk
        tp2 = entry + (2 * risk)
        breakeven_trigger = tp1

    elif direction == "SELL":
        tp1 = entry - risk
        tp2 = entry - (2 * risk)
        breakeven_trigger = tp1

    else:
        return None

    return {
        "entry": entry,
        "sl": stop_loss,
        "stop_loss": stop_loss,
        "tp1": tp1,
        "tp2": tp2,
        "risk": risk,
        "breakeven": entry,
        "breakeven_trigger": breakeven_trigger,
        "rr": "1:2"
    }




def detect_ifvg(candles):
    if len(candles) < 6:
        return None

    # Exclude currently forming candle
    completed = candles[1:]
    bars = list(reversed(completed))

    previous = bars[-2]
    latest = bars[-1]

    previous_close = float(previous["close"])
    latest_close = float(latest["close"])

    start = max(2, len(bars) - 22)

    # Search recent completed FVGs
    for i in range(len(bars) - 2, start - 1, -1):
        first = bars[i - 2]
        third = bars[i]

        first_high = float(first["high"])
        first_low = float(first["low"])
        third_high = float(third["high"])
        third_low = float(third["low"])

        # Bearish FVG inverted upward = BUY
        if third_high < first_low:
            if previous_close <= first_low and latest_close > first_low:
                return "BUY"

        # Bullish FVG inverted downward = SELL
        if third_low > first_high:
            if previous_close >= first_high and latest_close < first_high:
                return "SELL"

    return None





async def run_scan(chat_id=None, symbol="XAUUSD"):
    results = [f"ROBIFFGPT {symbol} STRATEGY SCAN"]

    try:
        h4 = await get_candles(symbol, "4h")
        h1 = await get_candles(symbol, "1h")
        m30 = await get_candles(symbol, "30m")
        m15 = await get_candles(symbol, "15m")
        m5 = await get_candles(symbol, "5m")

        if not all([h4, h1, m30, m15, m5]):
            return (
                "ROBIFFGPT XAUUSD SCAN\n\n"
                "WAIT - Missing candle data"
            )

        snr = get_snr(h4, float(h1[0]["open"]))

        
        snr_ok = bool(snr)
        direction = None
        break_ok = False
        break_reason = "WAIT - H1 candle inside H4 SNR"
        buy_confidence = 0
        sell_confidence = 0
        if snr_ok:
            buy_confidence += 1
            sell_confidence += 1
        
        debug_info = (
            f"\nH4 Resistance: {snr['resistance']}"
            f"\nH4 Support: {snr['support']}"
            f"\nH4 Resistance 1: {snr['resistance_1']}"
            f"\nH4 Resistance 2: {snr['resistance_2']}"
            f"\nH4 Resistance 3: {snr['resistance_3']}"
            f"\nH4 Support 1: {snr['support_1']}"
            f"\nH4 Support 2: {snr['support_2']}"
            f"\nH4 Support 3: {snr['support_3']}"
            f"\nH1 Open: {float(h1[0]['open'])}"
            f"\nH1 High: {float(h1[0]['high'])}"
            f"\nH1 Low: {float(h1[0]['low'])}"
            f"\nH1 Close: {float(h1[0]['close'])}"
        ) if snr else "\nSNR unavailable"


        if snr_ok:
            open_h1 = float(h1[0]["open"])
            close_h1 = float(h1[0]["close"])

            resistance = snr["resistance"]
            support = snr["support"]

            if resistance is not None and close_h1 > resistance:
                direction = "BUY"
                break_ok = True
                break_reason = "BUY - H1 body above H4 resistance"

            elif support is not None and close_h1 < support:
                direction = "SELL"
                break_ok = True
                break_reason = "SELL - H1 body below H4 support"

                        
            if resistance is not None and close_h1 > resistance:
                buy_confidence += 2

            if support is not None and close_h1 < support:
                sell_confidence += 2



        fvg_h1 = detect_fvg(h1)
        fvg_m30 = detect_fvg(m30)

        fvg_ok = any(
            fvg and fvg["type"] == "bullish"
            for fvg in [fvg_h1, fvg_m30]
        ) if direction == "BUY" else any(
            fvg and fvg["type"] == "bearish"
            for fvg in [fvg_h1, fvg_m30]
        ) if direction == "SELL" else False

        buy_fvg_ok = any(
            fvg and fvg["type"] == "bullish"
            for fvg in [fvg_h1, fvg_m30]
        )

        sell_fvg_ok = any(
            fvg and fvg["type"] == "bearish"
            for fvg in [fvg_h1, fvg_m30]
        )

        if buy_fvg_ok:
            buy_confidence += 1

        if sell_fvg_ok:
            sell_confidence += 1

        mss_m15 = detect_mss(m15)
        mss_m5 = detect_mss(m5)

        buy_mss_ok = "BUY" in [mss_m15, mss_m5]
        sell_mss_ok = "SELL" in [mss_m15, mss_m5]

        mss_ok = bool(
            direction and direction in [mss_m15, mss_m5]
        )

        if buy_mss_ok:
            buy_confidence += 1

        if sell_mss_ok:
            sell_confidence += 1

        active_macro = get_active_macro()
        macro_ok = bool(active_macro)

        sweep = detect_sweep(m5)

        buy_sweep_ok = sweep == "BUY"
        sell_sweep_ok = sweep == "SELL"

        sweep_ok = bool(direction and sweep == direction)

        if buy_sweep_ok:
            buy_confidence += 1

        if sell_sweep_ok:
            sell_confidence += 1

        ifvg = detect_ifvg(m5)

        buy_ifvg_ok = ifvg == "BUY"
        sell_ifvg_ok = ifvg == "SELL"

        ifvg_ok = bool(direction and ifvg == direction)

        if buy_ifvg_ok:
            buy_confidence += 1

        if sell_ifvg_ok:
            sell_confidence += 1
        
    
        
        sweep_levels = None

        if direction and sweep_ok:
            sweep_levels = get_sweep_levels(m5, direction)

        trade_levels = None
        entry = None
        stop_loss = None

        if direction in ("BUY", "SELL"):

            if sweep_levels:
                entry = sweep_levels["entry_reference"]
                stop_loss = sweep_levels["sweep_extreme"]

            else:
                completed_m5 = m5[1:]
                swings = get_swings(completed_m5)

                if direction == "BUY":
                    swing_lows = [
                        price for kind, price in swings
                        if kind == "low"
                    ]

                    if swing_lows:
                        entry = float(completed_m5[0]["close"])
                        stop_loss = swing_lows[-1]

                elif direction == "SELL":
                    swing_highs = [
                        price for kind, price in swings
                        if kind == "high"
                    ]

                    if swing_highs:
                        entry = float(completed_m5[0]["close"])
                        stop_loss = swing_highs[-1]

            if entry is not None and stop_loss is not None:
                latest_m5_close = float(m5[1]["close"])

                entry_distance = abs(latest_m5_close - entry)

                if entry_distance <= 5.0:
                    trade_levels = calculate_trade_levels(
                        entry,
                        stop_loss,
                        direction
                    )
                else:
                    trade_levels = None


        
        checks = [
            ("H4 SNR (50-candle swing zones)", snr_ok),
            ("H1 SNR body break", break_ok),
            ("H1/M30 FVG", fvg_ok),
            ("M15/M5 MSS", mss_ok),
            (f"ICT Macro: {active_macro or 'No active macro'}", macro_ok),
            ("M5 Liquidity Sweep", sweep_ok),
            ("M5 IFVG", ifvg_ok),
        ]

        

        results.append(
            f"\nDirection: {direction or 'NOT CONFIRMED'}"
        )
        results.append(f"\nH1 Break Status: {break_reason}")
        results.append("\n--- DEBUG INFO ---")
        results.append(debug_info)
        
        results.append("\nCONFLUENCE CHECKLIST")

        for name, passed in checks:
            status = "CONFIRMED" if passed else "NOT CONFIRMED"
            results.append(f"{name}: {status}")
        
        
        global previous_checks, previous_direction

        
        if previous_direction.get(symbol) and direction and direction != previous_direction.get(symbol):
            alert = (
                f"⚠️ ROBIFFGPT SETUP INVALIDATION\n\n"
                f"Pair: {symbol}\n"
                f"Previous Direction: {previous_direction}\n"
                f"New Direction: {direction}\n"
                f"Warning: Previous setup direction changed."
            )

            if chat_id:
                await send_message(chat_id, alert)

        if direction:
            previous_direction[symbol] = direction

        
        confirmed_count = sum(1 for name, passed in checks if passed)
        total_checks = len(checks)

        if confirmed_count >= 6 and direction in ("BUY", "SELL"):
            setup_quality = "STRONG"
        elif confirmed_count >= 5 and direction in ("BUY", "SELL"):
            setup_quality = "GOOD"
        elif confirmed_count >= 3 and direction in ("BUY", "SELL"):
            setup_quality = "DEVELOPING"
        elif confirmed_count >= 1:
            setup_quality = "EARLY SETUP"
        else:
            setup_quality = "NO SETUP"

        for name, passed in checks:
            if passed and not previous_checks.get(symbol, {}).get(name, False):
                alert = (
                    f"🔔 ROBIFFGPT NEW CONFIRMATION\n\n"
                    f"Pair: {symbol}\n"
                    f"Confluence: {name}\n"
                    f"Direction: {direction or 'NOT CONFIRMED'}\n"
                    f"Progress: {confirmed_count}/{total_checks}\n"
                    f"Status: SETUP DEVELOPING"
                )

                if chat_id:
                    await send_message(chat_id, alert)

            previous_checks[name] = passed


        
        results.append(
            f"\nCONFLUENCES CONFIRMED: {confirmed_count}/{len(checks)}"
        )
        results.append(f"\nSETUP QUALITY: {setup_quality}")
        
        if max(buy_confidence, sell_confidence) <= 2:
            signal_strength = "WEAK"
        elif max(buy_confidence, sell_confidence) <= 4:
            signal_strength = "MEDIUM"
        else:
            signal_strength = "STRONG"

        results.append(f"Signal Strength: {signal_strength}")
        results.append(f"BUY Confidence: {buy_confidence}/7")
        results.append(f"SELL Confidence: {sell_confidence}/7")

                
        if buy_confidence > sell_confidence:
            preferred_scenario = "BUY"
        elif sell_confidence > buy_confidence:
            preferred_scenario = "SELL"
        else:
            preferred_scenario = "NEUTRAL"

        results.append(f"Preferred Scenario: {preferred_scenario}")

        if preferred_scenario == "NEUTRAL":
            market_bias = "NEUTRAL - NO CLEAR ADVANTAGE"
        elif max(buy_confidence, sell_confidence) <= 2:
            market_bias = f"{preferred_scenario} BIAS - WEAK"
        elif max(buy_confidence, sell_confidence) <= 4:
            market_bias = f"{preferred_scenario} BIAS - DEVELOPING"
        else:
            market_bias = f"{preferred_scenario} BIAS - STRONG"

        results.append(f"AI Market Bias: {market_bias}")
        
        if preferred_scenario == "NEUTRAL":
            scenario_strength = "NEUTRAL"
        elif max(buy_confidence, sell_confidence) <= 2:
            scenario_strength = "WEAK"
        elif max(buy_confidence, sell_confidence) <= 4:
            scenario_strength = "MEDIUM"
        else:
            scenario_strength = "STRONG"

        results.append(f"Scenario Strength: {scenario_strength}")
        results.append(
            f"AI Scenario Opinion: {preferred_scenario} - {scenario_strength}"
        )


        entry_distance_blocked = (
            entry is not None
            and stop_loss is not None
            and trade_levels is None
        )

        
        entry_ready = (
            direction in ("BUY", "SELL")
            and break_ok
            and fvg_ok
            and mss_ok
            and confirmed_count >= 4
            and trade_levels is not None
        )

        if entry_ready:
            entry_status = "READY - ENTRY CONDITIONS MET"
        elif entry_distance_blocked:
            entry_status = "WAIT - ENTRY TOO FAR FROM REFERENCE PRICE"
        elif direction in ("BUY", "SELL"):
            entry_status = "WAITING - SETUP NOT COMPLETE"
        else:
            entry_status = "WAITING - DIRECTION NOT CONFIRMED"

        results.append(f"ENTRY STATUS: {entry_status}")
        
        if confirmed_count == 5 and not previous_checks.get("FIVE_OF_SEVEN", False):
            alert = (
                f"⚡ ROBIFFGPT SETUP NEAR ENTRY\n\n"
                f"Pair: {symbol}\n"
                f"Direction: {direction}\n"
                f"Confluences: {confirmed_count}/7\n"
                f"Setup Quality: {setup_quality}\n"
                f"Status: WAITING FOR ENTRY"
            )

            if chat_id:
                await send_message(chat_id, alert)

            previous_checks["FIVE_OF_SEVEN"] = True

        elif confirmed_count < 5:
            previous_checks["FIVE_OF_SEVEN"] = False

        
        if signal_strength == "STRONG":
            trading_opinion = "FAVORABLE - Strong confluence alignment"
        elif signal_strength == "MEDIUM":
            trading_opinion = "CAUTION - Wait for stronger confirmation"
        else:
            trading_opinion = "WEAK - Avoid premature entry"

        if entry_ready and direction:
            signal_status = f"{direction} - ENTRY READY"
        elif not direction:
            signal_status = "SETUP DEVELOPING - WAIT FOR H1 BREAK"
        elif confirmed_count >= 5:
            signal_status = "SETUP NEAR ENTRY - WAIT FOR FINAL CONDITIONS"
        elif confirmed_count >= 3:
            signal_status = "SETUP DEVELOPING - WATCH FOR CONFIRMATION"
        else:
            signal_status = "WAIT - CORE CONDITIONS NOT COMPLETE"
        
        if entry_ready and direction:
            results.append(
                f"\nSIGNAL: {direction} - ENTRY READY"
                f"\nSIGNAL STRENGTH: {signal_strength}"
                f"\nROBIFFGPT OPINION: {trading_opinion}"
            )

            results.append(
                f"\nENTRY: {trade_levels['entry']}"
                f"\nSTOP LOSS: {trade_levels['stop_loss']}"
                f"\nTP1 (1R): {trade_levels['tp1']}"
                f"\nTP2 (2R): {trade_levels['tp2']}"
                f"\nBREAKEVEN PRICE: {trade_levels['breakeven']}"
                f"\nBREAKEVEN TRIGGER (1R): {trade_levels['breakeven_trigger']}"
                f"\nRISK-REWARD: {trade_levels['rr']}"
                f"\nM5 IFVG: {'CONFIRMED' if ifvg_ok else 'NOT CONFIRMED'}"
            )

            if not previous_checks.get("FINAL_ENTRY", False):
                alert = (
                    f"🚨 ROBIFFGPT V2 ENTRY SIGNAL\n\n"
                    f"Pair: {symbol}\n"
                    f"Direction: {direction}\n"
                    f"Entry: {trade_levels['entry']}\n"
                    f"Stop Loss: {trade_levels['stop_loss']}\n"
                    f"TP1: {trade_levels['tp1']}\n"
                    f"TP2: {trade_levels['tp2']}\n"
                    f"Breakeven: {trade_levels['breakeven']}\n"
                    f"Risk-Reward: {trade_levels['rr']}\n"
                    f"Confluences: {confirmed_count}/7\n"
                    f"Setup Quality: {setup_quality}\n"
                )

                if chat_id:
                    await send_message(chat_id, alert)
 
                else:
                    if not direction:
                        signal_status = "SETUP DEVELOPING - WAIT FOR H1 BREAK"
                    elif confirmed_count >= 5:
                        signal_status = "SETUP NEAR ENTRY - WAIT FOR FINAL CONDITIONS"
                    elif confirmed_count >= 3:
                        signal_status = "SETUP DEVELOPING - WATCH FOR CONFIRMATION"
                    else:
                        signal_status = "WAIT - CORE CONDITIONS NOT COMPLETE"

                    results.append(
                        f"\nSIGNAL: {signal_status}"
                        f"\nDIRECTION: {direction or 'NOT CONFIRMED'}"
                        f"\nPROGRESS: {confirmed_count}/7"
                        f"\nSTRENGTH: {signal_strength}"
                    )

        
        missing = []

        if not snr_ok:
            missing.append("H4 SNR")

        if not break_ok:
            missing.append("H1 BREAK")

        if not fvg_ok:
            missing.append("H1/M30 FVG")

        if not mss_ok:
            missing.append("M15/M5 MSS")

        if not macro_ok:
            missing.append("ICT MACRO")

        if not sweep_ok:
            missing.append("M5 LIQUIDITY SWEEP")

        if not ifvg_ok:
            missing.append("M5 IFVG")

        
        
        current_price = float(h1[0]["close"])
        if snr is not None and snr["resistance"] is not None and snr["support"] is not None:
            zone_range = snr["resistance"] - snr["support"]
        else:
            zone_range = None

        if zone_range is not None and zone_range > 0:
            resistance_distance = (
                snr["resistance"] - current_price
            ) / zone_range * 100

            support_distance = (
                current_price - snr["support"]
            ) / zone_range * 100

            if resistance_distance <= 20:
                market_view = "Price is near H4 resistance."
            elif support_distance <= 20:
                market_view = "Price is near H4 support."
            else:
                market_view = "Price is in the middle of the H4 SNR zone."
        else:
            market_view = "H4 SNR zone is invalid."

        late_entry_warning = "No late-entry warning."
        
        if direction == "SELL":
            if current_price < snr["support"]:
                momentum_view = "Bearish breakout - watch for support retest."
                late_entry_warning = "CAUTION - Possible late SELL entry; watch for retest."
            else:
                momentum_view = "Bearish bias - price remains near support."
                late_entry_warning = "No late-entry warning from H4 support position."

        elif direction == "BUY":
            if current_price > snr["resistance"]:
                momentum_view = "Bullish breakout - watch for resistance retest."
                late_entry_warning = "CAUTION - Possible late BUY entry; watch for retest."
            else:
                momentum_view = "Bullish bias - price remains near resistance."
                late_entry_warning = "No late-entry warning from H4 resistance position."

        else:
            momentum_view = "Momentum unconfirmed - wait for breakout."
            late_entry_warning = "No direction confirmed."
        
        results.append(
            "\nROBIFFGPT MARKET ANALYSIS:"
            f"\nMarket View: {market_view}"
            f"\nMomentum & Retest: {momentum_view}"
            f"\nLate Entry: {late_entry_warning}"
            f"\nCurrent Price: {current_price}"
            f"\nDirection: {direction or 'NOT CONFIRMED'}"
            "\nBUY Scenario: Wait for H1 body close above H4 resistance, then FVG and MSS."
            "\nSELL Scenario: Wait for H1 body close below H4 support, then FVG and MSS."
            f"\nTrading Action: {signal_status}"
            f"\nMissing Conditions: {', '.join(missing)}"
        )


        

        previous_checks["FINAL_ENTRY"] = bool(entry_ready and direction)

    

    
    except Exception as error:
        import traceback
        results.append(traceback.format_exc())

        results.append(
            f"\nXAUUSD ERROR: {type(error).__name__}: {error}"
        )

    report = "\n".join(results)

    save_signal_history(report)

    return report




async def automatic_scanner():
    while True:
        try:
            report = await run_scan()
            scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            history = load_history()
            history.append(f"[{scan_time}]\n{report}")
            save_history(history)

            print(report)

            
            if "SIGNAL: BUY" in report or "SIGNAL: SELL" in report:
                history = load_history()

                signal_key = report.strip()

                if signal_key not in previous_signals:
                    previous_signals.add(signal_key)

                    history.append(
                        f"{signal_key}"
                    )

                    save_history(history)

                    if CHAT_ID:
                        await send_message(
                            CHAT_ID,
                            "ROBIFFGPT AUTOMATIC ALERT\n\n" + report
                        )



        except Exception as error:
            print(f"Scanner error: {error}")

        await asyncio.sleep(300)


@app.on_event("startup")
async def start_automatic_scanner():
    asyncio.create_task(automatic_scanner())


HISTORY_FILE = "signal_history.json"


def load_history():
    try:
        with open(HISTORY_FILE, "r") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_history(history):
    with open(HISTORY_FILE, "w") as file:
        json.dump(history, file, indent=2)


@app.post("/telegram/webhook")
async def telegram(request: Request):
    data = await request.json()
    msg = data.get("message", {})
    chat_id = (msg.get("chat") or {}).get("id")

    command = (msg.get("text") or "").strip()

    
    if TOKEN and chat_id:
        if command.startswith("/start"):
            reply = (
    "🤖 Welcome to RobiffGPT!\n\n"
    "Your Forex Strategy Scanner is ready.\n\n"
    "📊 /scan - Scan the market\n"
    "📈 /signals - View latest signals\n"
    "📜 /history - Previous signals\n"
    "⚙️ /strategy - View your strategy\n"
    "❓ /help - Help"
)

        elif command.startswith("/id"):
            reply = f"Your Telegram chat ID: {chat_id}"


    
        elif command.startswith("/history"):
            history = load_history()

            if history:
                reply = "📜 ROBIFFGPT SIGNAL HISTORY\n\n"

                for i, item in enumerate(history[-10:], 1):
                    if isinstance(item, dict):
                        report = item.get("report", "")
                        scan_time = item.get("time", "Unknown time")

                        lines = report.splitlines()

                        direction = next(
                            (line for line in lines if line.startswith("Direction:")),
                            "Direction: Unknown"
                        )

                        confluence = next(
                            (line for line in lines if line.startswith("CONFLUENCES CONFIRMED:")),
                            "CONFLUENCES CONFIRMED: Unknown"
                        )

                        signal = next(
                            (line for line in lines if line.startswith("SIGNAL:")),
                            "SIGNAL: Unknown"
                        )

                        reply += (
                            f"{i}. XAUUSD\n"
                            f"Time: {scan_time}\n"
                            f"{direction}\n"
                            f"{confluence}\n"
                            f"{signal}\n\n"
                        )
                    else:
                        continue

            else:
                reply = "No previous signals recorded yet."


        
        elif command.startswith("/stopauto"):
                    AUTO_SCAN_ENABLED = False
                    reply = "Automatic scanning OFF. Manual /scan still works."

               elif command.startswith("/startauto"):
                   AUTO_SCAN_ENABLED = True
                   reply = "Automatic scanning ON."

               elif command.startswith("/status"):
                   reply = "RobiffGPT is online. Manual scanning is enabled."

        elif command.startswith("/scan"):
            reply = "Scanning 8 markets. Please wait..."
            await send_message(chat_id, reply)

            symbols = [
                "XAUUSD",
                "EURUSD",
                "GBPUSD",
                "USDJPY",
                "AUDUSD",
                "USDCAD",
                "USDCHF",
                "NZDUSD"
            ]

            for symbol in symbols:
                report = await run_scan(chat_id, symbol)
                await send_message(chat_id, report)

            reply = "Multi-pair scan completed."
            
        elif command.startswith("/history"):
            if os.path.exists(HISTORY_FILE):
                with open(HISTORY_FILE, "r") as file:
                    history = json.load(file)

                if history:
                    reply = "ROBIFFGPT RECENT SCAN HISTORY\n\n"

                    for item in history[-5:]:
                        reply += item["time"] + "\n"
                        reply += item["report"] + "\n\n"
                else:
                    reply = "No scan history yet."
            else:
                reply = "No scan history yet."
        elif command.startswith("/help"):
            reply = "Commands:\n/start\n/id\n/status\n/scan\n/history\n/help"

        else:
            reply = "Unknown command. Send /help."


        await send_message(chat_id, reply)

    return {"ok": True}


    
