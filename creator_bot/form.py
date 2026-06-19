from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FormField:
    key: str
    prompt: str
    required: bool = False


FORM_FIELDS = [
    FormField("last_name", "Фамилия", True),
    FormField("first_name", "Имя", True),
    FormField("middle_name", "Отчество"),
    FormField("creator_type", "Тип блогера: если вы реальный блогер, нажмите «Пропустить»; если ИИ-блогер, напишите ИИ"),
    FormField("phone", "Телефон", True),
    FormField("telegram_username", "Telegram username или ссылка"),
    FormField("telegram_id", "Telegram ID, если знаете"),
    FormField("tiktok_profile", "Скиньте ссылку на первый TikTok аккаунт"),
    FormField("tiktok_login", "Логин от первого TikTok аккаунта"),
    FormField("tiktok_password_ref", "Пароль/ссылка на пароль от первого TikTok аккаунта"),
    FormField("tiktok_profile_2", "Скиньте ссылку на второй TikTok аккаунт"),
    FormField("tiktok_login_2", "Логин от второго TikTok аккаунта"),
    FormField("tiktok_password_ref_2", "Пароль/ссылка на пароль от второго TikTok аккаунта"),
    FormField("instagram_profile", "Скиньте ссылку на первый Instagram аккаунт"),
    FormField("instagram_login", "Логин от первого Instagram аккаунта"),
    FormField("instagram_password_ref", "Пароль/ссылка на пароль от первого Instagram аккаунта"),
    FormField("instagram_profile_2", "Скиньте ссылку на второй Instagram аккаунт"),
    FormField("instagram_login_2", "Логин от второго Instagram аккаунта"),
    FormField("instagram_password_ref_2", "Пароль/ссылка на пароль от второго Instagram аккаунта"),
    FormField("vk_profile", "Скиньте ссылку на первый VK аккаунт"),
    FormField("vk_login", "Логин от первого VK аккаунта"),
    FormField("vk_password_ref", "Пароль/ссылка на пароль от первого VK аккаунта"),
    FormField("vk_profile_2", "Скиньте ссылку на второй VK аккаунт"),
    FormField("vk_login_2", "Логин от второго VK аккаунта"),
    FormField("vk_password_ref_2", "Пароль/ссылка на пароль от второго VK аккаунта"),
    FormField("comment", "Комментарий"),
]


SELF_ACCOUNT_FIELD_MAP = {
    "tiktok_account": ("tiktok_profile", "tiktok_login", "tiktok_password_ref"),
    "tiktok_account_2": ("tiktok_profile_2", "tiktok_login_2", "tiktok_password_ref_2"),
    "instagram_account": ("instagram_profile", "instagram_login", "instagram_password_ref"),
    "instagram_account_2": ("instagram_profile_2", "instagram_login_2", "instagram_password_ref_2"),
    "vk_account": ("vk_profile", "vk_login", "vk_password_ref"),
    "vk_account_2": ("vk_profile_2", "vk_login_2", "vk_password_ref_2"),
}


SELF_FORM_FIELDS = [
    FormField("first_name", "Имя / как вас записать в отчете", True),
    FormField("telegram_username", "Telegram @ник, например @username"),
    FormField("phone", "Телефон", True),
    FormField("tiktok_account", "Первый TikTok: ссылка, логин и пароль одним сообщением"),
    FormField("tiktok_account_2", "Второй TikTok: ссылка, логин и пароль одним сообщением"),
    FormField("instagram_account", "Первый Instagram: ссылка, логин и пароль одним сообщением"),
    FormField("instagram_account_2", "Второй Instagram: ссылка, логин и пароль одним сообщением"),
    FormField("vk_account", "Первый VK: ссылка, логин и пароль одним сообщением"),
    FormField("vk_account_2", "Второй VK: ссылка, логин и пароль одним сообщением"),
]


ACCOUNT_PLATFORMS = [
    ("TikTok", "tiktok_profile", "tiktok_login", "tiktok_password_ref", 1),
    ("TikTok", "tiktok_profile_2", "tiktok_login_2", "tiktok_password_ref_2", 2),
    ("Instagram", "instagram_profile", "instagram_login", "instagram_password_ref", 1),
    ("Instagram", "instagram_profile_2", "instagram_login_2", "instagram_password_ref_2", 2),
    ("VK", "vk_profile", "vk_login", "vk_password_ref", 1),
    ("VK", "vk_profile_2", "vk_login_2", "vk_password_ref_2", 2),
]
