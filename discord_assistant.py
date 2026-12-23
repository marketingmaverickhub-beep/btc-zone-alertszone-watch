"""Discord assistant: owner-only, natural-language BTC zone notes and alerts.

This first milestone only watches user-defined BTC zones. It does not create
trade recommendations or place orders. Run as one persistent process.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import sqlite3
from pathlib import Path
from typing import Any

import discord
import requests

LOG = logging.getLogger("zone_assistant")
DB_PATH = Path(os.getenv("ZONE_DB_PATH", "zones.sqlite3"))
DISCORD_TOKEN = os.environ["DISCORD_BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
OWNER_ID = int(os.environ["DISCORD_OWNER_ID"])
CHANNEL_ID = int(os.environ["DISCORD_CHANNEL_ID"])
POLL_SECONDS = max(30, int(os.getenv("POLL_SECONDS", "60")))
KRAKEN_TICKER = "https://api.kraken.com/0/public/Ticker"
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
intents = discord.Intents.default()
intents.guild_messages = True
intents.message_content = True  # Enable this intent in the Discord Developer Portal.
# Message handling below is restricted to the configured #general channel and owner.
client = discord.Client(intents=intents)
chat_history: list[dict[str, Any]] = []
history_lock = asyncio.Lock()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS zones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                low REAL NOT NULL,
                high REAL NOT NULL,
                label TEXT NOT NULL DEFAULT 'BTC',
                inside INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def read_zones() -> list[dict[str, Any]]:
    with sqlite3.connect(DB_PATH) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(
            "SELECT id, low, high, label, inside FROM zones WHERE active=1 ORDER BY id"
        )]


def add_zone(low: float, high: float, label: str) -> None:
    if low <= 0 or high <= low:
        raise ValueError("The upper price must be greater than the positive lower price.")
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT INTO zones(low, high, label) VALUES (?, ?, ?)",
                   (low, high, label[:40]))


def clear_zones() -> None:
    with sqlite3.connect(DB_PATH) as db:
        db.execute("UPDATE zones SET active=0 WHERE active=1")


def get_price() -> float:
    response = requests.get(KRAKEN_TICKER, params={"pair": "XBTUSD"}, timeout=15)
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise RuntimeError("Kraken returned a market-data error.")
    data = payload["result"]
    row = next(iter(data.values()))
    return float(row["c"][0])


def make_gemini_request(text: str, audio: tuple[str, bytes, str] | None) -> dict[str, Any]:
    zones = read_zones()
    parts: list[dict[str, Any]] = [{
        "text": (
            "You are a private BTC zone-monitor assistant. The user speaks or writes "
            "ordinary language. Extract only clear zone-management requests; never "
            "invent prices. Never recommend or execute a trade. Reply with exactly one "
            "JSON object with keys action, low, high, label, reply. action must be "
            "add_zone, list_zones, clear_zones, or chat. For add_zone, use numeric "
            "low/high only when both are explicit and label defaults to BTC. If a "
            "price or request is unclear, action=chat and ask one short clarification. "
            "Current saved zones: " + json.dumps(zones) + ". Conversation: " +
            json.dumps(chat_history[-8:]) + ". User message: " + text
        )
    }]
    if audio is not None:
        mime_type, audio_bytes, filename = audio
        parts.append({"inline_data": {
            "mime_type": mime_type,
            "data": base64.b64encode(audio_bytes).decode("ascii"),
        }})
        parts[0]["text"] += (
            f" The user also attached a voice note named {filename}. Understand it "
            "as part of the same message. If audio and text disagree, ask for clarification."
        )
    return {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json"},
    }


def ask_gemini(text: str, audio: tuple[str, bytes, str] | None) -> dict[str, Any]:
    response = requests.post(
        GEMINI_URL,
        headers={"x-goog-api-key": GEMINI_API_KEY},
        json=make_gemini_request(text, audio),
        timeout=45,
    )
    response.raise_for_status()
    body = response.json()
    raw = body["candidates"][0]["content"]["parts"][0]["text"]
    answer = json.loads(raw)
    if answer.get("action") not in {"add_zone", "list_zones", "clear_zones", "chat"}:
        raise ValueError("AI returned an unsupported action.")
    return answer


def format_zones() -> str:
    zones = read_zones()
    if not zones:
        return "There are no saved BTC zones yet."
    return "\n".join(f"#{z['id']}: {z['low']:,.2f}–{z['high']:,.2f}" for z in zones)


async def process_message(message: discord.Message) -> None:
    # Respond only to the configured owner in the configured server channel.
    if (message.author.bot or message.author.id != OWNER_ID or message.guild is None
            or message.channel.id != CHANNEL_ID):
        return
    text = message.content.strip() or "Please understand my attached voice note."
    audio = None
    for attachment in message.attachments[:1]:
        mime_type = (attachment.content_type or "").split(";")[0].lower()
        if mime_type.startswith("audio/") and attachment.size <= 15_000_000:
            audio = (mime_type, await attachment.read(), attachment.filename)
            break

    async with history_lock:
        try:
            answer = await asyncio.to_thread(ask_gemini, text, audio)
            action = answer["action"]
            if action == "add_zone":
                low, high = float(answer["low"]), float(answer["high"])
                add_zone(low, high, str(answer.get("label") or "BTC"))
                reply = f"Saved BTC zone {low:,.2f}–{high:,.2f}. I’ll alert you when Kraken price enters it."
            elif action == "list_zones":
                reply = format_zones()
            elif action == "clear_zones":
                clear_zones()
                reply = "Cleared the active BTC zones."
            else:
                reply = str(answer.get("reply") or "Please clarify the BTC zone or request.")
            chat_history.append({"user": text, "assistant": reply})
        except Exception:
            LOG.exception("Could not process a Discord message")
            reply = "I couldn’t process that safely. Please try again in a short text or voice note."
    await message.reply(reply[:1900], mention_author=False)


async def monitor_zones() -> None:
    await client.wait_until_ready()
    while not client.is_closed():
        try:
            price = await asyncio.to_thread(get_price)
            with sqlite3.connect(DB_PATH) as db:
                db.row_factory = sqlite3.Row
                zones = list(db.execute(
                    "SELECT id, low, high, inside FROM zones WHERE active=1"
                ))
                for zone in zones:
                    inside = int(zone["low"] <= price <= zone["high"])
                    if inside and not zone["inside"]:
                        channel = client.get_channel(CHANNEL_ID)
                        if channel is None:
                            channel = await client.fetch_channel(CHANNEL_ID)
                        alert = (
                            f"BTC zone alert: price is {price:,.2f}, inside "
                            f"{zone['low']:,.2f}–{zone['high']:,.2f}. "
                            "This is a price alert only, not a trade instruction."
                        )
                        await channel.send(alert)
                    db.execute("UPDATE zones SET inside=? WHERE id=?", (inside, zone["id"]))
        except Exception:
            LOG.exception("Market monitor cycle failed")
        await asyncio.sleep(POLL_SECONDS)


@client.event
async def on_ready() -> None:
    LOG.info("Private zone assistant connected as %s", client.user)
    if not getattr(client, "_monitor_started", False):
        client._monitor_started = True
        client.loop.create_task(monitor_zones())


@client.event
async def on_message(message: discord.Message) -> None:
    await process_message(message)


if __name__ == "__main__":
    init_db()
    client.run(DISCORD_TOKEN, log_handler=None)
