# uptime-web-checker

A lightweight Python uptime monitor for web applications and CouchDB stacks.
Runs via cron, sends Telegram alerts on state changes, and delivers a daily summary report.

**Author:** Jan Ivan Simoy &lt;jimsimoy@gmail.com&gt;

---

## Features

- Monitors any number of HTTP/HTTPS websites and CouchDB instances
- Sends an immediate Telegram alert when a site goes **down** or **recovers**
- Sends a daily summary report at a configurable hour (default: 7 AM)
- Persists last-known status in `last_status.json` — survives reboots, no false alerts on restart
- Zero third-party dependencies — uses Python stdlib only

---

## Requirements

- Python 3.8+
- A [Telegram bot](https://core.telegram.org/bots#how-do-i-create-a-bot) with a token and a chat ID

---

## Installation

```bash
git clone https://github.com/your-username/uptime-web-checker.git
cd uptime-web-checker

python3 -m venv venv
# No pip packages needed — stdlib only
```

---

## Configuration

### 1. Environment variables

Copy the sample and fill in your values:

```bash
cp .env.sample .env
```

| Variable             | Description                                          | Default           |
|----------------------|------------------------------------------------------|-------------------|
| `TELEGRAM_BOT_TOKEN` | Your Telegram bot token                              | *(required)*      |
| `TELEGRAM_CHAT_ID`   | Chat or group ID to send alerts to                   | *(required)*      |
| `ALERT_TITLE`        | Prefix shown in every Telegram message               | `[Uptime Checker]`|
| `DAILY_REPORT_HOUR`  | Hour (0–23, local server time → Asia/Manila assumed) | `7`               |
| `DAILY_REPORT_WINDOW`| Minutes after the hour during which the daily report fires | `5`         |
| `TIMEOUT`            | HTTP request timeout in seconds                      | `10`              |

### 2. Sites list

Copy the sample and add your targets:

```bash
cp sites.sample.txt sites.txt
```

Each line follows the format `name|url|type`:

| Type      | Check logic                                        |
|-----------|----------------------------------------------------|
| `website` | GET request — OK if response code is < 500         |
| `couchdb` | GET `/` — OK if response contains `{"couchdb":"Welcome"}` |

---

## Usage

### Run manually

```bash
./venv/bin/python3 uptime-checker.py
```

### Schedule with cron (every 5 minutes)

```cron
*/5 * * * * /path/to/venv/bin/python3 /path/to/uptime-checker.py >> /var/log/uptime-checker.log 2>&1
```

---

## File structure

```
uptime-web-checker/
├── uptime-checker.py    # Main script
├── sites.txt            # Your check targets (gitignored)
├── sites.sample.txt     # Example sites list
├── .env                 # Your credentials and settings (gitignored)
├── .env.sample          # Example .env
├── last_status.json     # Persisted state (gitignored, auto-created)
└── venv/                # Python virtual environment (gitignored)
```

---

## License

MIT
