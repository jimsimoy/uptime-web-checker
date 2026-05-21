#!/usr/bin/env python3
"""
Uptime checker for web applications and CouchDB stacks.

Behaviour
─────────
• Reads check targets from sites.txt (name|url|type per line).
• Checks every site on each run.
• Sends a Telegram alert immediately when any site goes DOWN or recovers.
• Sends a full daily summary at DAILY_REPORT_HOUR (Asia/Manila) regardless of health.
• Persists last-known status in last_status.json so state changes are detected
  across runs (survives server reboots).

Typical cron usage (every 5 minutes):
  */5 * * * * /path/to/venv/bin/python3 /path/to/uptime-checker.py >> /var/log/uptime-checker.log 2>&1

Author: Jan Ivan Simoy <jimsimoy@gmail.com>
"""

import json
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

SCRIPT_DIR  = Path(__file__).parent.resolve()
SITES_FILE  = SCRIPT_DIR / "sites.txt"
STATUS_FILE = SCRIPT_DIR / "last_status.json"
ENV_FILE    = SCRIPT_DIR / ".env"

MANILA_TZ = timezone(timedelta(hours=8))


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def load_env(path: Path) -> dict:
    env = {}
    if not path.is_file():
        return env
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip().strip("\"'")
    return env


_env = load_env(ENV_FILE)

TELEGRAM_BOT_TOKEN  = _env.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID    = _env.get("TELEGRAM_CHAT_ID", "")
ALERT_TITLE         = _env.get("ALERT_TITLE", "[Uptime Checker]")
DAILY_REPORT_HOUR   = int(_env.get("DAILY_REPORT_HOUR", 7))
DAILY_REPORT_WINDOW = int(_env.get("DAILY_REPORT_WINDOW", 5))
TIMEOUT             = int(_env.get("TIMEOUT", 10))


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------

def send_telegram(message: str) -> None:
    url  = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    body = json.dumps({
        "chat_id":    TELEGRAM_CHAT_ID,
        "text":       message,
        "parse_mode": "HTML",
    }).encode()
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(req, timeout=15)


# ---------------------------------------------------------------------------
# Health checks
# ---------------------------------------------------------------------------

def check_website(url: str) -> tuple:
    """GET url — ok if response code < 500."""
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "UptimeChecker/1.0"}
        )
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status < 500, f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        return exc.code < 500, f"HTTP {exc.code}"
    except Exception as exc:
        return False, str(exc)[:100]


def check_couchdb(url: str) -> tuple:
    """GET / — ok if response contains couchdb:Welcome."""
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "UptimeChecker/1.0"}
        )
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.loads(resp.read())
            ok   = data.get("couchdb") == "Welcome"
            ver  = data.get("version", "?")
            return ok, f"CouchDB {ver}" if ok else "unexpected response"
    except Exception as exc:
        return False, str(exc)[:100]


# ---------------------------------------------------------------------------
# Sites list
# ---------------------------------------------------------------------------

def load_sites() -> list:
    sites = []
    if not SITES_FILE.is_file():
        return sites
    for raw in SITES_FILE.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|")
        if len(parts) != 3:
            continue
        name, url, kind = (p.strip() for p in parts)
        sites.append({"name": name, "url": url, "type": kind})
    return sites


# ---------------------------------------------------------------------------
# Persistent status
# ---------------------------------------------------------------------------

def load_last_status() -> dict:
    if STATUS_FILE.is_file():
        try:
            return json.loads(STATUS_FILE.read_text())
        except Exception:
            pass
    return {}


def save_status(status: dict) -> None:
    STATUS_FILE.write_text(json.dumps(status, indent=2))


# ---------------------------------------------------------------------------
# Report builders
# ---------------------------------------------------------------------------

def _icon(ok: bool) -> str:
    return "✅" if ok else "🔴"


def build_daily_report(results: list, now_manila: datetime) -> str:
    all_ok   = all(r["ok"] for r in results)
    headline = f"{ALERT_TITLE} ✅ <b>Daily Uptime Report — All Systems Healthy</b>" if all_ok \
               else f"{ALERT_TITLE} ⚠️ <b>Daily Uptime Report — Issues Detected</b>"

    lines = [
        headline,
        f'📅 {now_manila.strftime("%A, %B %d %Y  %I:%M %p")} (Manila)\n',
    ]

    websites = [r for r in results if r["type"] == "website"]
    if websites:
        lines.append("🌐 <b>Websites</b>")
        for r in websites:
            lines.append(f'  {_icon(r["ok"])} {r["name"]}   <i>{r["detail"]}</i>')
        lines.append("")

    dbs = [r for r in results if r["type"] == "couchdb"]
    if dbs:
        lines.append("🗄 <b>CouchDB Stacks</b>")
        for r in dbs:
            lines.append(f'  {_icon(r["ok"])} {r["name"]}   <i>{r["detail"]}</i>')

    if not all_ok:
        down = [r["name"] for r in results if not r["ok"]]
        lines.append(f'\n🔴 Down: {", ".join(down)}')

    return "\n".join(lines)


def build_alert(transitions: list) -> str:
    lines = [f"⚠️ {ALERT_TITLE} <b>Uptime Alert</b>\n"]
    for name, url, went_down, detail in transitions:
        if went_down:
            lines.append(f'🔴 <b>{name}</b> is DOWN\n   {url}\n   {detail}')
        else:
            lines.append(f'✅ <b>{name}</b> recovered\n   {url}')
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("ERROR: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set in .env",
              file=sys.stderr)
        sys.exit(1)

    sites = load_sites()
    if not sites:
        print("ERROR: No sites configured in sites.txt", file=sys.stderr)
        sys.exit(1)

    now_manila = datetime.now(MANILA_TZ)
    is_daily   = (now_manila.hour == DAILY_REPORT_HOUR
                  and now_manila.minute < DAILY_REPORT_WINDOW)

    last_status    = load_last_status()
    current_status: dict = {}
    results: list        = []

    # ── Run checks ──────────────────────────────────────────────────────────
    for site in sites:
        name = site["name"]
        url  = site["url"]
        kind = site["type"]

        ok, detail = check_couchdb(url) if kind == "couchdb" else check_website(url)

        current_status[name] = ok
        results.append({"name": name, "url": url, "type": kind, "ok": ok, "detail": detail})
        print(f"[{'UP  ' if ok else 'DOWN'}] {name:30s} {detail}")

    # ── Detect state changes & alert ────────────────────────────────────────
    transitions = []
    for r in results:
        name   = r["name"]
        was_ok = last_status.get(name)
        now_ok = r["ok"]
        if was_ok is None:
            continue                          # first run — record baseline, no alert
        if was_ok and not now_ok:
            transitions.append((name, r["url"], True,  r["detail"]))
        elif not was_ok and now_ok:
            transitions.append((name, r["url"], False, r["detail"]))

    if transitions:
        try:
            send_telegram(build_alert(transitions))
            print(f"Alert sent: {len(transitions)} transition(s)")
        except Exception as exc:
            print(f"WARNING: failed to send alert — {exc}", file=sys.stderr)

    # ── Daily report ─────────────────────────────────────────────────────────
    if is_daily:
        try:
            send_telegram(build_daily_report(results, now_manila))
            print("Daily report sent.")
        except Exception as exc:
            print(f"WARNING: failed to send daily report — {exc}", file=sys.stderr)

    # ── Persist status ───────────────────────────────────────────────────────
    save_status(current_status)


if __name__ == "__main__":
    main()
