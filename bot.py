import asyncio
import os
import random
import re
from pathlib import Path
from typing import Optional, Dict, Tuple
from itertools import cycle

import discord
from discord.ext import commands
from dotenv import load_dotenv
import gspread
from google.oauth2.service_account import Credentials

from welcome_wave_gifs import WELCOME_WAVE_GIF_URLS
from tickets import create_ticket, tickets_enabled

# ========================== CONFIG (EDIT THESE) ==========================
# Optional: welcome feature
WELCOME_CHANNEL_ID = 1356730364566962454
LETS_GET_STARTED_CHANNEL_ID = 1356730364566962455
INTRODUCTIONS_CHANNEL_ID = 1433865371080986687

# New channel onboarding
TAP_CATEGORY_ID = 1356730365582250139

# Payments panel
PAYMENTS_PANEL_CHANNEL_ID = 1495145808528543935
GOOGLE_CREDENTIALS_FILE = "google_credentials.json"
GOOGLE_SHEET_TAB = "Payments"  # name of the tab in the sheet

WELCOME_MEDIA_PATH = Path("Welcome.gif")

TAP_ONBOARDING_MESSAGE = """\
Hello

How to join our Agency Campaign (TAP):

Click the link below on your mobile phone to open the campaign in TikTok.
You will see the products with our exclusive 30% commission rate.
Tap "Add" or "Add All" to pull them into your showcase.
⚠️ IMPORTANT: You might see a "Get Sample" button. Please ignore it! Since you already have the product, you just need to click "Add" so the 30% rate attaches to your account.
Once added: When you post your next video, make sure to tag the new version of the product from your showcase to ensure the 30% tracks! and remove the old version of the product.

https://affiliate-us.tiktok.com/api/v1/share/AJgC16wQvlxb

Regarding Growi:
Here is the growi link, This allows us to track your posts and keep everything structured. DM me directly if you have any questions regarding growi.

https://growi.io/o/rainbow-nutrients-ff79fb6d/c/12782?language=en&method=username

welcome in - glad to have you here!\
"""

# ========================== SETUP ==========================
load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID")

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

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.messages = True

bot = commands.Bot(command_prefix="!", intents=intents)

_welcome_wave_line_cycle = cycle(WELCOME_WAVE_LINES)
_channel_cache: Dict[int, discord.abc.GuildChannel] = {}
_views_registered = False
_commands_synced = False
_sheet = None

# ========================== GOOGLE SHEETS ==========================

def get_sheet():
    global _sheet
    if _sheet is not None:
        return _sheet
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    creds = Credentials.from_service_account_file(GOOGLE_CREDENTIALS_FILE, scopes=scopes)
    client = gspread.authorize(creds)
    _sheet = client.open_by_key(GOOGLE_SHEET_ID).worksheet(GOOGLE_SHEET_TAB)
    return _sheet


def append_payment_row(timestamp: str, name: str, retainer_link: str, notes: str) -> None:
    sheet = get_sheet()
    sheet.append_row([timestamp, name, retainer_link, notes])


# ========================== HELPERS ==========================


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


def build_welcome_wave_embed(
    greeter: discord.Member, newcomer_mention: str, newcomer_name: str
) -> discord.Embed:
    embed = discord.Embed(
        description=f"{greeter.mention} waves hello to {newcomer_mention}.",
        color=discord.Color.gold(),
    )
    embed.set_author(
        name=f"{greeter.display_name} sent a welcome wave",
        icon_url=greeter.display_avatar.url,
    )
    embed.add_field(name="Signal Boost", value=next(_welcome_wave_line_cycle), inline=False)
    embed.set_footer(text=f"Welcome aboard, {newcomer_name}.")
    if WELCOME_WAVE_GIF_URLS:
        embed.set_image(url=random.choice(WELCOME_WAVE_GIF_URLS))
    return embed


def build_welcome_button_label(display_name: str) -> str:
    safe_name = " ".join(display_name.split()) or "them"
    label = f'Welcome "{safe_name}" into the server'
    return label[:80]


def _extract_newcomer_from_welcome_message(
    guild: discord.Guild, message: discord.Message
) -> Tuple[Optional[discord.Member], str, str]:
    if message.embeds:
        description = message.embeds[0].description or ""
        match = re.search(r"<@!?(\d+)>", description)
        if match:
            member_id = int(match.group(1))
            member = guild.get_member(member_id)
            if isinstance(member, discord.Member):
                return member, member.mention, member.display_name
            return None, f"<@{member_id}>", "the newcomer"

    return None, "the newcomer", "the newcomer"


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

    newcomer, newcomer_mention, newcomer_name = _extract_newcomer_from_welcome_message(
        interaction.guild, interaction.message
    )
    if newcomer is not None and greeter.id == newcomer.id:
        await interaction.response.send_message("You are already starring in this welcome post.", ephemeral=True)
        return

    if not isinstance(interaction.channel, discord.TextChannel):
        await interaction.response.send_message("This wave only works in a text channel.", ephemeral=True)
        return

    try:
        await interaction.response.defer()
        await interaction.channel.send(
            embed=build_welcome_wave_embed(greeter, newcomer_mention, newcomer_name),
            reference=interaction.message.to_reference(fail_if_not_exists=False),
            mention_author=False,
        )
    except Exception:
        if not interaction.response.is_done():
            await interaction.response.send_message("I could not send the welcome wave.", ephemeral=True)
        else:
            await interaction.followup.send("I could not send the welcome wave.", ephemeral=True)
        return


# ========================== VIEWS ==========================
class PaymentFormModal(discord.ui.Modal, title="Submit Payment Entry"):
    name = discord.ui.TextInput(label="Name", placeholder="Full name of the affiliate")
    retainer_link = discord.ui.TextInput(label="Retainer Link", placeholder="https://...")
    notes = discord.ui.TextInput(label="Notes", style=discord.TextStyle.paragraph, required=False)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        from datetime import datetime, timezone
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        try:
            await asyncio.to_thread(
                append_payment_row,
                timestamp,
                str(self.name),
                str(self.retainer_link),
                str(self.notes),
            )
            msg = await interaction.followup.send("Entry added to the sheet.", ephemeral=True)
            await asyncio.sleep(10)
            await msg.delete()
        except Exception as e:
            await interaction.followup.send(f"Failed to save: {e}", ephemeral=True)


class PaymentPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Submit Payment Entry", style=discord.ButtonStyle.primary,
                       custom_id="rn_payment_entry", emoji="💳")
    async def open_form(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Staff only.", ephemeral=True)
            return
        await interaction.response.send_modal(PaymentFormModal())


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


# ========================== EVENTS ==========================
@bot.event
async def on_ready():
    global _views_registered, _commands_synced

    if not _views_registered:
        bot.add_view(WelcomeWaveView())
        bot.add_view(PaymentPanelView())
        _views_registered = True

    if not _commands_synced:
        try:
            guild = discord.Object(id=1356730364566962449)
            bot.tree.copy_global_to(guild=guild)
            await bot.tree.sync(guild=guild)
            bot.tree.clear_commands(guild=None)
            await bot.tree.sync()
            _commands_synced = True
        except Exception:
            pass

    print(f"Logged in as {bot.user} (id {bot.user.id})")


@bot.event
async def on_guild_channel_create(channel: discord.abc.GuildChannel):
    if not isinstance(channel, discord.TextChannel):
        return
    if channel.category_id != TAP_CATEGORY_ID:
        return
    try:
        await channel.send(TAP_ONBOARDING_MESSAGE)
    except Exception:
        pass


@bot.event
async def on_member_join(member: discord.Member):
    if member.bot:
        return
    # Private onboarding channel; a failure here never blocks the public welcome.
    if tickets_enabled():
        try:
            ticket = await create_ticket(member)
            print(f"Ticket ready for {member.name}: #{ticket.name}", flush=True)
        except Exception as exc:
            print(f"Failed to create ticket for {member.name}: {exc!r}", flush=True)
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
        except Exception:
            pass


# ========================== COMMANDS ==========================
@bot.tree.command(name="payments_setup", description="Post the payment entry panel (admin only)")
@discord.app_commands.checks.has_permissions(administrator=True)
async def payments_setup(interaction: discord.Interaction):
    channel = bot.get_channel(PAYMENTS_PANEL_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        await interaction.response.send_message("Panel channel not found.", ephemeral=True)
        return
    embed = discord.Embed(
        title="Payment Entry",
        description="Click the button below to log a new payment entry to Google Sheets.",
        color=discord.Color.green(),
    )
    await channel.send(embed=embed, view=PaymentPanelView())
    await interaction.response.send_message("Panel posted.", ephemeral=True)


# ========================== MAIN ==========================
if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN not set in .env")
    bot.run(TOKEN)
