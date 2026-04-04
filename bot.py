import os
import json
import asyncio
import random
from pathlib import Path
from typing import Optional, List, Dict
from itertools import cycle

import discord
from discord.ext import commands
from discord import app_commands
from dotenv import load_dotenv

from welcome_wave_gifs import WELCOME_WAVE_GIF_URLS

# ========================== CONFIG (EDIT THESE) ==========================
# Optional: welcome feature
WELCOME_CHANNEL_ID = 1356730364566962454
LETS_GET_STARTED_CHANNEL_ID = 1356730364566962455
INTRODUCTIONS_CHANNEL_ID = 1433865371080986687

# Payments system
# If you set IDs, the bot will use them. If you leave them as 0, the bot will find by name.
PAYMENTS_CATEGORY_ID = 1450150780865871934  # admin creates category "payments"
INSTRUCTIONS_CHANNEL_ID = 1450150843658797197  # admin creates channel "instructions" inside payments category

PAYMENTS_CATEGORY_NAME = "payments"
INSTRUCTIONS_CHANNEL_NAME = "instructions"

# Roles that can view and manage payment tickets (put role ids here)
PAYMENTS_STAFF_ROLE_IDS: List[int] = [1363412581137780911
    # 123456789012345678,
]

# Optional: log channel for open and close events (0 disables logging)
PAYMENTS_LOG_CHANNEL_ID = 0

# Ticket behavior
ALLOW_ONE_OPEN_TICKET_PER_CREATOR = True
AUTO_DELETE_CLOSED_TICKETS = True
AUTO_DELETE_DELAY_SECONDS = 5

# Where to store simple bot state (panel message id, open tickets map)
STATE_FILE = "rn_state.json"
STATE_PATH = Path(STATE_FILE)
WELCOME_MEDIA_PATH = Path("Welcome.gif")

# ========================== MESSAGES ==========================
WELCOME_MESSAGE = (
    "We are excited to have you here. Welcome to the team behind the number one "
    "Hair Growth and Hair Care brand in the USA."
)
WELCOME_WAVE_LINES = [
    "The welcome committee has officially clocked in.",
    "Fresh hellos delivered with zero channel chaos.",
    "A Rainbow wave just landed right on cue.",
    "Consider this the polished version of shouting welcome across the room.",
    "Another hello added to the guest list without making a mess.",
    "Certified friendly. Mildly dramatic. Very on-brand.",
]

PAYMENTS_PANEL_MESSAGE = (
    "**Payments Instructions**\n\n"
    "Click the button below to open a private payment ticket with the team.\n"
    "In the ticket, please share:\n"
    "1) Retainer Amount Due\n"
    "2) PayPal Invoice Link\n"
    "3) Number of videos completed\n"
    "4) Total GMV generated for Rainbow\n\n"
    "A staff member will review and close the ticket once payment is completed."
)

TICKET_OPEN_MESSAGE = (
    "**Payment Ticket Opened**\n\n"
    "Please send:\n"
    "1) Retainer Amount Due\n"
    "2) PayPal Invoice Link\n"
    "3) Number of videos completed\n"
    "4) Total GMV generated for Rainbow\n\n"
    "Staff will review and close this ticket when done."
)

# ========================== SETUP ==========================
load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.messages = True

bot = commands.Bot(command_prefix="!", intents=intents)

# ========================== STATE ==========================
def _default_state() -> dict:
    return {
        "payments_panel_message_id": 0,
        "open_payment_ticket_by_user": {},
        "payment_ticket_creator_by_channel": {},
        "welcome_member_by_message": {},
        "welcome_wavers_by_message": {},
        "welcome_wave_reply_by_message": {},
    }


def _normalize_state(data: dict) -> dict:
    state = _default_state()
    state.update(data)

    open_by_user = {
        str(user_id): str(channel_id)
        for user_id, channel_id in state.get("open_payment_ticket_by_user", {}).items()
    }
    creator_by_channel = {
        str(channel_id): str(user_id)
        for channel_id, user_id in state.get("payment_ticket_creator_by_channel", {}).items()
    }
    welcome_member_by_message = {
        str(message_id): str(member_id)
        for message_id, member_id in state.get("welcome_member_by_message", {}).items()
    }
    welcome_wavers_by_message = {
        str(message_id): sorted({str(user_id) for user_id in user_ids})
        for message_id, user_ids in state.get("welcome_wavers_by_message", {}).items()
        if isinstance(user_ids, list)
    }
    welcome_wave_reply_by_message = {
        str(message_id): str(reply_id)
        for message_id, reply_id in state.get("welcome_wave_reply_by_message", {}).items()
    }

    if not creator_by_channel:
        creator_by_channel = {channel_id: user_id for user_id, channel_id in open_by_user.items()}

    state["payments_panel_message_id"] = int(state.get("payments_panel_message_id") or 0)
    state["open_payment_ticket_by_user"] = open_by_user
    state["payment_ticket_creator_by_channel"] = creator_by_channel
    state["welcome_member_by_message"] = welcome_member_by_message
    state["welcome_wavers_by_message"] = welcome_wavers_by_message
    state["welcome_wave_reply_by_message"] = welcome_wave_reply_by_message
    return state


def _load_state() -> dict:
    if not STATE_PATH.exists():
        return _default_state()
    try:
        with STATE_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return _default_state()
        return _normalize_state(data)
    except Exception:
        return _default_state()


def _save_state(state: dict) -> None:
    try:
        normalized_state = _normalize_state(state)
        temp_path = STATE_PATH.with_suffix(f"{STATE_PATH.suffix}.tmp")
        with temp_path.open("w", encoding="utf-8") as f:
            json.dump(normalized_state, f, indent=2)
        temp_path.replace(STATE_PATH)
    except Exception:
        pass


STATE = _load_state()
_welcome_wave_line_cycle = cycle(WELCOME_WAVE_LINES)
PAYMENTS_CATEGORY_NAME_LOWER = PAYMENTS_CATEGORY_NAME.lower()
INSTRUCTIONS_CHANNEL_NAME_LOWER = INSTRUCTIONS_CHANNEL_NAME.lower()
_channel_cache: Dict[int, discord.abc.GuildChannel] = {}
_views_registered = False
_payments_group_registered = False

# ========================== HELPERS ==========================
def is_staff_member(member: discord.Member) -> bool:
    if member.guild_permissions.manage_channels or member.guild_permissions.administrator:
        return True
    if PAYMENTS_STAFF_ROLE_IDS:
        role_ids = {r.id for r in member.roles}
        return any(rid in role_ids for rid in PAYMENTS_STAFF_ROLE_IDS)
    return False


async def log_payment_event(guild: discord.Guild, text: str) -> None:
    if not PAYMENTS_LOG_CHANNEL_ID:
        return
    channel = guild.get_channel(PAYMENTS_LOG_CHANNEL_ID)
    if channel is None:
        try:
            channel = await bot.fetch_channel(PAYMENTS_LOG_CHANNEL_ID)
        except Exception:
            return
    if isinstance(channel, discord.TextChannel):
        try:
            await channel.send(text)
        except Exception:
            pass


def _get_cached_channel(guild: discord.Guild, channel_id: int) -> Optional[discord.abc.GuildChannel]:
    channel = _channel_cache.get(channel_id)
    if channel is not None and channel.guild.id == guild.id:
        return channel
    channel = guild.get_channel(channel_id)
    if channel is not None:
        _channel_cache[channel_id] = channel
    return channel


async def _fetch_and_cache_channel(channel_id: int) -> Optional[discord.abc.GuildChannel]:
    try:
        channel = await bot.fetch_channel(channel_id)
    except Exception:
        return None
    _channel_cache[channel_id] = channel
    return channel


async def get_payments_category(guild: discord.Guild) -> Optional[discord.CategoryChannel]:
    if PAYMENTS_CATEGORY_ID:
        cat = _get_cached_channel(guild, PAYMENTS_CATEGORY_ID)
        if isinstance(cat, discord.CategoryChannel):
            return cat
        fetched = await _fetch_and_cache_channel(PAYMENTS_CATEGORY_ID)
        if isinstance(fetched, discord.CategoryChannel):
            return fetched
        return None

    for c in guild.categories:
        if c.name.lower() == PAYMENTS_CATEGORY_NAME_LOWER:
            return c
    return None


async def get_instructions_channel(guild: discord.Guild) -> Optional[discord.TextChannel]:
    if INSTRUCTIONS_CHANNEL_ID:
        ch = _get_cached_channel(guild, INSTRUCTIONS_CHANNEL_ID)
        if isinstance(ch, discord.TextChannel):
            return ch
        fetched = await _fetch_and_cache_channel(INSTRUCTIONS_CHANNEL_ID)
        if isinstance(fetched, discord.TextChannel):
            return fetched
        return None

    category = await get_payments_category(guild)
    if category:
        for ch in category.text_channels:
            if ch.name.lower() == INSTRUCTIONS_CHANNEL_NAME_LOWER:
                return ch

    for ch in guild.text_channels:
        if ch.name.lower() == INSTRUCTIONS_CHANNEL_NAME_LOWER:
            return ch
    return None


def build_ticket_channel_name(user: discord.abc.User) -> str:
    base = user.name.lower().replace(" ", "-")
    base = "".join(ch for ch in base if ch.isalnum() or ch == "-")[:18] or "creator"
    short = str(user.id)[-4:]
    return f"pay-{base}-{short}"


def build_welcome_embed(member: discord.Member) -> discord.Embed:
    embed = discord.Embed(
        title=f"{member.display_name} Welcome to the Rainbow Nutrients Affiliate Community",
        description=(
            f"{member.mention} {WELCOME_MESSAGE}\n\n"
            "Start by introducing yourself, then head to the onboarding channel to learn how to "
            "request your sample, explore content ideas, and access the tools to kick off your "
            "Rainbow Nutrients journey."
        ),
        color=discord.Color.orange(),
    )
    embed.add_field(
        name="Introduce Yourself",
        value=f"Say hello in <#{INTRODUCTIONS_CHANNEL_ID}> so the team can meet you.",
        inline=False,
    )
    embed.add_field(
        name="Get Started",
        value=(
            f"Head over to <#{LETS_GET_STARTED_CHANNEL_ID}> to learn how to request your sample "
            "and access the onboarding resources."
        ),
        inline=False,
    )
    embed.set_footer(text=f"Welcome to the server, {member.display_name}!")
    embed.set_thumbnail(url=member.display_avatar.url)
    if WELCOME_MEDIA_PATH.exists():
        embed.set_image(url=f"attachment://{WELCOME_MEDIA_PATH.name}")
    return embed


def build_welcome_wave_embed(greeter: discord.Member, newcomer: discord.Member) -> discord.Embed:
    embed = discord.Embed(
        description=f"{greeter.mention} waves hello to {newcomer.mention}.",
        color=discord.Color.gold(),
    )
    embed.set_author(
        name=f"{greeter.display_name} sent a welcome wave",
        icon_url=greeter.display_avatar.url,
    )
    embed.add_field(name="Signal Boost", value=next(_welcome_wave_line_cycle), inline=False)
    embed.set_footer(text=f"Welcome aboard, {newcomer.display_name}.")
    if WELCOME_WAVE_GIF_URLS:
        embed.set_image(url=random.choice(WELCOME_WAVE_GIF_URLS))
    return embed


def build_welcome_button_label(display_name: str) -> str:
    safe_name = " ".join(display_name.split()) or "them"
    label = f'Welcome "{safe_name}" into the server'
    return label[:80]


def _record_welcome_message(message_id: int, member_id: int) -> None:
    message_key = str(message_id)
    STATE["welcome_member_by_message"][message_key] = str(member_id)
    STATE["welcome_wavers_by_message"][message_key] = []
    STATE["welcome_wave_reply_by_message"].pop(message_key, None)
    _save_state(STATE)


def _cleanup_welcome_state(message_id: int) -> None:
    message_key = str(message_id)
    STATE["welcome_member_by_message"].pop(message_key, None)
    STATE["welcome_wavers_by_message"].pop(message_key, None)
    STATE["welcome_wave_reply_by_message"].pop(message_key, None)
    _save_state(STATE)


async def _resolve_newcomer(guild: discord.Guild, message_id: int) -> Optional[discord.Member]:
    member_id = STATE["welcome_member_by_message"].get(str(message_id))
    if not member_id:
        return None

    member = guild.get_member(int(member_id))
    if member is not None:
        return member

    try:
        return await guild.fetch_member(int(member_id))
    except Exception:
        return None


async def send_welcome_wave(interaction: discord.Interaction) -> None:
    if not interaction.guild or not interaction.channel or not interaction.message:
        await interaction.response.send_message("This wave only works in the server welcome post.", ephemeral=True)
        return

    greeter = interaction.user
    if not isinstance(greeter, discord.Member):
        greeter = interaction.guild.get_member(interaction.user.id)
    if not isinstance(greeter, discord.Member):
        await interaction.response.send_message("I could not verify your server membership.", ephemeral=True)
        return

    welcome_message_id = interaction.message.id
    newcomer = await _resolve_newcomer(interaction.guild, welcome_message_id)
    if newcomer is None:
        _cleanup_welcome_state(welcome_message_id)
        await interaction.response.send_message("This welcome post is no longer active.", ephemeral=True)
        return

    if greeter.id == newcomer.id:
        await interaction.response.send_message("You are already starring in this welcome post.", ephemeral=True)
        return

    message_key = str(welcome_message_id)
    waved_user_ids = STATE["welcome_wavers_by_message"].setdefault(message_key, [])
    greeter_id = str(greeter.id)
    if greeter_id in waved_user_ids:
        await interaction.response.send_message(
            f"You already waved at {newcomer.display_name}.",
            ephemeral=True,
        )
        return

    previous_reply_id = STATE["welcome_wave_reply_by_message"].get(message_key)
    if previous_reply_id and isinstance(interaction.channel, discord.TextChannel):
        try:
            previous_reply = await interaction.channel.fetch_message(int(previous_reply_id))
            await previous_reply.delete()
        except Exception:
            pass

    if not isinstance(interaction.channel, discord.TextChannel):
        await interaction.response.send_message("This wave only works in a text channel.", ephemeral=True)
        return

    try:
        await interaction.response.defer()
        reply_message = await interaction.channel.send(
            embed=build_welcome_wave_embed(greeter, newcomer),
            reference=interaction.message.to_reference(fail_if_not_exists=False),
            mention_author=False,
        )
    except Exception:
        if not interaction.response.is_done():
            await interaction.response.send_message("I could not send the welcome wave.", ephemeral=True)
        else:
            await interaction.followup.send("I could not send the welcome wave.", ephemeral=True)
        return

    waved_user_ids.append(greeter_id)
    STATE["welcome_wave_reply_by_message"][message_key] = str(reply_message.id)
    _save_state(STATE)


async def _delete_channel_later(channel: discord.TextChannel, closer: discord.Member) -> None:
    await asyncio.sleep(max(1, int(AUTO_DELETE_DELAY_SECONDS)))
    try:
        await channel.delete(reason=f"Payment ticket closed by {closer}")
    except Exception:
        pass


# ========================== VIEWS ==========================
class PaymentsPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Get Payment",
        style=discord.ButtonStyle.success,
        custom_id="rn_payments_open_ticket",
    )
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild or not interaction.user:
            await interaction.response.send_message("This can only be used in a server.", ephemeral=True)
            return

        guild = interaction.guild
        user = interaction.user

        category = await get_payments_category(guild)
        if category is None:
            await interaction.response.send_message(
                "Payments category not found. Ask an admin to create a category named payments.",
                ephemeral=True,
            )
            return

        if ALLOW_ONE_OPEN_TICKET_PER_CREATOR:
            existing_channel_id = STATE["open_payment_ticket_by_user"].get(str(user.id))
            if existing_channel_id:
                existing = guild.get_channel(int(existing_channel_id))
                if isinstance(existing, discord.TextChannel):
                    await interaction.response.send_message(
                        f"You already have an open payment ticket: {existing.mention}",
                        ephemeral=True,
                    )
                    return
                STATE["open_payment_ticket_by_user"].pop(str(user.id), None)
                _save_state(STATE)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
        }

        overwrites[user] = discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            attach_files=True,
            embed_links=True,
        )

        bot_member = guild.me
        if bot_member:
            overwrites[bot_member] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True,
                manage_messages=True,
            )

        for rid in PAYMENTS_STAFF_ROLE_IDS:
            role = guild.get_role(rid)
            if role:
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    manage_channels=True,
                    manage_messages=True,
                )

        if not PAYMENTS_STAFF_ROLE_IDS:
            for role in guild.roles:
                if role.permissions.manage_channels or role.permissions.administrator:
                    overwrites[role] = discord.PermissionOverwrite(
                        view_channel=True,
                        send_messages=True,
                        read_message_history=True,
                        manage_channels=True,
                        manage_messages=True,
                    )

        channel_name = build_ticket_channel_name(user)

        try:
            ticket_channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason="Payment ticket opened",
            )
        except discord.Forbidden:
            await interaction.response.send_message(
                "I do not have permission to create channels. Give me Manage Channels permission.",
                ephemeral=True,
            )
            return
        except Exception:
            await interaction.response.send_message("Failed to create the ticket channel.", ephemeral=True)
            return

        STATE["open_payment_ticket_by_user"][str(user.id)] = str(ticket_channel.id)
        STATE["payment_ticket_creator_by_channel"][str(ticket_channel.id)] = str(user.id)
        _save_state(STATE)

        await interaction.response.send_message(
            f"Ticket created: {ticket_channel.mention}",
            ephemeral=True,
        )

        try:
            await ticket_channel.send(
                f"{user.mention} welcome. A staff member will help you here.\n\n{TICKET_OPEN_MESSAGE}",
                view=PaymentTicketCloseView(),
            )
        except Exception:
            pass

        await log_payment_event(
            guild,
            f"Opened payment ticket {ticket_channel.mention} for {user.mention} (id {user.id})",
        )


class WelcomeWaveView(discord.ui.View):
    def __init__(self, newcomer_name: str = "them"):
        super().__init__(timeout=None)
        button = discord.ui.Button(
            label=build_welcome_button_label(newcomer_name),
            style=discord.ButtonStyle.secondary,
            custom_id="rn_welcome_wave",
            emoji="\N{WAVING HAND SIGN}",
        )
        button.callback = self.wave_hello
        self.add_item(button)

    async def wave_hello(self, interaction: discord.Interaction):
        await send_welcome_wave(interaction)


class PaymentTicketCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Close Ticket",
        style=discord.ButtonStyle.danger,
        custom_id="rn_payments_close_ticket",
    )
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild or not interaction.user or not interaction.channel:
            await interaction.response.send_message("Cannot close this ticket here.", ephemeral=True)
            return

        member = interaction.user
        if isinstance(member, discord.User):
            member = interaction.guild.get_member(member.id)

        if not isinstance(member, discord.Member) or not is_staff_member(member):
            await interaction.response.send_message("Only staff can close this ticket.", ephemeral=True)
            return

        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("This is not a ticket channel.", ephemeral=True)
            return

        try:
            await interaction.response.send_message("Closing ticket...", ephemeral=True)
        except Exception:
            pass

        creator_id_to_clear = STATE["payment_ticket_creator_by_channel"].pop(str(channel.id), None)
        if creator_id_to_clear:
            STATE["open_payment_ticket_by_user"].pop(creator_id_to_clear, None)
        _save_state(STATE)

        await log_payment_event(
            interaction.guild,
            f"Closed payment ticket {channel.mention} by {member.mention}",
        )

        try:
            await channel.send(f"Ticket closed by {member.mention}.")
        except Exception:
            pass

        if AUTO_DELETE_CLOSED_TICKETS:
            asyncio.create_task(_delete_channel_later(channel, member))
        else:
            try:
                await channel.set_permissions(interaction.guild.default_role, view_channel=False)
            except Exception:
                pass


# ========================== SLASH COMMANDS ==========================
payments_group = app_commands.Group(name="payments", description="Payments ticket commands")


@payments_group.command(name="setup", description="Post the payments instructions panel with the button.")
@app_commands.checks.has_permissions(manage_guild=True)
async def payments_setup(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("Use this in a server.", ephemeral=True)
        return

    guild = interaction.guild
    channel = await get_instructions_channel(guild)
    if channel is None:
        await interaction.response.send_message(
            "Instructions channel not found. Ask an admin to create channel instructions in payments category.",
            ephemeral=True,
        )
        return

    view = PaymentsPanelView()

    try:
        msg = await channel.send(PAYMENTS_PANEL_MESSAGE, view=view)
    except discord.Forbidden:
        await interaction.response.send_message(
            "I cannot send messages in the instructions channel. Fix my permissions.",
            ephemeral=True,
        )
        return
    except Exception:
        await interaction.response.send_message("Failed to post the panel.", ephemeral=True)
        return

    STATE["payments_panel_message_id"] = int(msg.id)
    _save_state(STATE)

    await interaction.response.send_message(
        f"Payments panel posted in {channel.mention}.",
        ephemeral=True,
    )


@payments_setup.error
async def payments_setup_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        await interaction.response.send_message("You need Manage Server to run this.", ephemeral=True)
        return
    await interaction.response.send_message("Command failed.", ephemeral=True)


# ========================== EVENTS ==========================
@bot.event
async def on_ready():
    global _payments_group_registered, _views_registered

    if not _payments_group_registered:
        bot.tree.add_command(payments_group)
        _payments_group_registered = True

    if not _views_registered:
        bot.add_view(PaymentsPanelView())
        bot.add_view(PaymentTicketCloseView())
        bot.add_view(WelcomeWaveView())
        _views_registered = True

    try:
        await bot.tree.sync()
    except Exception:
        pass

    print(f"Logged in as {bot.user} (id {bot.user.id})")


@bot.event
async def on_member_join(member: discord.Member):
    if member.bot:
        return
    channel = _get_cached_channel(member.guild, WELCOME_CHANNEL_ID)
    if channel is None:
        channel = await _fetch_and_cache_channel(WELCOME_CHANNEL_ID)
    if isinstance(channel, discord.TextChannel):
        try:
            files = []
            if WELCOME_MEDIA_PATH.exists():
                files.append(discord.File(WELCOME_MEDIA_PATH, filename=WELCOME_MEDIA_PATH.name))
            welcome_message = await channel.send(
                embed=build_welcome_embed(member),
                files=files,
                view=WelcomeWaveView(member.display_name),
            )
            _record_welcome_message(welcome_message.id, member.id)
        except Exception:
            pass


# ========================== MAIN ==========================
if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN not set in .env")
    bot.run(TOKEN)
