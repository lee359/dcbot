import asyncio
import logging
import discord
import firebase_admin
from firebase_admin import firestore

firebase_admin.initialize_app()
db = firestore.client()

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)
logger = logging.getLogger(__name__)


def get_latest_sensor():
    """Return the newest sensor document by createAt, or None if empty."""
    docs = db.collection("sensors").order_by(
        "createAt", direction=firestore.Query.DESCENDING
    ).limit(1).stream()
    return next(docs, None)

@client.event
async def on_message(message):
    if message.author == client.user:
        return

    if message.content.startswith("$hello"):
        await message.channel.send("Hello!")

    elif message.content.strip() == "$查詢":
        try:
            doc = await asyncio.to_thread(get_latest_sensor)
        except Exception:
            logger.exception("Firestore sensor query failed")
            await message.channel.send("查詢 Firestore 時發生錯誤，請稍後再試。")
            return

        if doc is None:
            await message.channel.send("sensors 目前沒有資料。")
            return

        data = doc.to_dict()
        fields = ("createAt", "device", "humidity", "temperature")
        lines = [f"{field}: {data.get(field, '（欄位不存在）')}" for field in fields]
        await message.channel.send("\n".join(lines))


from pathlib import Path

TOKEN_FILE = Path(__file__).with_name("token.txt")
token = TOKEN_FILE.read_text(encoding="utf-8").strip()

client.run(token)
