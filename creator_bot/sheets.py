from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import gspread
from gspread.utils import rowcol_to_a1

from .apps_script_bridge import AppsScriptSpreadsheet
from .config import BotConfig
from .form import ACCOUNT_PLATFORMS
from .profile_resolver import resolve_profile


CREATORS_SHEET = "BOT_Creators"
ACCOUNTS_SHEET = "BOT_CreatorAccounts"
REPORT_SHEET = "BOT_Report"
AUDIT_SHEET = "BOT_AuditLog"
ADMINS_SHEET = "BOT_Admins"
ACCESS_REQUESTS_SHEET = "BOT_AccessRequests"
ACCOUNT_ALIASES_SHEET = "BOT_AccountAliases"
LINKED_POSTS_SHEET = "BOT_LinkedPosts"
CREATOR_STATS_SHEET = "BOT_CreatorStats"
EXPORTED_ACCOUNT_LINKS_SHEET = "BOT_ExportedAccountLinks"
HUMAN_REPORT_SHEET = "BOT_Отчет"
HUMAN_CREATORS_SHEET = "BOT_Блогеры"
HUMAN_ACCOUNTS_SHEET = "BOT_Аккаунты"
HUMAN_STATS_SHEET = "BOT_Статистика"

CREATOR_HEADERS = [
    "creator_id",
    "created_at",
    "status",
    "last_name",
    "first_name",
    "middle_name",
    "phone",
    "telegram_id",
    "telegram_username",
    "comment",
    "created_by",
    "updated_at",
    "archived_at",
    "archived_by",
    "creator_type",
]

ACCOUNT_HEADERS = [
    "account_id",
    "creator_id",
    "platform",
    "profile_url_or_username",
    "source_account_name",
    "login_email",
    "password_ref",
    "status",
    "comment",
    "created_at",
    "created_by",
    "updated_at",
    "slot",
    "profile_name",
]

REPORT_HEADERS = [
    "creator_id",
    "full_name",
    "creator_type",
    "phone",
    "telegram",
    "tiktok",
    "instagram",
    "vk",
    "status",
    "created_at",
    "comment",
    "tiktok_2",
    "instagram_2",
    "vk_2",
]

AUDIT_HEADERS = [
    "timestamp",
    "actor",
    "action",
    "creator_id",
    "details",
]

ADMIN_HEADERS = [
    "telegram_id",
    "username",
    "full_name",
    "role",
    "status",
    "approved_at",
    "approved_by",
    "updated_at",
    "notes",
]

ACCESS_REQUEST_HEADERS = [
    "request_id",
    "telegram_id",
    "username",
    "full_name",
    "chat_id",
    "status",
    "requested_at",
    "reviewed_at",
    "reviewed_by",
    "review_note",
]

ACCOUNT_ALIAS_HEADERS = [
    "alias_id",
    "creator_id",
    "platform",
    "source_account_name",
    "profile_url_or_username",
    "status",
    "created_at",
    "created_by",
    "updated_at",
]

LINKED_POST_HEADERS = [
    "source_row",
    "creator_id",
    "full_name",
    "match_status",
    "service",
    "account",
    "type",
    "date",
    "likes",
    "comments",
    "views",
    "reposts",
    "description",
    "link",
    "updated",
]

CREATOR_STATS_HEADERS = [
    "creator_id",
    "full_name",
    "status",
    "posts_7d",
    "views_7d",
    "likes_7d",
    "comments_7d",
    "reposts_7d",
    "posts_30d",
    "views_30d",
    "likes_30d",
    "comments_30d",
    "reposts_30d",
    "last_post_at",
    "updated_at",
]

EXPORTED_ACCOUNT_LINK_HEADERS = [
    "link",
    "account_id",
    "creator_id",
    "platform",
    "exported_at",
    "exported_by",
]

HUMAN_REPORT_HEADERS = [
    "ID блогера",
    "ФИО",
    "Тип блогера",
    "Телефон",
    "Telegram",
    "TikTok 1",
    "TikTok 2",
    "Instagram 1",
    "Instagram 2",
    "VK 1",
    "VK 2",
    "Постов за 7 дней",
    "Просмотров за 7 дней",
    "Лайков за 7 дней",
    "Постов за 30 дней",
    "Просмотров за 30 дней",
    "Лайков за 30 дней",
    "Последний пост",
    "Статус",
    "Комментарий",
]

HUMAN_CREATORS_HEADERS = [
    "ID блогера",
    "Статус",
    "Тип блогера",
    "Фамилия",
    "Имя",
    "Отчество",
    "Телефон",
    "Telegram username",
    "Telegram ID",
    "Комментарий",
    "Создан",
    "Обновлен",
]

HUMAN_ACCOUNTS_HEADERS = [
    "ID блогера",
    "Платформа",
    "Номер аккаунта",
    "Ссылка на аккаунт",
    "Имя профиля",
    "Имя в листе постов",
    "Логин",
    "Пароль/ссылка на пароль",
    "Статус",
    "Обновлен",
]

HUMAN_STATS_HEADERS = [
    "ID блогера",
    "ФИО",
    "Постов за 7 дней",
    "Просмотров за 7 дней",
    "Лайков за 7 дней",
    "Комментариев за 7 дней",
    "Репостов за 7 дней",
    "Постов за 30 дней",
    "Просмотров за 30 дней",
    "Лайков за 30 дней",
    "Комментариев за 30 дней",
    "Репостов за 30 дней",
    "Последний пост",
    "Обновлено",
]


class SheetsStore:
    def __init__(self, config: BotConfig):
        self.config = config
        if config.apps_script_webapp_url:
            self.client = None
            self.spreadsheet = AppsScriptSpreadsheet(config.apps_script_webapp_url, config.apps_script_secret)
        else:
            self.client = gspread.service_account(filename=str(config.google_service_account_file))
            self.spreadsheet = self.client.open_by_key(config.google_spreadsheet_id)
        self.tz = ZoneInfo(config.timezone)

    def ensure_schema(self) -> None:
        self._ensure_worksheet(CREATORS_SHEET, CREATOR_HEADERS, rows=1000)
        self._ensure_worksheet(ACCOUNTS_SHEET, ACCOUNT_HEADERS, rows=2000)
        self._ensure_worksheet(REPORT_SHEET, REPORT_HEADERS, rows=1000)
        self._ensure_worksheet(AUDIT_SHEET, AUDIT_HEADERS, rows=2000)
        self._ensure_worksheet(ADMINS_SHEET, ADMIN_HEADERS, rows=200)
        self._ensure_worksheet(ACCESS_REQUESTS_SHEET, ACCESS_REQUEST_HEADERS, rows=1000)
        self._ensure_worksheet(ACCOUNT_ALIASES_SHEET, ACCOUNT_ALIAS_HEADERS, rows=2000)
        self._ensure_worksheet(LINKED_POSTS_SHEET, LINKED_POST_HEADERS, rows=5000)
        self._ensure_worksheet(CREATOR_STATS_SHEET, CREATOR_STATS_HEADERS, rows=1000)
        self._ensure_worksheet(EXPORTED_ACCOUNT_LINKS_SHEET, EXPORTED_ACCOUNT_LINK_HEADERS, rows=2000)
        self._ensure_worksheet(HUMAN_REPORT_SHEET, HUMAN_REPORT_HEADERS, rows=1000)
        self._ensure_worksheet(HUMAN_CREATORS_SHEET, HUMAN_CREATORS_HEADERS, rows=1000)
        self._ensure_worksheet(HUMAN_ACCOUNTS_SHEET, HUMAN_ACCOUNTS_HEADERS, rows=2000)
        self._ensure_worksheet(HUMAN_STATS_SHEET, HUMAN_STATS_HEADERS, rows=1000)

    def is_user_approved(self, telegram_id: int, username: str | None) -> bool:
        if telegram_id in self.config.admin_telegram_ids:
            return True
        if self._is_owner_username(username):
            return True

        for admin in self._worksheet(ADMINS_SHEET).get_all_records():
            if str(admin.get("status", "")).strip().lower() != "active":
                continue
            if str(admin.get("telegram_id", "")).strip() == str(telegram_id):
                return True
        return False

    def is_user_owner(
        self,
        telegram_id: int,
        username: str | None,
        chat_id: int | None = None,
        chat_username: str | None = None,
    ) -> bool:
        if telegram_id in self.config.admin_telegram_ids:
            return True
        if self._is_owner_username(username):
            return True
        if self._is_owner_chat(chat_id, chat_username):
            return True

        for admin in self._worksheet(ADMINS_SHEET).get_all_records():
            if str(admin.get("status", "")).strip().lower() != "active":
                continue
            if str(admin.get("role", "")).strip().lower() != "owner":
                continue
            if str(admin.get("telegram_id", "")).strip() == str(telegram_id):
                return True
        return False

    def remember_owner(self, telegram_id: int, username: str | None, full_name: str) -> None:
        if not self._is_owner_username(username):
            return
        self.upsert_admin(
            telegram_id=telegram_id,
            username=username or "",
            full_name=full_name,
            role="owner",
            actor="system",
            notes="main owner from OWNER_TELEGRAM_USERNAME",
        )

    def upsert_admin(
        self,
        telegram_id: int,
        username: str,
        full_name: str,
        role: str,
        actor: str,
        notes: str = "",
    ) -> None:
        worksheet = self._worksheet(ADMINS_SHEET)
        headers = worksheet.row_values(1)
        now = self._now()
        record = {
            "telegram_id": str(telegram_id),
            "username": self._clean_username(username),
            "full_name": full_name,
            "role": role,
            "status": "active",
            "approved_at": now,
            "approved_by": actor,
            "updated_at": now,
            "notes": notes,
        }

        row_index = self._find_row_by_header_value(worksheet, "telegram_id", str(telegram_id))
        if row_index is None:
            worksheet.append_row(
                self._row_from_record(record, ADMIN_HEADERS),
                value_input_option="USER_ENTERED",
            )
        else:
            self._update_row(worksheet, row_index, headers, record)

    def create_access_request(
        self,
        telegram_id: int,
        username: str | None,
        full_name: str,
        chat_id: int,
    ) -> dict[str, str]:
        worksheet = self._worksheet(ACCESS_REQUESTS_SHEET)
        headers = worksheet.row_values(1)
        now = self._now()
        row_index = self._find_row_by_header_value(worksheet, "telegram_id", str(telegram_id))

        if row_index is not None:
            record = self._record_from_row(headers, worksheet.row_values(row_index))
            if record.get("status") == "approved":
                return record
            record.update(
                {
                    "username": self._clean_username(username),
                    "full_name": full_name,
                    "chat_id": str(chat_id),
                    "status": "pending",
                    "requested_at": now,
                    "reviewed_at": "",
                    "reviewed_by": "",
                    "review_note": "",
                }
            )
            self._update_row(worksheet, row_index, headers, record)
            return record

        record = {
            "request_id": self._next_access_request_id(),
            "telegram_id": str(telegram_id),
            "username": self._clean_username(username),
            "full_name": full_name,
            "chat_id": str(chat_id),
            "status": "pending",
            "requested_at": now,
            "reviewed_at": "",
            "reviewed_by": "",
            "review_note": "",
        }
        worksheet.append_row(
            self._row_from_record(record, ACCESS_REQUEST_HEADERS),
            value_input_option="USER_ENTERED",
        )
        return record

    def pending_access_requests(self, limit: int = 10) -> list[dict[str, object]]:
        rows = []
        for request in self._worksheet(ACCESS_REQUESTS_SHEET).get_all_records():
            if str(request.get("status", "")).strip().lower() == "pending":
                rows.append(request)
        return rows[:limit]

    def review_access_request(self, telegram_id: int, approved: bool, reviewer: str) -> dict[str, str] | None:
        worksheet = self._worksheet(ACCESS_REQUESTS_SHEET)
        headers = worksheet.row_values(1)
        row_index = self._find_row_by_header_value(worksheet, "telegram_id", str(telegram_id))
        if row_index is None:
            return None

        record = self._record_from_row(headers, worksheet.row_values(row_index))
        status = "approved" if approved else "declined"
        record["status"] = status
        record["reviewed_at"] = self._now()
        record["reviewed_by"] = reviewer
        record["review_note"] = "approved from Telegram" if approved else "declined from Telegram"
        self._update_row(worksheet, row_index, headers, record)

        if approved:
            self.upsert_admin(
                telegram_id=telegram_id,
                username=record.get("username", ""),
                full_name=record.get("full_name", ""),
                role="manager",
                actor=reviewer,
                notes=f"access request {record.get('request_id', '')}",
            )

        self._audit(reviewer, f"access_{status}", str(telegram_id), record.get("request_id", ""))
        return record

    def admin_chat_ids(self) -> list[str]:
        chat_ids: list[str] = []
        for admin_id in self.config.admin_telegram_ids:
            chat_ids.append(str(admin_id))
        for admin in self._worksheet(ADMINS_SHEET).get_all_records():
            if str(admin.get("status", "")).strip().lower() != "active":
                continue
            if str(admin.get("role", "")).strip().lower() not in {"owner", "admin"}:
                continue
            telegram_id = str(admin.get("telegram_id", "")).strip()
            if telegram_id:
                chat_ids.append(telegram_id)
        if self.config.owner_notify_chat_id:
            chat_ids.append(self.config.owner_notify_chat_id)
        return list(dict.fromkeys(chat_ids))

    def add_creator(self, data: dict[str, str], actor: str, rebuild_report: bool = True) -> str:
        creator_id = self._next_creator_id()
        now = self._now()

        creator_record = {
            "creator_id": creator_id,
            "created_at": now,
            "status": "active",
            "last_name": data.get("last_name", ""),
            "first_name": data.get("first_name", ""),
            "middle_name": data.get("middle_name", ""),
            "phone": data.get("phone", ""),
            "telegram_id": data.get("telegram_id", ""),
            "telegram_username": data.get("telegram_username", ""),
            "comment": data.get("comment", ""),
            "created_by": actor,
            "updated_at": now,
            "archived_at": "",
            "archived_by": "",
            "creator_type": self._normalize_creator_type(data.get("creator_type")),
        }
        self._worksheet(CREATORS_SHEET).append_row(
            self._row_from_record(creator_record, CREATOR_HEADERS),
            value_input_option="USER_ENTERED",
        )

        account_rows = []
        alias_rows: list[tuple[str, str, str]] = []
        for platform, profile_key, login_key, password_ref_key, slot in ACCOUNT_PLATFORMS:
            profile = data.get(profile_key, "")
            login = data.get(login_key, "")
            password_ref = data.get(password_ref_key, "")
            if not profile:
                continue

            lookup = resolve_profile(platform, profile) if profile else None
            profile_value = lookup.profile_url_or_username if lookup else profile
            source_account_name = data.get(f"{profile_key}_source_name", "").strip()
            if not source_account_name and lookup:
                source_account_name = lookup.source_account_name
            profile_name = lookup.profile_name if lookup else ""

            account_rows.append(
                self._row_from_record(
                    {
                        "account_id": self._account_id(creator_id, platform, slot),
                        "creator_id": creator_id,
                        "platform": platform,
                        "profile_url_or_username": profile_value,
                        "source_account_name": source_account_name,
                        "login_email": login,
                        "password_ref": password_ref,
                        "status": "active",
                        "comment": "",
                        "created_at": now,
                        "created_by": actor,
                        "updated_at": now,
                        "slot": str(slot),
                        "profile_name": profile_name,
                    },
                    ACCOUNT_HEADERS,
                )
            )
            alias_rows.extend(
                self._account_alias_candidates(
                    platform=platform,
                    profile=profile_value,
                    source_account_name=source_account_name,
                    profile_name=profile_name,
                    raw_profile=profile,
                )
            )

        if account_rows:
            self._worksheet(ACCOUNTS_SHEET).append_rows(
                account_rows,
                value_input_option="USER_ENTERED",
            )
            self._append_account_aliases(creator_id, alias_rows, actor, now)

        self._audit(actor, "add_creator", creator_id, "creator added from Telegram")
        if rebuild_report:
            self.rebuild_report()
        return creator_id

    def _append_account_aliases(
        self,
        creator_id: str,
        alias_rows: list[tuple[str, str, str]],
        actor: str,
        now: str,
    ) -> None:
        rows = []
        seen_keys = set()
        for index, (platform, alias, profile) in enumerate(alias_rows, start=1):
            alias = str(alias or "").strip()
            if not alias:
                continue
            normalized_platform = {"tiktok": "TikTok", "instagram": "Instagram", "vk": "VK"}.get(
                platform.strip().lower(),
                platform.strip(),
            )
            alias_key = self._alias_key(normalized_platform, alias)
            if alias_key in seen_keys:
                continue
            seen_keys.add(alias_key)
            rows.append(
                self._row_from_record(
                    {
                        "alias_id": f"AL-{creator_id}-{self._normalize(normalized_platform)}-{index}",
                        "creator_id": creator_id,
                        "platform": normalized_platform,
                        "source_account_name": alias,
                        "profile_url_or_username": profile,
                        "status": "active",
                        "created_at": now,
                        "created_by": actor,
                        "updated_at": now,
                    },
                    ACCOUNT_ALIAS_HEADERS,
                )
            )
        if rows:
            self._worksheet(ACCOUNT_ALIASES_SHEET).append_rows(rows, value_input_option="USER_ENTERED")

    def archive_creator(self, creator_id: str, actor: str, rebuild_report: bool = True) -> bool:
        worksheet = self._worksheet(CREATORS_SHEET)
        row_index = self._find_row_by_id(worksheet, creator_id)
        if row_index is None:
            return False

        headers = worksheet.row_values(1)
        record = self._record_from_row(headers, worksheet.row_values(row_index))
        now = self._now()
        record["status"] = "archived"
        record["updated_at"] = now
        record["archived_at"] = now
        record["archived_by"] = actor
        self._update_row(worksheet, row_index, headers, record)

        accounts_ws = self._worksheet(ACCOUNTS_SHEET)
        account_headers = accounts_ws.row_values(1)
        for account_row_index, account in self._iter_records_with_rows(accounts_ws):
            if account.get("creator_id") == creator_id:
                account["status"] = "archived"
                account["updated_at"] = now
                self._update_row(accounts_ws, account_row_index, account_headers, account)

        self._audit(actor, "archive_creator", creator_id, "creator removed from active report")
        if rebuild_report:
            self.rebuild_report()
        return True

    def restore_creator(self, creator_id: str, actor: str, rebuild_report: bool = True) -> bool:
        worksheet = self._worksheet(CREATORS_SHEET)
        row_index = self._find_row_by_id(worksheet, creator_id)
        if row_index is None:
            return False

        headers = worksheet.row_values(1)
        record = self._record_from_row(headers, worksheet.row_values(row_index))
        now = self._now()
        record["status"] = "active"
        record["updated_at"] = now
        record["archived_at"] = ""
        record["archived_by"] = ""
        self._update_row(worksheet, row_index, headers, record)

        accounts_ws = self._worksheet(ACCOUNTS_SHEET)
        account_headers = accounts_ws.row_values(1)
        for account_row_index, account in self._iter_records_with_rows(accounts_ws):
            if account.get("creator_id") == creator_id:
                account["status"] = "active"
                account["updated_at"] = now
                self._update_row(accounts_ws, account_row_index, account_headers, account)

        self._audit(actor, "restore_creator", creator_id, "creator restored to active report")
        if rebuild_report:
            self.rebuild_report()
        return True

    def update_creator_field(self, creator_id: str, field: str, value: str, actor: str, rebuild_report: bool = True) -> bool:
        allowed_fields = {
            "last_name",
            "first_name",
            "middle_name",
            "phone",
            "telegram_id",
            "telegram_username",
            "comment",
            "creator_type",
        }
        if field not in allowed_fields:
            return False

        worksheet = self._worksheet(CREATORS_SHEET)
        row_index = self._find_row_by_id(worksheet, creator_id)
        if row_index is None:
            return False

        headers = worksheet.row_values(1)
        record = self._record_from_row(headers, worksheet.row_values(row_index))
        if field == "creator_type":
            value = self._normalize_creator_type(value)
        record[field] = value
        record["updated_at"] = self._now()
        self._update_row(worksheet, row_index, headers, record)
        self._audit(actor, "update_creator", creator_id, f"{field} updated")
        if rebuild_report:
            self.rebuild_report()
        return True

    def set_creator_type(self, creator_id: str, creator_type: str, actor: str, rebuild_report: bool = True) -> bool:
        return self.update_creator_field(
            creator_id=creator_id,
            field="creator_type",
            value=creator_type,
            actor=actor,
            rebuild_report=rebuild_report,
        )

    def update_creator_from_self(
        self,
        creator_id: str,
        data: dict[str, str],
        actor: str,
        rebuild_report: bool = True,
    ) -> bool:
        worksheet = self._worksheet(CREATORS_SHEET)
        row_index = self._find_row_by_id(worksheet, creator_id)
        if row_index is None:
            return False

        headers = worksheet.row_values(1)
        record = self._record_from_row(headers, worksheet.row_values(row_index))
        if str(record.get("status", "")).strip().lower() == "archived":
            return False

        for field in [
            "last_name",
            "first_name",
            "middle_name",
            "phone",
            "telegram_id",
            "telegram_username",
            "comment",
            "creator_type",
        ]:
            if field not in data:
                continue
            value = data.get(field, "")
            if field == "creator_type":
                value = self._normalize_creator_type(value)
            record[field] = value
        record["updated_at"] = self._now()
        self._update_row(worksheet, row_index, headers, record)

        for platform, profile_key, login_key, password_ref_key, slot in ACCOUNT_PLATFORMS:
            profile = data.get(profile_key, "")
            login = data.get(login_key, "")
            password_ref = data.get(password_ref_key, "")
            if not profile:
                continue
            self.upsert_creator_account(
                creator_id=creator_id,
                platform=platform,
                profile=profile,
                login=login,
                password_ref=password_ref,
                actor=actor,
                slot=slot,
                rebuild_report=False,
            )

        self._audit(actor, "self_update_creator", creator_id, "creator updated own data from Telegram")
        if rebuild_report:
            self.rebuild_report()
        return True

    def upsert_creator_account(
        self,
        creator_id: str,
        platform: str,
        profile: str,
        login: str,
        password_ref: str,
        actor: str,
        source_account_name: str = "",
        slot: int | str | None = None,
        rebuild_report: bool = True,
    ) -> bool:
        if self._find_row_by_id(self._worksheet(CREATORS_SHEET), creator_id) is None:
            return False

        platform = platform.strip()
        platform_key = platform.lower()
        if platform_key not in {"tiktok", "instagram", "vk"}:
            return False

        normalized_platform = {"tiktok": "TikTok", "instagram": "Instagram", "vk": "VK"}[platform_key]
        worksheet = self._worksheet(ACCOUNTS_SHEET)
        headers = worksheet.row_values(1)
        now = self._now()

        lookup = resolve_profile(normalized_platform, profile) if profile else None
        profile_value = lookup.profile_url_or_username if lookup else profile
        if not source_account_name and lookup:
            source_account_name = lookup.source_account_name
        profile_name = lookup.profile_name if lookup else ""
        slot_text = self._normalize_slot(slot)

        target_row = None
        for row_index, account in self._iter_records_with_rows(worksheet):
            if account.get("creator_id") != creator_id:
                continue
            if str(account.get("platform", "")).lower() != platform_key:
                continue
            existing_slot = str(account.get("slot", "")).strip() or "1"
            if slot_text and existing_slot == slot_text:
                target_row = row_index
                break
            if not slot_text and self._same_account(account, profile_value, source_account_name):
                target_row = row_index
                slot_text = existing_slot
                break

        if not slot_text:
            slot_text = self._next_account_slot(creator_id, normalized_platform, worksheet)

        record = {
            "account_id": self._account_id(creator_id, normalized_platform, slot_text),
            "creator_id": creator_id,
            "platform": normalized_platform,
            "profile_url_or_username": profile_value,
            "source_account_name": source_account_name,
            "login_email": login,
            "password_ref": password_ref,
            "status": "active",
            "comment": "",
            "created_at": now,
            "created_by": actor,
            "updated_at": now,
            "slot": slot_text,
            "profile_name": profile_name,
        }

        if target_row is None:
            worksheet.append_row(
                self._row_from_record(record, ACCOUNT_HEADERS),
                value_input_option="USER_ENTERED",
            )
        else:
            existing = self._record_from_row(headers, worksheet.row_values(target_row))
            existing.update(record)
            if not existing.get("created_at"):
                existing["created_at"] = now
            if not existing.get("created_by"):
                existing["created_by"] = actor
            self._update_row(worksheet, target_row, headers, existing)

        self._audit(actor, "upsert_account", creator_id, f"{normalized_platform} account {slot_text} updated")
        for alias_platform, alias, alias_profile in self._account_alias_candidates(
            platform=normalized_platform,
            profile=profile_value,
            source_account_name=source_account_name,
            profile_name=profile_name,
            raw_profile=profile,
        ):
            self.upsert_account_alias(creator_id, alias_platform, alias, alias_profile, actor)
        if rebuild_report:
            self.rebuild_report()
        return True

    def upsert_account_alias(
        self,
        creator_id: str,
        platform: str,
        source_account_name: str,
        profile: str,
        actor: str,
    ) -> bool:
        if not str(source_account_name or "").strip():
            return False
        if self._find_row_by_id(self._worksheet(CREATORS_SHEET), creator_id) is None:
            return False

        normalized_platform = {"tiktok": "TikTok", "instagram": "Instagram", "vk": "VK"}.get(
            platform.strip().lower(),
            platform.strip(),
        )
        worksheet = self._worksheet(ACCOUNT_ALIASES_SHEET)
        headers = worksheet.row_values(1)
        now = self._now()
        alias_key = self._alias_key(normalized_platform, source_account_name)

        target_row = None
        for row_index, alias in self._iter_records_with_rows(worksheet):
            if self._alias_key(alias.get("platform"), alias.get("source_account_name")) == alias_key:
                target_row = row_index
                break

        record = {
            "alias_id": f"AL-{creator_id}-{self._normalize(normalized_platform)}-{len(worksheet.col_values(1))}",
            "creator_id": creator_id,
            "platform": normalized_platform,
            "source_account_name": source_account_name,
            "profile_url_or_username": profile,
            "status": "active",
            "created_at": now,
            "created_by": actor,
            "updated_at": now,
        }

        if target_row is None:
            worksheet.append_row(
                self._row_from_record(record, ACCOUNT_ALIAS_HEADERS),
                value_input_option="USER_ENTERED",
            )
        else:
            existing = self._record_from_row(headers, worksheet.row_values(target_row))
            existing.update(record)
            if not existing.get("created_at"):
                existing["created_at"] = now
            if not existing.get("created_by"):
                existing["created_by"] = actor
            self._update_row(worksheet, target_row, headers, existing)

        return True

    def rebuild_post_links(self, source_sheet_title: str | None = None) -> dict[str, int | str]:
        source_ws = self._posts_source_worksheet(source_sheet_title)
        if source_ws is None:
            return {"ok": 0, "error": "source posts sheet not found"}
        source_title = source_ws.title

        creators = self._worksheet(CREATORS_SHEET).get_all_records()
        accounts = self._worksheet(ACCOUNTS_SHEET).get_all_records()
        aliases = self._worksheet(ACCOUNT_ALIASES_SHEET).get_all_records()
        source_posts = source_ws.get_all_records()

        creators_by_id = {
            str(creator.get("creator_id", "")).strip(): creator
            for creator in creators
            if str(creator.get("creator_id", "")).strip()
        }
        creator_by_key = self._creator_by_alias_key()

        linked_rows = []
        stats: dict[str, dict[str, object]] = {}
        today = datetime.now(self.tz).date()
        cutoff_7d = today - timedelta(days=7)
        cutoff_30d = today - timedelta(days=30)
        linked_count = 0
        unmatched_count = 0

        for index, post in enumerate(source_posts, start=2):
            service = self._pick(post, "Сервис", "service", "platform")
            account = self._pick(post, "Аккаунт", "account", "username", "profile")
            post_type = self._pick(post, "Тип", "type")
            date_value = self._pick(post, "Дата", "date", "published_at")
            likes = self._number(self._pick(post, "Лайки", "likes"))
            comments = self._number(self._pick(post, "Комментарии", "comments"))
            views = self._number(self._pick(post, "Просмотры", "views"))
            reposts = self._number(self._pick(post, "Репосты", "reposts", "shares"))
            description = self._pick(post, "Описание", "description", "caption")
            link = self._pick(post, "Ссылка", "link", "url")
            updated = self._pick(post, "Обновлено", "updated", "updated_at")
            post_date = self._parse_date(date_value)

            creator_id = creator_by_key.get(self._alias_key(service, account), "")
            match_status = "matched" if creator_id else "unmatched"
            if creator_id:
                linked_count += 1
            else:
                unmatched_count += 1

            creator = creators_by_id.get(creator_id, {})
            full_name = self._full_name(creator)
            linked_rows.append(
                [
                    index,
                    creator_id,
                    full_name,
                    match_status,
                    service,
                    account,
                    post_type,
                    date_value,
                    likes,
                    comments,
                    views,
                    reposts,
                    description,
                    link,
                    updated,
                ]
            )

            if not creator_id or not post_date:
                continue

            bucket = stats.setdefault(
                creator_id,
                {
                    "last_post_at": "",
                    "posts_7d": 0,
                    "views_7d": 0,
                    "likes_7d": 0,
                    "comments_7d": 0,
                    "reposts_7d": 0,
                    "posts_30d": 0,
                    "views_30d": 0,
                    "likes_30d": 0,
                    "comments_30d": 0,
                    "reposts_30d": 0,
                },
            )
            if not bucket["last_post_at"] or post_date.isoformat() > str(bucket["last_post_at"]):
                bucket["last_post_at"] = post_date.isoformat()

            if post_date >= cutoff_30d:
                bucket["posts_30d"] += 1
                bucket["views_30d"] += views
                bucket["likes_30d"] += likes
                bucket["comments_30d"] += comments
                bucket["reposts_30d"] += reposts

            if post_date >= cutoff_7d:
                bucket["posts_7d"] += 1
                bucket["views_7d"] += views
                bucket["likes_7d"] += likes
                bucket["comments_7d"] += comments
                bucket["reposts_7d"] += reposts

        linked_ws = self._worksheet(LINKED_POSTS_SHEET)
        linked_ws.clear()
        linked_ws.update("A1", [LINKED_POST_HEADERS] + linked_rows, value_input_option="USER_ENTERED")

        stats_rows = []
        now = self._now()
        for creator_id, creator in creators_by_id.items():
            if creator.get("status") == "archived":
                continue
            bucket = stats.get(creator_id, {})
            stats_rows.append(
                [
                    creator_id,
                    self._full_name(creator),
                    creator.get("status", ""),
                    bucket.get("posts_7d", 0),
                    bucket.get("views_7d", 0),
                    bucket.get("likes_7d", 0),
                    bucket.get("comments_7d", 0),
                    bucket.get("reposts_7d", 0),
                    bucket.get("posts_30d", 0),
                    bucket.get("views_30d", 0),
                    bucket.get("likes_30d", 0),
                    bucket.get("comments_30d", 0),
                    bucket.get("reposts_30d", 0),
                    bucket.get("last_post_at", ""),
                    now,
                ]
            )

        stats_ws = self._worksheet(CREATOR_STATS_SHEET)
        stats_ws.clear()
        stats_ws.update("A1", [CREATOR_STATS_HEADERS] + stats_rows, value_input_option="USER_ENTERED")
        self.rebuild_report()

        return {
            "ok": 1,
            "source_sheet": source_title,
            "posts": len(source_posts),
            "linked": linked_count,
            "unmatched": unmatched_count,
            "stats_rows": len(stats_rows),
        }

    def dashboard_metrics(self) -> dict[str, object]:
        creators = self._worksheet(CREATORS_SHEET).get_all_records()
        accounts = self._worksheet(ACCOUNTS_SHEET).get_all_records()
        linked_posts = self._worksheet(LINKED_POSTS_SHEET).get_all_records()
        stats_rows = self._worksheet(CREATOR_STATS_SHEET).get_all_records()
        requests = self._worksheet(ACCESS_REQUESTS_SHEET).get_all_records()

        active_creators = [
            creator for creator in creators if str(creator.get("status", "")).strip().lower() != "archived"
        ]
        archived_creators = [
            creator for creator in creators if str(creator.get("status", "")).strip().lower() == "archived"
        ]
        active_accounts = [
            account for account in accounts if str(account.get("status", "")).strip().lower() != "archived"
        ]
        ai_creators = [
            creator for creator in active_creators if self._normalize_creator_type(creator.get("creator_type")) == "ai"
        ]
        matched_posts = [
            post for post in linked_posts if str(post.get("match_status", "")).strip().lower() == "matched"
        ]
        unmatched_posts = [
            post for post in linked_posts if str(post.get("match_status", "")).strip().lower() == "unmatched"
        ]
        pending_requests = [
            request for request in requests if str(request.get("status", "")).strip().lower() == "pending"
        ]

        source_title = ""
        source_posts = 0
        source_ws = self._posts_source_worksheet()
        if source_ws is not None:
            source_title = source_ws.title
            source_posts = max(0, len(source_ws.get_all_values()) - 1)

        last_stats_update = ""
        for row in stats_rows:
            updated_at = str(row.get("updated_at", "")).strip()
            if updated_at and updated_at > last_stats_update:
                last_stats_update = updated_at

        expected_accounts = len(active_creators) * 6
        return {
            "active_creators": len(active_creators),
            "archived_creators": len(archived_creators),
            "ai_creators": len(ai_creators),
            "real_creators": len(active_creators) - len(ai_creators),
            "active_accounts": len(active_accounts),
            "expected_accounts": expected_accounts,
            "source_sheet": source_title,
            "source_posts": source_posts or len(linked_posts),
            "matched_posts": len(matched_posts),
            "unmatched_posts": len(unmatched_posts),
            "stats_rows": len(stats_rows),
            "pending_requests": len(pending_requests),
            "last_stats_update": last_stats_update,
        }

    def list_unmatched_post_accounts(self, limit: int = 20) -> list[dict[str, object]]:
        source_ws = self._posts_source_worksheet()
        if source_ws is None:
            return []

        creator_by_key = self._creator_by_alias_key()
        rows = source_ws.get_all_records()
        counts: Counter[tuple[str, str]] = Counter()
        latest: dict[tuple[str, str], dict[str, object]] = {}

        for post in rows:
            service = self._pick(post, "Сервис", "service", "platform")
            account = self._pick(post, "Аккаунт", "account", "username", "profile")
            if not service or not account:
                continue
            key = (service, account)
            if creator_by_key.get(self._alias_key(service, account)):
                continue
            counts[key] += 1
            latest[key] = {
                "date": self._pick(post, "Дата", "date", "published_at"),
                "link": self._pick(post, "Ссылка", "link", "url"),
                "updated": self._pick(post, "Обновлено", "updated", "updated_at"),
            }

        result = []
        for (service, account), count in counts.most_common(limit):
            item = {
                "service": service,
                "account": account,
                "count": count,
            }
            item.update(latest.get((service, account), {}))
            result.append(item)
        return result

    def bind_post_account_to_creator(self, creator_id: str, service: str, account: str, actor: str) -> bool:
        creator_id = creator_id.strip()
        if self._find_row_by_id(self._worksheet(CREATORS_SHEET), creator_id) is None:
            return False
        ok = self.upsert_account_alias(creator_id, service, account, account, actor)
        if ok:
            self._audit(actor, "bind_post_account", creator_id, f"{service}: {account}")
        return ok

    def create_creator_from_post_account(self, service: str, account: str, actor: str) -> str:
        creator_id = self.add_creator(
            {
                "last_name": account,
                "comment": f"Создано из непривязанного аккаунта постов: {service} / {account}",
            },
            actor,
            rebuild_report=False,
        )
        self.upsert_account_alias(creator_id, service, account, account, actor)
        self._audit(actor, "create_creator_from_post_account", creator_id, f"{service}: {account}")
        return creator_id

    def top_creators(self, days: int = 7, metric: str = "views", limit: int = 10) -> list[dict[str, object]]:
        metric = metric if metric in {"views", "likes", "posts", "comments", "reposts"} else "views"
        days = 30 if int(days) == 30 else 7
        metric_key = f"{metric}_{days}d"
        stats_rows = self._worksheet(CREATOR_STATS_SHEET).get_all_records()
        rows = []
        for row in stats_rows:
            creator_id = str(row.get("creator_id", "")).strip()
            if not creator_id:
                continue
            value = self._number(row.get(metric_key))
            rows.append(
                {
                    "creator_id": creator_id,
                    "full_name": row.get("full_name", ""),
                    "value": value,
                    "posts": self._number(row.get(f"posts_{days}d")),
                    "views": self._number(row.get(f"views_{days}d")),
                    "likes": self._number(row.get(f"likes_{days}d")),
                    "last_post_at": row.get("last_post_at", ""),
                }
            )
        rows.sort(key=lambda item: int(item.get("value") or 0), reverse=True)
        return rows[:limit]

    def inactive_creators(self, days: int = 3, limit: int = 20) -> list[dict[str, object]]:
        cutoff = datetime.now(self.tz).date() - timedelta(days=max(1, int(days)))
        creators = self._worksheet(CREATORS_SHEET).get_all_records()
        stats_rows = self._worksheet(CREATOR_STATS_SHEET).get_all_records()
        stats_by_creator = {
            str(row.get("creator_id", "")).strip(): row
            for row in stats_rows
            if str(row.get("creator_id", "")).strip()
        }

        result = []
        for creator in creators:
            creator_id = str(creator.get("creator_id", "")).strip()
            if not creator_id or str(creator.get("status", "")).strip().lower() == "archived":
                continue
            stats = stats_by_creator.get(creator_id, {})
            last_post_at = str(stats.get("last_post_at", "")).strip()
            last_date = self._parse_date(last_post_at)
            if last_date and last_date > cutoff:
                continue
            result.append(
                {
                    "creator_id": creator_id,
                    "full_name": self._full_name(creator),
                    "last_post_at": last_post_at or "нет постов",
                    "posts_7d": self._number(stats.get("posts_7d")),
                    "views_7d": self._number(stats.get("views_7d")),
                }
            )
        return result[:limit]

    def latest_audit(self, limit: int = 10) -> list[dict[str, object]]:
        rows = self._worksheet(AUDIT_SHEET).get_all_records()
        return list(reversed(rows[-limit:]))

    def create_backup(self, actor: str, backup_dir: str = "backups") -> str:
        backup_path = Path(backup_dir)
        backup_path.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(self.tz).strftime("%Y%m%d-%H%M%S")
        target = backup_path / f"creator-crm-bot-{timestamp}.json"
        data = {
            "created_at": self._now(),
            "actor": actor,
            "sheets": {},
        }
        for worksheet in self.spreadsheet.worksheets():
            if not worksheet.title.startswith("BOT_"):
                continue
            data["sheets"][worksheet.title] = worksheet.get_all_values()
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self._audit(actor, "backup", "", str(target))
        return str(target)

    def arrange_visible_sheets(self) -> None:
        human_sheets = [HUMAN_REPORT_SHEET, HUMAN_CREATORS_SHEET, HUMAN_ACCOUNTS_SHEET, HUMAN_STATS_SHEET]
        technical_sheets = [
            CREATORS_SHEET,
            ACCOUNTS_SHEET,
            REPORT_SHEET,
            AUDIT_SHEET,
            ADMINS_SHEET,
            ACCESS_REQUESTS_SHEET,
            ACCOUNT_ALIASES_SHEET,
            LINKED_POSTS_SHEET,
            CREATOR_STATS_SHEET,
            EXPORTED_ACCOUNT_LINKS_SHEET,
        ]

        try:
            for index, title in enumerate(human_sheets, start=1):
                worksheet = self._worksheet(title)
                if hasattr(worksheet, "show"):
                    worksheet.show()
                if hasattr(worksheet, "move"):
                    worksheet.move(index)

            for title in technical_sheets:
                worksheet = self._worksheet(title)
                if hasattr(worksheet, "hide"):
                    worksheet.hide()
        except Exception:
            return

    def list_issues(self, limit: int = 20) -> list[str]:
        creators = self._worksheet(CREATORS_SHEET).get_all_records()
        accounts = self._worksheet(ACCOUNTS_SHEET).get_all_records()
        accounts_by_creator: dict[str, list[dict[str, object]]] = defaultdict(list)
        seen_phones: dict[str, str] = {}
        seen_profiles: dict[str, str] = {}
        issues: list[str] = []

        for account in accounts:
            creator_id = str(account.get("creator_id", "")).strip()
            if creator_id:
                accounts_by_creator[creator_id].append(account)

            profile = self._normalize(account.get("profile_url_or_username"))
            platform = self._normalize(account.get("platform"))
            profile_key = f"{platform}:{profile}"
            if profile:
                if profile_key in seen_profiles and seen_profiles[profile_key] != creator_id:
                    issues.append(f"Дубль аккаунта {account.get('platform')} {account.get('profile_url_or_username')}")
                seen_profiles[profile_key] = creator_id

        for creator in creators:
            creator_id = str(creator.get("creator_id", "")).strip()
            if not creator_id or creator.get("status") == "archived":
                continue

            full_name = " ".join(
                str(creator.get(key, "")).strip()
                for key in ["last_name", "first_name", "middle_name"]
                if str(creator.get(key, "")).strip()
            )
            label = f"{creator_id} {full_name}".strip()
            phone = str(creator.get("phone", "")).strip()
            if not phone:
                issues.append(f"{label}: нет телефона")
            elif phone in seen_phones:
                issues.append(f"{label}: дубль телефона с {seen_phones[phone]}")
            else:
                seen_phones[phone] = creator_id

            creator_accounts = accounts_by_creator.get(creator_id, [])
            if not creator_accounts:
                issues.append(f"{label}: нет ни одного аккаунта")
                continue

            platform_slots: dict[str, set[str]] = defaultdict(set)
            for account in creator_accounts:
                if str(account.get("status", "")).strip().lower() == "archived":
                    continue
                platform = str(account.get("platform", "")).strip().lower()
                slot = str(account.get("slot", "")).strip() or "1"
                if platform:
                    platform_slots[platform].add(slot)

            for platform, label_name in [("tiktok", "TikTok"), ("instagram", "Instagram"), ("vk", "VK")]:
                missing_slots = [slot for slot in ["1", "2"] if slot not in platform_slots.get(platform, set())]
                if missing_slots:
                    issues.append(f"{label}: нет {label_name} слот {', '.join(missing_slots)}")

        return issues[:limit]

    def find_creators(self, query: str, active_only: bool = False) -> list[dict[str, object]]:
        normalized_query = self._normalize(query)
        creators = self._worksheet(CREATORS_SHEET).get_all_records()
        accounts = self._worksheet(ACCOUNTS_SHEET).get_all_records()

        accounts_by_creator: dict[str, list[dict[str, object]]] = defaultdict(list)
        for account in accounts:
            creator_id = str(account.get("creator_id", "")).strip()
            if creator_id:
                accounts_by_creator[creator_id].append(account)

        matches: list[dict[str, object]] = []
        for creator in creators:
            creator_id = str(creator.get("creator_id", "")).strip()
            if not creator_id:
                continue
            if active_only and creator.get("status") == "archived":
                continue

            haystack_values = [
                creator.get("creator_id"),
                creator.get("last_name"),
                creator.get("first_name"),
                creator.get("middle_name"),
                creator.get("phone"),
                creator.get("telegram_id"),
                creator.get("telegram_username"),
            ]
            for account in accounts_by_creator.get(creator_id, []):
                haystack_values.extend(
                    [
                        account.get("platform"),
                        account.get("profile_url_or_username"),
                        account.get("source_account_name"),
                        account.get("profile_name"),
                        account.get("login_email"),
                    ]
                )

            haystack = " ".join(self._normalize(value) for value in haystack_values)
            if normalized_query in haystack:
                matches.append(
                    {
                        "creator": creator,
                        "accounts": accounts_by_creator.get(creator_id, []),
                    }
                )

        return matches

    def find_creator_by_telegram(self, telegram_id: int | str, username: str | None = None) -> dict[str, object] | None:
        telegram_id_text = str(telegram_id).strip()
        username_clean = self._clean_username(username).lower()
        creators = self._worksheet(CREATORS_SHEET).get_all_records()
        accounts = self._worksheet(ACCOUNTS_SHEET).get_all_records()

        accounts_by_creator: dict[str, list[dict[str, object]]] = defaultdict(list)
        for account in accounts:
            creator_id = str(account.get("creator_id", "")).strip()
            if creator_id:
                accounts_by_creator[creator_id].append(account)

        username_match = None
        for creator in creators:
            creator_id = str(creator.get("creator_id", "")).strip()
            if not creator_id or str(creator.get("status", "")).strip().lower() == "archived":
                continue
            if str(creator.get("telegram_id", "")).strip() == telegram_id_text:
                return {"creator": creator, "accounts": accounts_by_creator.get(creator_id, [])}

            creator_username = self._clean_username(str(creator.get("telegram_username", ""))).lower()
            if username_clean and creator_username == username_clean:
                username_match = {"creator": creator, "accounts": accounts_by_creator.get(creator_id, [])}

        return username_match

    def list_creators(self, include_archived: bool = False, limit: int = 30) -> list[dict[str, object]]:
        creators = self._worksheet(CREATORS_SHEET).get_all_records()
        accounts = self._worksheet(ACCOUNTS_SHEET).get_all_records()
        stats_rows = self._worksheet(CREATOR_STATS_SHEET).get_all_records()

        active_accounts_by_creator: Counter[str] = Counter()
        for account in accounts:
            if str(account.get("status", "")).strip().lower() == "archived":
                continue
            creator_id = str(account.get("creator_id", "")).strip()
            if creator_id:
                active_accounts_by_creator[creator_id] += 1

        stats_by_creator = {
            str(row.get("creator_id", "")).strip(): row
            for row in stats_rows
            if str(row.get("creator_id", "")).strip()
        }

        rows: list[dict[str, object]] = []
        for creator in creators:
            creator_id = str(creator.get("creator_id", "")).strip()
            if not creator_id:
                continue
            status = str(creator.get("status", "")).strip().lower()
            if status == "archived" and not include_archived:
                continue
            stat = stats_by_creator.get(creator_id, {})
            rows.append(
                {
                    "creator_id": creator_id,
                    "full_name": self._full_name(creator) or "без имени",
                    "creator_type": self._normalize_creator_type(creator.get("creator_type")),
                    "creator_type_label": self._human_creator_type(creator.get("creator_type")),
                    "status": status or "active",
                    "status_label": self._human_status(status or "active"),
                    "phone": creator.get("phone", ""),
                    "telegram": creator.get("telegram_username") or creator.get("telegram_id") or "",
                    "accounts_count": active_accounts_by_creator.get(creator_id, 0),
                    "posts_7d": self._number(stat.get("posts_7d")),
                    "views_7d": self._number(stat.get("views_7d")),
                    "likes_7d": self._number(stat.get("likes_7d")),
                    "last_post_at": stat.get("last_post_at", ""),
                    "created_at": creator.get("created_at", ""),
                }
            )

        rows.sort(
            key=lambda item: (
                1 if str(item.get("status", "")).lower() == "archived" else 0,
                str(item.get("full_name", "")).lower(),
                str(item.get("creator_id", "")),
            )
        )
        return rows[: max(1, int(limit))]

    def pending_account_links_for_export(self, limit: int = 300) -> list[dict[str, str]]:
        accounts = self._worksheet(ACCOUNTS_SHEET).get_all_records()
        exported = self._worksheet(EXPORTED_ACCOUNT_LINKS_SHEET).get_all_records()
        exported_links = {
            self._normalize_export_link(row.get("link"))
            for row in exported
            if str(row.get("link", "")).strip()
        }

        rows: list[dict[str, str]] = []
        seen_links = set(exported_links)
        for account in accounts:
            if str(account.get("status", "")).strip().lower() == "archived":
                continue
            link = self._export_profile_link(account.get("platform"), account.get("profile_url_or_username"))
            normalized_link = self._normalize_export_link(link)
            if not link or normalized_link in seen_links:
                continue
            seen_links.add(normalized_link)
            rows.append(
                {
                    "link": link,
                    "account_id": str(account.get("account_id", "")).strip(),
                    "creator_id": str(account.get("creator_id", "")).strip(),
                    "platform": str(account.get("platform", "")).strip(),
                }
            )
            if len(rows) >= max(1, int(limit)):
                break
        return rows

    def mark_account_links_exported(self, links: list[dict[str, str]], actor: str) -> None:
        if not links:
            return
        worksheet = self._worksheet(EXPORTED_ACCOUNT_LINKS_SHEET)
        existing = {
            self._normalize_export_link(row.get("link"))
            for row in worksheet.get_all_records()
            if str(row.get("link", "")).strip()
        }
        now = self._now()
        rows = []
        for link in links:
            normalized_link = self._normalize_export_link(link.get("link"))
            if not normalized_link or normalized_link in existing:
                continue
            existing.add(normalized_link)
            rows.append(
                self._row_from_record(
                    {
                        "link": link.get("link", ""),
                        "account_id": link.get("account_id", ""),
                        "creator_id": link.get("creator_id", ""),
                        "platform": link.get("platform", ""),
                        "exported_at": now,
                        "exported_by": actor,
                    },
                    EXPORTED_ACCOUNT_LINK_HEADERS,
                )
            )
        if rows:
            worksheet.append_rows(rows, value_input_option="USER_ENTERED")
            self._audit(actor, "export_account_links", "", f"{len(rows)} account links exported")

    def rebuild_report(self) -> None:
        creators = self._worksheet(CREATORS_SHEET).get_all_records()
        accounts = self._worksheet(ACCOUNTS_SHEET).get_all_records()
        accounts_by_creator: dict[str, dict[str, list[dict[str, object]]]] = defaultdict(lambda: defaultdict(list))

        for account in accounts:
            if account.get("status") == "archived":
                continue
            creator_id = str(account.get("creator_id", "")).strip()
            platform = str(account.get("platform", "")).strip().lower()
            profile = str(account.get("profile_url_or_username", "")).strip()
            if creator_id and platform and profile:
                accounts_by_creator[creator_id][platform].append(account)

        for platform_map in accounts_by_creator.values():
            for platform_accounts in platform_map.values():
                platform_accounts.sort(key=self._account_slot_sort_key)

        rows = []
        for creator in creators:
            if creator.get("status") == "archived":
                continue
            creator_id = str(creator.get("creator_id", "")).strip()
            if not creator_id:
                continue
            full_name = " ".join(
                str(creator.get(key, "")).strip()
                for key in ["last_name", "first_name", "middle_name"]
                if str(creator.get(key, "")).strip()
            )
            telegram = str(creator.get("telegram_username") or creator.get("telegram_id") or "").strip()
            account_map = accounts_by_creator.get(creator_id, {})
            tiktok_accounts = account_map.get("tiktok", [])
            instagram_accounts = account_map.get("instagram", [])
            vk_accounts = account_map.get("vk", [])
            rows.append(
                [
                    creator_id,
                    full_name,
                    self._normalize_creator_type(creator.get("creator_type")),
                    creator.get("phone", ""),
                    telegram,
                    self._account_report_value(tiktok_accounts, 0),
                    self._account_report_value(instagram_accounts, 0),
                    self._account_report_value(vk_accounts, 0),
                    creator.get("status", ""),
                    creator.get("created_at", ""),
                    creator.get("comment", ""),
                    self._account_report_value(tiktok_accounts, 1),
                    self._account_report_value(instagram_accounts, 1),
                    self._account_report_value(vk_accounts, 1),
                ]
            )

        report_ws = self._worksheet(REPORT_SHEET)
        report_ws.clear()
        report_ws.update("A1", [REPORT_HEADERS] + rows, value_input_option="USER_ENTERED")
        self._rebuild_human_views(creators, accounts)

    def _rebuild_human_views(self, creators: list[dict[str, object]], accounts: list[dict[str, object]]) -> None:
        stats = self._worksheet(CREATOR_STATS_SHEET).get_all_records()
        stats_by_creator = {
            str(row.get("creator_id", "")).strip(): row
            for row in stats
            if str(row.get("creator_id", "")).strip()
        }

        accounts_by_creator: dict[str, dict[str, list[dict[str, object]]]] = defaultdict(lambda: defaultdict(list))
        human_account_rows = []
        for account in accounts:
            creator_id = str(account.get("creator_id", "")).strip()
            platform = str(account.get("platform", "")).strip().lower()
            if creator_id and platform and str(account.get("status", "")).strip().lower() != "archived":
                accounts_by_creator[creator_id][platform].append(account)
            if creator_id:
                human_account_rows.append(
                    [
                        creator_id,
                        account.get("platform", ""),
                        account.get("slot", "") or "1",
                        account.get("profile_url_or_username", ""),
                        account.get("profile_name", ""),
                        account.get("source_account_name", ""),
                        account.get("login_email", ""),
                        account.get("password_ref", ""),
                        self._human_status(account.get("status")),
                        account.get("updated_at", ""),
                    ]
                )

        for platform_map in accounts_by_creator.values():
            for platform_accounts in platform_map.values():
                platform_accounts.sort(key=self._account_slot_sort_key)

        human_creator_rows = []
        human_report_rows = []
        for creator in creators:
            creator_id = str(creator.get("creator_id", "")).strip()
            if not creator_id:
                continue

            human_creator_rows.append(
                [
                    creator_id,
                    self._human_status(creator.get("status")),
                    self._human_creator_type(creator.get("creator_type")),
                    creator.get("last_name", ""),
                    creator.get("first_name", ""),
                    creator.get("middle_name", ""),
                    creator.get("phone", ""),
                    creator.get("telegram_username", ""),
                    creator.get("telegram_id", ""),
                    creator.get("comment", ""),
                    creator.get("created_at", ""),
                    creator.get("updated_at", ""),
                ]
            )

            if str(creator.get("status", "")).strip().lower() == "archived":
                continue

            account_map = accounts_by_creator.get(creator_id, {})
            tiktok_accounts = account_map.get("tiktok", [])
            instagram_accounts = account_map.get("instagram", [])
            vk_accounts = account_map.get("vk", [])
            stat = stats_by_creator.get(creator_id, {})
            telegram = str(creator.get("telegram_username") or creator.get("telegram_id") or "").strip()
            human_report_rows.append(
                [
                    creator_id,
                    self._full_name(creator),
                    self._human_creator_type(creator.get("creator_type")),
                    creator.get("phone", ""),
                    telegram,
                    self._account_report_value(tiktok_accounts, 0),
                    self._account_report_value(tiktok_accounts, 1),
                    self._account_report_value(instagram_accounts, 0),
                    self._account_report_value(instagram_accounts, 1),
                    self._account_report_value(vk_accounts, 0),
                    self._account_report_value(vk_accounts, 1),
                    stat.get("posts_7d", 0),
                    stat.get("views_7d", 0),
                    stat.get("likes_7d", 0),
                    stat.get("posts_30d", 0),
                    stat.get("views_30d", 0),
                    stat.get("likes_30d", 0),
                    stat.get("last_post_at", ""),
                    self._human_status(creator.get("status")),
                    creator.get("comment", ""),
                ]
            )

        human_stats_rows = []
        for row in stats:
            human_stats_rows.append(
                [
                    row.get("creator_id", ""),
                    row.get("full_name", ""),
                    row.get("posts_7d", 0),
                    row.get("views_7d", 0),
                    row.get("likes_7d", 0),
                    row.get("comments_7d", 0),
                    row.get("reposts_7d", 0),
                    row.get("posts_30d", 0),
                    row.get("views_30d", 0),
                    row.get("likes_30d", 0),
                    row.get("comments_30d", 0),
                    row.get("reposts_30d", 0),
                    row.get("last_post_at", ""),
                    row.get("updated_at", ""),
                ]
            )

        self._replace_sheet(HUMAN_REPORT_SHEET, HUMAN_REPORT_HEADERS, human_report_rows)
        self._replace_sheet(HUMAN_CREATORS_SHEET, HUMAN_CREATORS_HEADERS, human_creator_rows)
        self._replace_sheet(HUMAN_ACCOUNTS_SHEET, HUMAN_ACCOUNTS_HEADERS, human_account_rows)
        self._replace_sheet(HUMAN_STATS_SHEET, HUMAN_STATS_HEADERS, human_stats_rows)

    def _account_alias_candidates(
        self,
        platform: str,
        profile: str,
        source_account_name: str,
        profile_name: str,
        raw_profile: str,
    ) -> list[tuple[str, str, str]]:
        candidates = []
        for alias in [source_account_name, profile_name, profile, raw_profile]:
            alias = str(alias or "").strip()
            if alias:
                candidates.append((platform, alias, profile))
        return list(dict.fromkeys(candidates))

    def _same_account(self, account: dict[str, object], profile: str, source_account_name: str) -> bool:
        values = [
            account.get("profile_url_or_username"),
            account.get("source_account_name"),
            account.get("profile_name"),
        ]
        needles = [profile, source_account_name]
        return any(
            self._normalize_account(value) and self._normalize_account(value) == self._normalize_account(needle)
            for value in values
            for needle in needles
        )

    def _next_account_slot(self, creator_id: str, platform: str, worksheet) -> str:
        used_slots = set()
        platform_key = platform.strip().lower()
        for _, account in self._iter_records_with_rows(worksheet):
            if account.get("creator_id") != creator_id:
                continue
            if str(account.get("platform", "")).strip().lower() != platform_key:
                continue
            used_slots.add(str(account.get("slot", "")).strip() or "1")

        for slot in ["1", "2"]:
            if slot not in used_slots:
                return slot

        numeric_slots = [int(slot) for slot in used_slots if slot.isdigit()]
        return str((max(numeric_slots) if numeric_slots else 2) + 1)

    @staticmethod
    def _normalize_slot(slot: int | str | None) -> str:
        if slot is None:
            return ""
        text = str(slot).strip().lower()
        if not text:
            return ""
        text = text.replace("slot", "").replace("слот", "").replace("#", "").strip()
        return text if text.isdigit() else ""

    def _account_id(self, creator_id: str, platform: str, slot: int | str) -> str:
        return f"{creator_id}-{self._normalize(platform).upper()}-{self._normalize_slot(slot) or '1'}"

    def _account_report_value(self, accounts: list[dict[str, object]], index: int) -> str:
        if len(accounts) <= index:
            return ""
        account = accounts[index]
        profile = str(account.get("profile_url_or_username", "")).strip()
        name = str(account.get("profile_name", "") or account.get("source_account_name", "")).strip()
        if name and profile and self._normalize_account(name) != self._normalize_account(profile):
            return f"{name} | {profile}"
        return profile or name

    def _account_slot_sort_key(self, account: dict[str, object]) -> tuple[int, str]:
        slot = str(account.get("slot", "")).strip() or "1"
        try:
            slot_number = int(slot)
        except ValueError:
            slot_number = 99
        return slot_number, str(account.get("profile_url_or_username", ""))

    def _replace_sheet(self, title: str, headers: list[str], rows: list[list[object]]) -> None:
        worksheet = self._worksheet(title)
        worksheet.clear()
        worksheet.update("A1", [headers] + rows, value_input_option="USER_ENTERED")

    @staticmethod
    def _human_status(value: object) -> str:
        status = str(value or "").strip().lower()
        if status == "active":
            return "Активен"
        if status == "archived":
            return "В архиве"
        if status == "pending":
            return "На проверке"
        if status == "approved":
            return "Одобрено"
        if status == "declined":
            return "Отклонено"
        return str(value or "").strip()

    def _normalize_creator_type(self, value: object) -> str:
        text = self._normalize(value).replace("_", " ").replace("-", " ")
        text = " ".join(text.split())
        if text in {"ai", "ии", "нейро", "нейроблогер", "искусственный", "виртуальный", "бот"}:
            return "ai"
        if text in {"real", "реальный", "живой", "человек", "не ии", "нет", "нетон", "no", "false", "0"}:
            return "real"
        return "real"

    def _human_creator_type(self, value: object) -> str:
        if self._normalize_creator_type(value) == "ai":
            return "ИИ"
        return "Реальный"

    def _ensure_worksheet(self, title: str, headers: list[str], rows: int) -> None:
        if not title.startswith("BOT_"):
            raise ValueError(f"Refusing to manage non-bot worksheet: {title}")
        try:
            worksheet = self.spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            worksheet = self.spreadsheet.add_worksheet(
                title=title,
                rows=rows,
                cols=max(len(headers), 10),
            )

        existing_headers = worksheet.row_values(1)
        if not existing_headers:
            worksheet.update("A1", [headers], value_input_option="USER_ENTERED")
            return

        missing_headers = [header for header in headers if header not in existing_headers]
        if missing_headers:
            updated_headers = existing_headers + missing_headers
            worksheet.update("A1", [updated_headers], value_input_option="USER_ENTERED")

    def _worksheet(self, title: str):
        return self.spreadsheet.worksheet(title)

    def _posts_source_worksheet(self, source_sheet_title: str | None = None):
        configured_title = (source_sheet_title or self.config.posts_source_sheet or "").strip()
        if configured_title:
            try:
                worksheet = self.spreadsheet.worksheet(configured_title)
            except gspread.WorksheetNotFound:
                return None
            return worksheet if self._looks_like_posts_sheet(worksheet) else None

        for worksheet in self.spreadsheet.worksheets():
            if worksheet.title.startswith("BOT_"):
                continue
            if self._looks_like_posts_sheet(worksheet):
                return worksheet
        return None

    @staticmethod
    def _looks_like_posts_sheet(worksheet) -> bool:
        headers = {str(header).strip().lower() for header in worksheet.row_values(1)}
        required = {"сервис", "аккаунт", "дата", "просмотры"}
        return required.issubset(headers)

    @staticmethod
    def _pick(record: dict[str, object], *keys: str) -> str:
        lower_map = {str(key).strip().lower(): value for key, value in record.items()}
        for key in keys:
            value = lower_map.get(key.strip().lower())
            if value is not None:
                return str(value).strip()
        return ""

    @staticmethod
    def _number(value: object) -> int:
        text = str(value or "").strip().replace(" ", "").replace(",", ".")
        if not text or text == "-":
            return 0
        try:
            return int(float(text))
        except ValueError:
            return 0

    def _parse_date(self, value: object):
        text = str(value or "").strip()
        if not text:
            return None
        formats = [
            "%d.%m.%Y",
            "%Y-%m-%d",
            "%d.%m.%Y %H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return None

    @staticmethod
    def _full_name(record: dict[str, object]) -> str:
        return " ".join(
            str(record.get(key, "")).strip()
            for key in ["last_name", "first_name", "middle_name"]
            if str(record.get(key, "")).strip()
        )

    def _alias_key(self, platform: object, account: object) -> str:
        return f"{self._normalize(platform)}::{self._normalize_account(account)}"

    def _creator_by_alias_key(self) -> dict[str, str]:
        accounts = self._worksheet(ACCOUNTS_SHEET).get_all_records()
        aliases = self._worksheet(ACCOUNT_ALIASES_SHEET).get_all_records()
        creator_by_key: dict[str, str] = {}

        for alias in aliases:
            if str(alias.get("status", "")).strip().lower() == "archived":
                continue
            creator_id = str(alias.get("creator_id", "")).strip()
            if not creator_id:
                continue
            creator_by_key[self._alias_key(alias.get("platform"), alias.get("source_account_name"))] = creator_id
            creator_by_key[self._alias_key(alias.get("platform"), alias.get("profile_url_or_username"))] = creator_id

        for account in accounts:
            if str(account.get("status", "")).strip().lower() == "archived":
                continue
            creator_id = str(account.get("creator_id", "")).strip()
            if not creator_id:
                continue
            creator_by_key[self._alias_key(account.get("platform"), account.get("profile_url_or_username"))] = creator_id
            creator_by_key[self._alias_key(account.get("platform"), account.get("login_email"))] = creator_id
            creator_by_key[self._alias_key(account.get("platform"), account.get("source_account_name"))] = creator_id
            creator_by_key[self._alias_key(account.get("platform"), account.get("profile_name"))] = creator_id
        return creator_by_key

    def _normalize_account(self, value: object) -> str:
        text = self._normalize(value)
        for prefix in ["https://", "http://"]:
            if text.startswith(prefix):
                text = text[len(prefix) :]
        for prefix in ["www.", "m."]:
            if text.startswith(prefix):
                text = text[len(prefix) :]
        text = text.rstrip("/")
        for domain in [
            "instagram.com/",
            "tiktok.com/@",
            "tiktok.com/",
            "vk.com/",
            "vk.ru/",
            "m.vk.com/",
            "m.vk.ru/",
        ]:
            if text.startswith(domain):
                text = text[len(domain) :]
        return text.strip().lstrip("@")

    def _export_profile_link(self, platform: object, profile: object) -> str:
        platform_key = self._normalize(platform)
        handle = self._normalize_account(profile)
        if not handle or handle in {".", "-", "нет", "none", "null"}:
            return ""
        if platform_key in {"instagram", "tiktok"} and handle.isdigit():
            return ""
        if platform_key == "instagram":
            return f"https://www.instagram.com/{handle}"
        if platform_key == "tiktok":
            return f"https://www.tiktok.com/@{handle.lstrip('@')}"
        if platform_key == "vk":
            return f"https://vk.com/{handle}"
        return ""

    def _normalize_export_link(self, value: object) -> str:
        text = str(value or "").strip().lower()
        if not text:
            return ""
        text = text.replace("http://", "https://", 1)
        text = text.replace("https://vk.ru/", "https://vk.com/", 1)
        text = text.replace("https://m.vk.ru/", "https://vk.com/", 1)
        text = text.replace("https://m.vk.com/", "https://vk.com/", 1)
        text = text.replace("https://instagram.com/", "https://www.instagram.com/", 1)
        text = text.replace("https://tiktok.com/", "https://www.tiktok.com/", 1)
        return text.rstrip("/")

    def _next_creator_id(self) -> str:
        values = self._worksheet(CREATORS_SHEET).col_values(1)[1:]
        max_number = 0
        for value in values:
            if not value.startswith("CR-"):
                continue
            try:
                max_number = max(max_number, int(value.replace("CR-", "", 1)))
            except ValueError:
                continue
        return f"CR-{max_number + 1:06d}"

    def _next_access_request_id(self) -> str:
        values = self._worksheet(ACCESS_REQUESTS_SHEET).col_values(1)[1:]
        max_number = 0
        for value in values:
            if not value.startswith("AR-"):
                continue
            try:
                max_number = max(max_number, int(value.replace("AR-", "", 1)))
            except ValueError:
                continue
        return f"AR-{max_number + 1:06d}"

    def _audit(self, actor: str, action: str, creator_id: str, details: str) -> None:
        self._worksheet(AUDIT_SHEET).append_row(
            [self._now(), actor, action, creator_id, details],
            value_input_option="USER_ENTERED",
        )

    def _now(self) -> str:
        return datetime.now(self.tz).strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _row_from_record(record: dict[str, object], headers: list[str]) -> list[object]:
        return [record.get(header, "") for header in headers]

    @staticmethod
    def _record_from_row(headers: list[str], row_values: list[str]) -> dict[str, str]:
        values = row_values + [""] * max(0, len(headers) - len(row_values))
        return dict(zip(headers, values))

    @staticmethod
    def _normalize(value: object) -> str:
        return str(value or "").strip().lower().replace("ё", "е")

    @staticmethod
    def _clean_username(username: str | None) -> str:
        return str(username or "").strip().lstrip("@")

    def _is_owner_username(self, username: str | None) -> bool:
        owner = self._clean_username(self.config.owner_telegram_username).lower()
        candidate = self._clean_username(username).lower()
        return bool(owner and candidate and owner == candidate)

    def _is_owner_chat(self, chat_id: int | None, chat_username: str | None) -> bool:
        notify_chat = str(self.config.owner_notify_chat_id or "").strip()
        if notify_chat and chat_id is not None and notify_chat == str(chat_id):
            return True

        owner_username = self._clean_username(self.config.owner_telegram_username).lower()
        notify_username = self._clean_username(notify_chat).lower()
        chat_username_clean = self._clean_username(chat_username).lower()
        allowed_usernames = {value for value in [owner_username, notify_username] if value}
        return bool(chat_username_clean and chat_username_clean in allowed_usernames)

    @staticmethod
    def _find_row_by_id(worksheet, creator_id: str) -> int | None:
        for index, value in enumerate(worksheet.col_values(1), start=1):
            if value == creator_id:
                return index
        return None

    @staticmethod
    def _find_row_by_header_value(worksheet, header: str, value: str) -> int | None:
        headers = worksheet.row_values(1)
        if header not in headers:
            return None
        column_index = headers.index(header) + 1
        for index, cell_value in enumerate(worksheet.col_values(column_index), start=1):
            if str(cell_value).strip() == str(value).strip():
                return index
        return None

    @staticmethod
    def _update_row(worksheet, row_index: int, headers: list[str], record: dict[str, object]) -> None:
        end_cell = rowcol_to_a1(row_index, len(headers))
        worksheet.update(
            f"A{row_index}:{end_cell}",
            [[record.get(header, "") for header in headers]],
            value_input_option="USER_ENTERED",
        )

    @staticmethod
    def _iter_records_with_rows(worksheet):
        headers = worksheet.row_values(1)
        for row_index, row in enumerate(worksheet.get_all_values()[1:], start=2):
            yield row_index, SheetsStore._record_from_row(headers, row)
