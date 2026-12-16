
import os
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

app = FastAPI(title="RobiffGPT")

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
BASE_URL = os.getenv("APP_BASE_URL", "").rstrip("/")
API = "https://biquote.io/api"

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


def get_snr(candles):
    if len(candles) < 14:
        return None

    recent = candles[:14]

    return {
        "resistance": max(float(c["high"]) for c in recent),
        "support": min(float(c["low"]) for c in recent)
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
    swings = get_swings(candles)

    if not swings or not candles:
        return None

    latest = candles[0]
    close = float(latest["close"])

    highs = [price for kind, price in swings if kind == "high"]
    lows = [price for kind, price in swings if kind == "low"]

    if highs and close > highs[-1]:
        return "BUY"

    if lows and close < lows[-1]:
        return "SELL"

    return None


def in_macro_time():
    now = datetime.now(NY_ZONE)
    current = now.strftime("%H:%M")

    return any(
        start <= current < end
        for start, end in MACRO_WINDOWS
    )


def detect_fvg(candles):
    if len(candles) < 3:
        return None

    bars = list(reversed(candles))

    first = bars[-3]
    third = bars[-1]

    first_high = float(first["high"])
    first_low = float(first["low"])
    third_high = float(third["high"])
    third_low = float(third["low"])

    if third_low > first_high:
        return {"type": "bullish", "low": first_high,
                "high": third_low}

    if third_high < first_low:
        return {"type": "bearish", "low": third_high,
                "high": first_low}

    return None


def detect_sweep(candles):
    if len(candles) < 6:
        return None

    swings = get_swings(candles)
    candle = candles[0]

    low = float(candle["low"])
    high = float(candle["high"])
    close = float(candle["close"])

    swing_lows = [p for k, p in swings if k == "low"]
    swing_highs = [p for k, p in swings if k == "high"]

    if swing_lows and low < swing_lows[-1] and close > swing_lows[-1]:
        return "BUY"

    if swing_highs and high > swing_highs[-1] and close < swing_highs[-1]:
        return "SELL"

    return None



def detect_ifvg(candles):
    if len(candles) < 4:
        return None

    bars = list(reversed(candles))
    latest = bars[-1]
    close = float(latest["close"])

    for i in range(len(bars) - 2, 0, -1):
        first = bars[i-1]
        third = bars[i+1]

        first_high = float(first["high"])
        first_low = float(first["low"])
        third_high = float(third["high"])
        third_low = float(third["low"])

        # Bearish FVG inverted upward = bullish IFVG
        if third_high < first_low:
            if close > first_low:
                return "BUY"

        # Bullish FVG inverted downward = bearish IFVG
        if third_low > first_high:
            if close < first_high:
                return "SELL"

    return None



async def run_scan():
    results = []

    for symbol in ["EURUSD", "XAUUSD"]:
        results.append(f"\n{symbol}")

        for timeframe in ["5m", "15m", "30m", "1h", "4h"]:
            try:
                candles = await get_candles(symbol, timeframe)

                if candles:
                    candle = candles[0]
                    results.append(
                        f"{timeframe}: "
                        f"O {candle['open']} "
                        f"H {candle['high']} "
                        f"L {candle['low']} "
                        f"C {candle['close']} "
                        f"(History: {len(candles)} candles)"
                    )
                else:
                    results.append(f"{timeframe}: No closed candles")

            except Exception as error:
                results.append(f"{timeframe}: Data unavailable")

    return (
        "ROBIFFGPT MARKET SCAN\n"
        + "\n".join(results)
        + "\n\nDecision: WAIT\n"
        "Candle history loaded. Strategy detection is next."
    )


@app.post("/telegram/webhook")
async def telegram(request: Request):
    data = await request.json()
    msg = data.get("message", {})
    chat_id = (msg.get("chat") or {}).get("id")
    command = (msg.get("text") or "").strip()

    if TOKEN and chat_id:
        if command.startswith("/start"):
            reply = "Welcome to RobiffGPT! Telegram connected."
        elif command.startswith("/status"):
            reply = "RobiffGPT is online. Manual scanning is enabled."
        elif command.startswith("/scan"):
            reply = "Scanning EURUSD and XAUUSD. Please wait..."
            await send_message(chat_id, reply)
            reply = await run_scan()
        elif command.startswith("/help"):
            reply = "Commands:\n/start\n/status\n/scan\n/help"
        else:
            reply = "Unknown command. Send /help."

        await send_message(chat_id, reply)

    return {"ok": True}


    
