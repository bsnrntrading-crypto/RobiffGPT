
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


    
