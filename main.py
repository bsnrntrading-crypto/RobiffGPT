
import os
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

app = FastAPI(title="RobiffGPT")

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
BASE_URL = os.getenv("APP_BASE_URL", "").rstrip("/")

@app.on_event("startup")
async def connect_telegram():
    if TOKEN and BASE_URL:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"https://api.telegram.org/bot{TOKEN}/setWebhook",
                json={"url": BASE_URL + "/telegram/webhook"}
            )

@app.get("/", response_class=HTMLResponse)
async def home():
    return """
    <html>
    <body style="background:#101827;color:white;font-family:Arial;padding:25px">
    <h1>🤖 RobiffGPT</h1>
    <h3>Forex & Gold Scanner</h3>
    <p>Status: Online</p>
    <p>Markets: Forex + XAUUSD</p>
    <p>Live scanning: Coming soon</p>
    </body>
    </html>
    """

@app.get("/health")
async def health():
    return {"status": "online"}

@app.post("/telegram/webhook")
async def telegram(request: Request):
    data = await request.json()
    msg = data.get("message", {})
    chat_id = msg.get("chat", {}).get("id")
    command = msg.get("text", "")

    if TOKEN and chat_id:
        if command.startswith("/start"):
            reply = "Welcome to RobiffGPT! Telegram connected."
        elif command.startswith("/status"):
            reply = "RobiffGPT is online. Scanner setup is in progress."
        elif command.startswith("/scan"):
            reply = "Live market scanning is coming soon."
        else:
            reply = "Commands: /start /status /scan"

        async with httpx.AsyncClient() as client:
            await client.post(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                json={"chat_id": chat_id, "text": reply}
            )

    return {"ok": True}

    
