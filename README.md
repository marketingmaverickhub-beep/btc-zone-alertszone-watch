# BTC Zone Alerts and Conversational Assistant

## Existing scheduled monitor

The original `watcher.py` and `.github/workflows/watch.yml` continue to provide scheduled Kraken BTC zone alerts. GitHub Actions is not a persistent Discord bot host; scheduled runs can be delayed.

## Conversational assistant (first milestone)

`discord_assistant.py` is an experimental, demo-safe first step. It accepts ordinary messages and audio voice-note attachments in a the configured `#general` channel, uses Gemini to understand clear requests to add/list/clear BTC price zones, stores zones in SQLite, and polls Kraken for zone-entry alerts.

It does not analyze a trading strategy, recommend LONG/SHORT trades, or execute trades. A voice-note attachment is not the same as a live Discord voice conversation. Live voice listening needs a maintained Discord DAVE-compatible audio receive stack and a separate compatibility test before it can be enabled.

### Run locally for development

1. Install Python 3.12 or newer.
2. Install dependencies: `python -m pip install -r requirements-assistant.txt`.
3. Set these environment variables in your host's secret manager (never commit them):
   - `DISCORD_BOT_TOKEN`: bot token from Discord Developer Portal.
   - `DISCORD_OWNER_ID`: your numeric Discord user ID.
   - `DISCORD_CHANNEL_ID`: the numeric ID of your `#general` channel.
   - `GEMINI_API_KEY`: Google AI API key.
   - Optional: `GEMINI_MODEL` (defaults to `gemini-3.5-flash-lite`), `ZONE_DB_PATH`, `POLL_SECONDS`.
4. Start with `python discord_assistant.py`.
5. In the configured `#general` channel, send a clear request such as “Watch BTC from 90,000 to 92,000 and alert me when price enters the zone.” You can attach a short voice note.

The process must stay running for chat and alerts to work. A laptop-only process stops when the laptop is off. Hosting and secret setup are a later deployment step; no credentials belong in GitHub files.

### Safety and current limits

- This first version monitors user-defined BTC price zones only. It does not treat a zone touch as a trade setup.
- Alerts use Kraken XBT/USD, not Exness pricing.
- SQLite is local to the process host. A production host needs a persistent disk or managed database.
- The bot only processes messages from `DISCORD_OWNER_ID` in the configured channel. Messages there are visible to server members.
- Discord's Message Content Intent must be enabled for this channel-based design. Do not grant Administrator or unrelated permissions.
- Review the bot's Discord app permissions and Gemini usage/cost settings before running it.
