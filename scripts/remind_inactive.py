#!/usr/bin/env python3
"""
MIZON TA'LIM — 3 kun kirmagan faol obunachilarga Telegram orqali avtomatik eslatma.
100% standart Python 3 (qo'shimcha kutubxona kerak emas).
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://thgbhvaolnbuncpcgakn.supabase.co").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "").strip()
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
WEBAPP_URL = os.environ.get("WEBAPP_URL", "").strip()
INACTIVE_DAYS = int(os.environ.get("INACTIVE_DAYS", "3"))
REMIND_COOLDOWN_DAYS = int(os.environ.get("REMIND_COOLDOWN_DAYS", "3"))
ADMIN_IDS = {"856553192"}


def sb_request(method: str, path: str, body=None):
    url = f"{SUPABASE_URL}/rest/v1/{path}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
    }
    if not SUPABASE_KEY.startswith("sb_publishable_"):
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else None


def parse_uz_date(until_str: str):
    if not until_str or until_str in ("Cheksiz", "30 kun"):
        return None
    parts = str(until_str).strip().split(".")
    if len(parts) != 3:
        return None
    try:
        return datetime(int(parts[2]), int(parts[1]), int(parts[0]), 23, 59, 59, tzinfo=timezone.utc)
    except ValueError:
        return None


def parse_iso_dt(iso_str: str):
    if not iso_str:
        return None
    try:
        s = str(iso_str).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def get_active_expiries(row: dict, now: datetime):
    tokens = row.get("vip_subjects") or []
    if isinstance(tokens, str):
        try:
            tokens = json.loads(tokens)
        except Exception:
            tokens = [x.strip() for x in tokens.split(",") if x.strip()]
    fallback_until = str(row.get("vip_until") or "").strip()
    active_dates = []
    if not tokens and row.get("is_vip"):
        tokens = ["tarix"]
    for tok in tokens:
        s = str(tok).strip()
        if not s:
            continue
        until_str = s.split("@", 1)[1].strip() if "@" in s else fallback_until
        if until_str in ("Cheksiz", "30 kun", ""):
            active_dates.append(None)
            continue
        dt = parse_uz_date(until_str)
        if dt and dt >= now:
            active_dates.append(dt)
    return active_dates


def send_telegram_reminder(chat_id: str, first_name: str, inactive_days: int, soon_exp_days=None):
    name = (first_name or "Do'stim").strip()
    extra = ""
    if soon_exp_days is not None and 0 <= soon_exp_days <= 3:
        extra = f"\n\n⏳ Obuna muddatingiz tugashiga atigi <b>{soon_exp_days} kun</b> qoldi — undan unumli foydalanib qoling!"

    text = (
        f"Assalomu alaykum, <b>{name}</b>! 👋\n\n"
        f"<b>MIZON TA'LIM</b> platformasiga <b>{inactive_days} kundan beri</b> kirmadingiz. "
        f"Faol obunangizdan kunlar o‘tib bormoqda — bugun atigi <b>15–20 daqiqa</b> vaqt ajratib, "
        f"1 ta qo‘llanma mavzusi yoki 30 talik aralash test ishlab qo‘ying! 📚🔥"
        f"{extra}"
    )
    payload = {
        "chat_id": int(chat_id) if str(chat_id).isdigit() else chat_id,
        "text": text,
        "parse_mode": "HTML",
    }
    if WEBAPP_URL:
        payload["reply_markup"] = {
            "inline_keyboard": [[
                {"text": "▶️ Tayyorgarlikni boshlash", "web_app": {"url": WEBAPP_URL}}
            ]]
        }

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except urllib.error.HTTPError as e:
        print(f"Telegram HTTP {e.code} for {chat_id}: {e.read().decode('utf-8', errors='ignore')}")
        return False
    except Exception as e:
        print(f"Telegram error for {chat_id}: {e}")
        return False


def main():
    if not SUPABASE_KEY or not BOT_TOKEN:
        print("ERROR: SUPABASE_KEY va BOT_TOKEN muhit o'zgaruvchilari to'ldirilmagan.")
        sys.exit(1)

    now = datetime.now(timezone.utc)
    offset = 0
    page_size = 500
    sent_count = 0
    checked_count = 0

    while True:
        path = (
            f"mizon_users?select=tg_id,first_name,is_vip,vip_until,vip_subjects,last_active_at,last_reminded_at"
            f"&is_vip=eq.true&order=seq_id.asc&limit={page_size}&offset={offset}"
        )
        rows = sb_request("GET", path) or []
        if not rows:
            break

        for row in rows:
            checked_count += 1
            tg_id = str(row.get("tg_id") or "").strip()
            if not tg_id or not tg_id.isdigit() or tg_id in ADMIN_IDS:
                continue

            active_dates = get_active_expiries(row, now)
            if not active_dates:
                continue

            last_active = parse_iso_dt(row.get("last_active_at"))
            if not last_active:
                continue
            inactive_days = (now - last_active).days
            if inactive_days < INACTIVE_DAYS:
                continue

            last_reminded = parse_iso_dt(row.get("last_reminded_at"))
            if last_reminded and (now - last_reminded).days < REMIND_COOLDOWN_DAYS:
                continue

            finite_dates = [d for d in active_dates if d is not None]
            soon_days = min([(d - now).days for d in finite_dates]) if finite_dates else None

            if send_telegram_reminder(tg_id, row.get("first_name"), inactive_days, soon_days):
                sent_count += 1
                try:
                    sb_request(
                        "PATCH",
                        f"mizon_users?tg_id=eq.{urllib.parse.quote(tg_id)}",
                        {"last_reminded_at": now.isoformat()},
                    )
                except Exception as e:
                    print(f"Could not update last_reminded_at for {tg_id}: {e}")

        if len(rows) < page_size:
            break
        offset += page_size

    print(f"Done. Checked active VIP rows: {checked_count}, Reminders sent: {sent_count}")


if __name__ == "__main__":
    main()
                         
