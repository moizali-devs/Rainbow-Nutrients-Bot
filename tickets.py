"""Onboarding tickets: a private channel for every new member.

Ported from pet-labs-bot (tickets.js). When someone joins, the bot finds or creates
the "Creator Onboarding" category and opens `welcome-<username>` in it. Only the
member, the bot and the staff role can see it. A rejoin reuses the old channel,
found by the member ID in the channel topic.

Turn off with TICKETS_ENABLED=false in .env, then restart the service.
"""

import os
import re
from typing import List, Optional

import discord

# ========================== CONFIG ==========================
TICKET_CATEGORY_NAME = "Creator Onboarding"
TICKET_CHANNEL_PREFIX = "welcome"
# Admin role: Zain, Andrew, Brody, Frhaan, Steven, Moiz (checked 2026-12-13).
TICKET_STAFF_ROLE_IDS: List[int] = [1356730364566962451]
TICKET_STAFF_USER_IDS: List[int] = []

# ========================== MESSAGES ==========================
EMBED_TITLE = "\U0001F680 Welcome to your VIP Creator Channel"
EMBED_DESCRIPTION = (
    "We opened this because we see huge potential in you and are excited to work together.\n\n"
    "Use this channel anytime you need support, feedback, or opportunities"
)
EMBED_FOOTER = "Rainbow Nutrients Creator Community"
FOLLOW_UP = "Hey! Welcome to your VIP channel! Do you have our products??"

# ========================== PERMISSIONS ==========================
MEMBER_PERMS = discord.PermissionOverwrite(
    view_channel=True,
    send_messages=True,
    read_message_history=True,
    attach_files=True,
    embed_links=True,
)
STAFF_PERMS = discord.PermissionOverwrite(
    view_channel=True,
    send_messages=True,
    read_message_history=True,
    attach_files=True,
    embed_links=True,
    manage_messages=True,
)
BOT_PERMS = discord.PermissionOverwrite(
    view_channel=True,
    send_messages=True,
    read_message_history=True,
    embed_links=True,
    manage_channels=True,
    manage_messages=True,
)


def tickets_enabled() -> bool:
    # Read at call time, so load_dotenv() in bot.py has already run.
    return os.getenv("TICKETS_ENABLED", "true").strip().lower() != "false"


def channel_name_for(member: discord.Member) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", member.name.lower()).strip("-")[:80]
    return f"{TICKET_CHANNEL_PREFIX}-{base or member.id}"


def topic_for(member: discord.Member) -> str:
    return f"Onboarding ticket for {member.name} (ID: {member.id})"


async def get_or_create_category(guild: discord.Guild) -> discord.CategoryChannel:
    wanted = TICKET_CATEGORY_NAME.lower()
    for category in guild.categories:
        if category.name.lower() == wanted:
            return category
    return await guild.create_category(
        TICKET_CATEGORY_NAME,
        overwrites={guild.default_role: discord.PermissionOverwrite(view_channel=False)},
        reason="Onboarding ticket category",
    )


def find_existing(category: discord.CategoryChannel, member: discord.Member) -> Optional[discord.TextChannel]:
    marker = f"(ID: {member.id})"
    for channel in category.text_channels:
        if channel.topic and marker in channel.topic:
            return channel
    return None


def build_messages(member: discord.Member):
    embed = discord.Embed(
        title=EMBED_TITLE,
        description=EMBED_DESCRIPTION,
        color=discord.Color.green(),
    )
    embed.set_footer(text=EMBED_FOOTER)
    return [
        {"content": f"{member.mention} Welcome", "embed": embed},
        {"content": f"{FOLLOW_UP}\n{member.mention}"},
    ]


async def create_ticket(member: discord.Member) -> discord.TextChannel:
    guild = member.guild
    category = await get_or_create_category(guild)

    existing = find_existing(category, member)
    if existing is not None:
        return existing

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        member: MEMBER_PERMS,
        guild.me: BOT_PERMS,
    }
    for role_id in TICKET_STAFF_ROLE_IDS:
        role = guild.get_role(role_id)
        if role is not None:
            overwrites[role] = STAFF_PERMS
    for user_id in TICKET_STAFF_USER_IDS:
        staff = guild.get_member(user_id)
        if staff is not None and staff.id != member.id:
            overwrites[staff] = STAFF_PERMS

    channel = await guild.create_text_channel(
        channel_name_for(member),
        category=category,
        topic=topic_for(member),
        overwrites=overwrites,
        reason=f"Onboarding ticket for {member.name}",
    )
    for message in build_messages(member):
        await channel.send(**message)
    return channel
