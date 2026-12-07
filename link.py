import asyncio
import json
import logging
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen

import discord
from discord import app_commands
from werkzeug.serving import make_server

from backend import app


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
BACKEND_URL = "http://127.0.0.1:5000/query"


def _post_backend(question, intent=None):
    body = {"question": question}
    if intent:
        body["intent"] = intent
    request = Request(
        BACKEND_URL,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


async def ask_backend(question, intent=None):
    return await asyncio.to_thread(_post_backend, question, intent)


class IntentOptions(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)

    async def choose(self, interaction, intent):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            result = await ask_backend("", intent)
            await interaction.followup.send(
                result["reply"], ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except Exception:
            logger.exception("Flask backend request failed for selected intent")
            await interaction.followup.send(
                "查詢服務暫時無法使用，請稍後再試。", ephemeral=True
            )

    @discord.ui.button(label="今日狀態", style=discord.ButtonStyle.primary)
    async def today_button(self, interaction, button):
        await self.choose(interaction, "today")

    @discord.ui.button(label="歷史紀錄", style=discord.ButtonStyle.secondary)
    async def history_button(self, interaction, button):
        await self.choose(interaction, "history")


class FamilyBot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        await self.tree.sync()
        logger.info("Discord slash commands synced")


client = FamilyBot()


@client.tree.command(
    name="family_query",
    description="查詢家人的今日狀態或歷史紀錄",
)
@app_commands.describe(question="例如：今天家人狀態如何？或查最近的歷史紀錄")
async def family_query(interaction: discord.Interaction, question: str):
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        result = await ask_backend(question)
    except Exception:
        logger.exception("Flask backend request failed")
        await interaction.followup.send(
            "查詢服務暫時無法使用，請確認 Flask 後端正在執行。", ephemeral=True
        )
        return

    if result.get("intent") == "unclear":
        await interaction.followup.send(
            result["reply"], view=IntentOptions(), ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return

    await interaction.followup.send(
        result.get("reply", "查詢完成，但沒有可顯示的結果。"),
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )


def start_flask_backend():
    server = make_server("127.0.0.1", 5000, app, threaded=True)
    Thread(target=server.serve_forever, name="flask-backend", daemon=True).start()
    logger.info("Flask backend listening on 127.0.0.1:5000")


if __name__ == "__main__":
    token_file = Path(__file__).with_name("token.txt")
    token = token_file.read_text(encoding="utf-8").strip()
    start_flask_backend()
    client.run(token)
