"""Create an onboarding ticket for one member on demand.

Usage (from the repo root): .venv/bin/python scripts/test_ticket.py <user_id>
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import discord
from dotenv import load_dotenv

from tickets import create_ticket

GUILD_ID = 1356730364566962449


async def main(user_id: int) -> None:
    load_dotenv()
    intents = discord.Intents.default()
    intents.members = True
    client = discord.Client(intents=intents)

    @client.event
    async def on_ready():
        try:
            guild = client.get_guild(GUILD_ID)
            member = await guild.fetch_member(user_id)
            channel = await create_ticket(member)
            print(f"Ticket ready for {member.name}: #{channel.name} ({channel.id})")
        finally:
            await client.close()

    await client.start(os.environ["DISCORD_TOKEN"])


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1])))
