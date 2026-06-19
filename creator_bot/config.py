from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class BotConfig:
    telegram_bot_token: str
    google_spreadsheet_id: str
    google_service_account_file: Path
    apps_script_webapp_url: str
    apps_script_secret: str
    admin_telegram_ids: set[int]
    owner_telegram_username: str
    owner_notify_chat_id: str
    posts_source_sheet: str
    auto_sync_interval_minutes: int
    timezone: str


def _parse_admin_ids(value: str) -> set[int]:
    ids: set[int] = set()
    for raw_item in value.split(","):
        item = raw_item.strip()
        if not item:
            continue
        ids.add(int(item))
    return ids


def load_config() -> BotConfig:
    load_dotenv()

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    spreadsheet_id = os.getenv("GOOGLE_SPREADSHEET_ID", "").strip()
    service_account_file = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip()
    apps_script_webapp_url = os.getenv("APPS_SCRIPT_WEBAPP_URL", "").strip()
    apps_script_secret = os.getenv("APPS_SCRIPT_SECRET", "").strip()
    timezone = os.getenv("TIMEZONE", "Asia/Yekaterinburg").strip()
    admin_ids = _parse_admin_ids(os.getenv("ADMIN_TELEGRAM_IDS", ""))
    owner_username = os.getenv("OWNER_TELEGRAM_USERNAME", "DEF325").strip().lstrip("@")
    owner_notify_chat_id = os.getenv("OWNER_NOTIFY_CHAT_ID", "").strip()
    posts_source_sheet = os.getenv("POSTS_SOURCE_SHEET", "").strip()
    auto_sync_interval_minutes = int(os.getenv("AUTO_SYNC_INTERVAL_MINUTES", "60").strip() or "0")

    missing = []
    if not token:
        missing.append("TELEGRAM_BOT_TOKEN")
    if not spreadsheet_id:
        missing.append("GOOGLE_SPREADSHEET_ID")
    if not service_account_file and not apps_script_webapp_url:
        missing.append("GOOGLE_SERVICE_ACCOUNT_FILE")
    if apps_script_webapp_url and not apps_script_secret:
        missing.append("APPS_SCRIPT_SECRET")

    if missing:
        joined = ", ".join(missing)
        raise RuntimeError(f"Missing required environment variables: {joined}")

    return BotConfig(
        telegram_bot_token=token,
        google_spreadsheet_id=spreadsheet_id,
        google_service_account_file=Path(service_account_file),
        apps_script_webapp_url=apps_script_webapp_url,
        apps_script_secret=apps_script_secret,
        admin_telegram_ids=admin_ids,
        owner_telegram_username=owner_username,
        owner_notify_chat_id=owner_notify_chat_id,
        posts_source_sheet=posts_source_sheet,
        auto_sync_interval_minutes=auto_sync_interval_minutes,
        timezone=timezone,
    )
