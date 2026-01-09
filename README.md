# SYUSD Price Threshold Telegram Alert

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://opensource.org/licenses/MIT)

Monitor SYUSD (Synnax Stablecoin) price on CoinGecko and receive Telegram alerts when the price crosses your configured threshold.

## Features

- 📊 Real-time price monitoring via CoinGecko public API
- 🔔 Telegram notifications when price crosses threshold
- 🔄 State machine to prevent alert spam (only notifies on first crossing)
- 📉 Hysteresis support to avoid edge-case flickering
- ⏱️ Exponential backoff for rate limiting (429 errors)
- 🛡️ Robust error handling (network, JSON parsing, missing fields)
- 🚪 Graceful shutdown with Ctrl+C
- 🕐 All logs use Asia/Singapore timezone

## Security Notice

> [!IMPORTANT]
> **This repository is safe for public GitHub.**
> - `.env` is git-ignored and will **never** be committed
> - `env.example` contains only placeholder values (no real secrets)
> - Always verify `.gitignore` includes `.env` before pushing

## Project Structure

```
CoinGecko-price-alert/
├── price_watch_syusd.py   # Main monitoring script
├── requirements.txt       # Python dependencies
├── env.example            # Environment template (safe to commit)
├── .env                   # Your local secrets (git-ignored, never committed)
├── .gitignore             # Ensures .env and other files are not tracked
└── README.md              # This file
```

## Quick Start

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/CoinGecko-price-alert.git
cd CoinGecko-price-alert
```

### 2. Create Virtual Environment

**Option A: Python venv (Standard)**
```bash
python3 -m venv venv
source venv/bin/activate
```

**Option B: uv (If installed)**
```bash
uv venv
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment

```bash
# Copy the template to create your local .env file
cp env.example .env

# Edit .env and add your Telegram credentials
nano .env
```

**Fill in the required values:**
```bash
TG_BOT_TOKEN=1234567890:ABCdefGHIjklMNOpqrsTUVwxyz
TG_CHAT_ID=123456789
```

> [!CAUTION]
> **Never commit `.env` to Git!** It contains your private Telegram bot token.
> The `.gitignore` file already excludes it, but always double-check before pushing.

### 5. Run

```bash
python price_watch_syusd.py
```

### 6. Stop

Press `Ctrl+C` to gracefully shut down.

---

## Getting Telegram Credentials

### Create a Bot

1. Open Telegram and message [@BotFather](https://t.me/BotFather)
2. Send `/newbot` and follow the prompts
3. Copy the bot token (format: `1234567890:ABCdefGHI...`)

### Get Your Chat ID

1. Start a chat with your new bot (send any message)
2. Open this URL (replace `<TOKEN>`):
   ```
   https://api.telegram.org/bot<TOKEN>/getUpdates
   ```
3. Find `"chat":{"id":123456789}` — that number is your Chat ID

---

## Configuration Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `TG_BOT_TOKEN` | ✅ | - | Telegram Bot Token |
| `TG_CHAT_ID` | ✅ | - | Telegram Chat ID |
| `THRESHOLD` | No | `0.98` | Alert threshold (USD) |
| `CHECK_INTERVAL` | No | `60` | Check interval (seconds) |
| `RESET_THRESHOLD` | No | `0.975` | Hysteresis reset point |
| `COINGECKO_API_URL` | No | (default) | API endpoint |
| `COINGECKO_IDS` | No | `syusd` | Token ID |
| `VS_CURRENCIES` | No | `usd` | Target currency |

---

## About `env.example` vs `.env`

| File | Purpose | Git Status |
|------|---------|------------|
| `env.example` | Template with placeholder values for documentation | ✅ Committed |
| `.env` | Your actual secrets (tokens, IDs) | ❌ Git-ignored |

**Workflow:**
1. `env.example` shows all available configuration options
2. Copy it to `.env` and fill in real values
3. `.env` stays local and private

---

## Testing Locally

### Verify Alert Triggers

Set threshold below current price:
```bash
# In .env:
THRESHOLD=0.50
CHECK_INTERVAL=10
```

Run the script — you should receive a Telegram message within ~10 seconds.

### Verify No Spam

Keep running after first alert. Logs should show:
```
State: ABOVE (no alert, already triggered)
```

### State Machine Explanation

```
price >= THRESHOLD
     ┌──────────────────────────────┐
     │                              ▼
 ┌───────┐                     ┌─────────┐
 │ BELOW │                     │  ABOVE  │
 └───────┘                     └─────────┘
     ▲                              │
     └──────────────────────────────┘
       price < RESET_THRESHOLD
```

- **BELOW → ABOVE**: Sends alert (once)
- **ABOVE**: No alerts until reset
- **ABOVE → BELOW**: Resets when price drops below `RESET_THRESHOLD`

---

## Troubleshooting

### Empty Response `{}` from CoinGecko

**Cause:** Missing `User-Agent` header.

**Solution:** The script includes required headers. For manual testing:
```bash
curl -H "User-Agent: Mozilla/5.0" -H "Accept: application/json" \
  "https://api.coingecko.com/api/v3/simple/price?ids=syusd&vs_currencies=usd"
```

### HTTP 429 (Rate Limited)

**What happens:** Script backs off automatically (60s → 120s → 240s..., max 1 hour).

**Solution:** Increase `CHECK_INTERVAL` to `120` or `300`.

### Telegram Message Not Received

1. Did you message your bot first? (Bots can't initiate)
2. Verify `TG_BOT_TOKEN` has no extra spaces
3. Verify `TG_CHAT_ID` is correct
4. Check script logs for API errors

### "Required environment variable not set"

1. Ensure `.env` exists: `ls -la .env`
2. Ensure values are set: `cat .env`
3. Ensure you're in the correct directory

---

## Example Output

```
2026-01-09 14:00:00 [INFO] Loading configuration from environment...
2026-01-09 14:00:00 [INFO] ============================================================
2026-01-09 14:00:00 [INFO] SYUSD Price Watcher - Configuration
2026-01-09 14:00:00 [INFO] ============================================================
2026-01-09 14:00:00 [INFO] CoinGecko API URL: https://api.coingecko.com/api/v3/simple/price
2026-01-09 14:00:00 [INFO] Token ID: syusd
2026-01-09 14:00:00 [INFO] Threshold: $0.980000
2026-01-09 14:00:00 [INFO] Reset Threshold: $0.975000
2026-01-09 14:00:00 [INFO] Check Interval: 60s
2026-01-09 14:00:00 [INFO] TG Bot Token: 12345678************************************
2026-01-09 14:00:00 [INFO] TG Chat ID: 1234*****
2026-01-09 14:00:00 [INFO] ============================================================
2026-01-09 14:00:01 [INFO] SYUSD price: $0.985000
2026-01-09 14:00:01 [INFO] Price $0.985000 crossed above threshold $0.980000, sending alert...
2026-01-09 14:00:02 [INFO] Telegram message sent successfully
2026-01-09 14:00:02 [INFO] State changed: BELOW -> ABOVE
```

---

## License

MIT
