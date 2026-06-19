from __future__ import annotations

from html import escape

from .form import ACCOUNT_PLATFORMS


def clean(value: object) -> str:
    return str(value or "").strip()


def full_name(record: dict[str, object]) -> str:
    parts = [
        clean(record.get("last_name")),
        clean(record.get("first_name")),
        clean(record.get("middle_name")),
    ]
    return " ".join(part for part in parts if part)


def creator_type_label(value: object) -> str:
    text = clean(value).lower().replace("_", " ").replace("-", " ")
    text = " ".join(text.split())
    if text in {"ai", "ии", "нейро", "нейроблогер", "искусственный", "виртуальный", "бот"}:
        return "ИИ"
    return "Реальный"


def creator_card(record: dict[str, object], accounts: list[dict[str, object]] | None = None) -> str:
    accounts = sorted(accounts or [], key=_account_sort_key)
    lines = [
        f"<b>{escape(clean(record.get('creator_id')))}</b>",
        escape(full_name(record) or "Без имени"),
        f"Тип: {escape(creator_type_label(record.get('creator_type')))}",
        f"Телефон: {escape(clean(record.get('phone')) or '-')}",
        f"Telegram: {escape(clean(record.get('telegram_username')) or clean(record.get('telegram_id')) or '-')}",
        f"Статус: {escape(clean(record.get('status')) or '-')}",
    ]

    for account in accounts:
        if clean(account.get("status")).lower() == "archived":
            continue
        platform = clean(account.get("platform"))
        slot = clean(account.get("slot")) or "1"
        profile = clean(account.get("profile_url_or_username"))
        profile_name = clean(account.get("profile_name"))
        source_name = clean(account.get("source_account_name"))
        label = f"{platform} {slot}" if slot else platform

        if platform or profile:
            if profile_name and profile_name != source_name:
                lines.append(f"{escape(label)}: {escape(profile_name)} — {escape(profile or '-')}")
            else:
                lines.append(f"{escape(label)}: {escape(profile or '-')}")
        if source_name and source_name != profile:
            lines.append(f"{escape(label)} в постах: {escape(source_name)}")

    comment = clean(record.get("comment"))
    if comment:
        lines.append(f"Комментарий: {escape(comment)}")

    return "\n".join(lines)


def form_summary(data: dict[str, str]) -> str:
    labels = []
    if clean(data.get("last_name")):
        labels.append(("Фамилия", "last_name"))
    labels.append(("Имя", "first_name"))
    if clean(data.get("middle_name")):
        labels.append(("Отчество", "middle_name"))
    if clean(data.get("creator_type")):
        labels.append(("Тип блогера", "creator_type"))
    labels.extend(
        [
            ("Телефон", "phone"),
            ("Telegram", "telegram_username"),
        ]
    )

    for platform, profile_key, login_key, password_key, slot in ACCOUNT_PLATFORMS:
        if not any(clean(data.get(key)) for key in (profile_key, login_key, password_key)):
            continue
        labels.append((f"{platform} {slot}", profile_key))
        labels.append((f"{platform} {slot} логин", login_key))
        labels.append((f"{platform} {slot} пароль/доступ", password_key))

    if clean(data.get("comment")):
        labels.append(("Комментарий", "comment"))

    lines = ["<b>Проверим карточку перед сохранением:</b>"]
    for label, key in labels:
        value = clean(data.get(key)) or "-"
        lines.append(f"{escape(label)}: {escape(value)}")
    lines.append("\nИмена аккаунтов для постов бот попробует получить сам из соцсетей/ссылок.")
    return "\n".join(lines)


def _account_sort_key(account: dict[str, object]) -> tuple[int, int, str]:
    platform_order = {"tiktok": 1, "instagram": 2, "vk": 3}
    platform = clean(account.get("platform")).lower()
    try:
        slot = int(clean(account.get("slot")) or "1")
    except ValueError:
        slot = 99
    return platform_order.get(platform, 99), slot, clean(account.get("profile_url_or_username"))
