# Onboarding ticket channels

Added 2026-12-13, ported from `pet-labs-bot` (same behaviour as PetLab's).

## What it does

When someone joins the Rainbow Nutrients server, the bot:

1. Finds or creates the category **Creator Onboarding** (hidden from `@everyone`).
2. Creates `welcome-<username>` in it. The topic holds `(ID: <member id>)`, which is how an existing channel is found, so a rejoin reuses it.
3. Lets only the member, the bot and the **Admin** role (`1356730364566962451`) see it. On 2026-12-13 Admin was Zain, Andrew, Brody, Frhaan, Steven and Moiz.
4. Posts `@member Welcome` with the "Welcome to your VIP Creator Channel" embed, then "Hey! Welcome to your VIP channel! Do you have our products??".
5. Never blocks the public welcome in the welcome channel; a failure is only logged.

It is separate from the TAP category "creator tickets" (`1356730365582250139`), which still gets the TAP message on every channel created there.

## Files

| File | Role |
|---|---|
| `tickets.py` | Category, channel, permissions, messages (edit text and staff here) |
| `bot.py` | Calls `create_ticket` in `on_member_join` |
| `scripts/test_ticket.py` | `.venv/bin/python scripts/test_ticket.py <user_id>` makes a ticket on demand |

## Operating it

- **Turn off:** add `TICKETS_ENABLED=false` to `~/Rainbow-Nutrients-Bot/.env` on the server, then `sudo systemctl restart rainbow-bot`. It is on by default.
- **Check:** `journalctl -u rainbow-bot -n 50`; look for `Ticket ready for` or `Failed to create ticket for`.
- **Test channel:** `#welcome-moiz-devs` was made on 2026-12-13 to test; delete it when you like.

## Not built yet

- A Close button, and cleanup of old channels.
