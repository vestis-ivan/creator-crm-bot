from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape
from urllib.parse import urlparse

import requests


PLATFORM_NAMES = {
    "tiktok": "TikTok",
    "tt": "TikTok",
    "instagram": "Instagram",
    "inst": "Instagram",
    "insta": "Instagram",
    "ig": "Instagram",
    "vk": "VK",
    "vkontakte": "VK",
    "вк": "VK",
}


@dataclass(frozen=True)
class ProfileLookup:
    platform: str
    profile_url_or_username: str
    source_account_name: str
    profile_name: str
    source: str


def normalize_platform(value: str) -> str:
    return PLATFORM_NAMES.get(value.strip().lower(), value.strip())


def resolve_profile(platform: str, value: str) -> ProfileLookup:
    normalized_platform = normalize_platform(platform)
    raw_value = value.strip()
    handle = extract_handle(normalized_platform, raw_value)
    canonical_url = canonical_profile_url(normalized_platform, handle or raw_value)

    page_title = ""
    final_url = canonical_url or raw_value
    if canonical_url:
        page_title, final_url = _fetch_title(canonical_url)
        final_handle = extract_handle(normalized_platform, final_url)
        if final_handle:
            handle = final_handle

    title_handle = _handle_from_title(normalized_platform, page_title)
    source_account_name = title_handle or handle or raw_value.lstrip("@")
    clean_title = _clean_profile_title(normalized_platform, page_title)
    if _is_generic_title(normalized_platform, clean_title, source_account_name):
        clean_title = ""
    profile_name = clean_title or source_account_name
    source = "social_page" if page_title else "url"

    return ProfileLookup(
        platform=normalized_platform,
        profile_url_or_username=final_url or raw_value,
        source_account_name=source_account_name,
        profile_name=profile_name,
        source=source,
    )


def extract_handle(platform: str, value: str) -> str:
    text = value.strip()
    if not text:
        return ""
    if text.startswith("@"):
        return text.lstrip("@").split("?", 1)[0].split("#", 1)[0].strip("/")

    if "://" not in text:
        host_hint = text.split("/", 1)[0].lower().removeprefix("www.").removeprefix("m.")
        known_social_host = any(
            host_hint.endswith(domain) for domain in ["instagram.com", "tiktok.com", "vk.com", "vk.ru"]
        )
        if "/" not in text and not known_social_host:
            return text.split("?", 1)[0].split("#", 1)[0].strip("/").lstrip("@")
        if "." in host_hint:
            text = f"https://{text}"

    parsed = urlparse(text)
    if parsed.netloc:
        host = parsed.netloc.lower().removeprefix("www.").removeprefix("m.")
        path_parts = [part for part in parsed.path.split("/") if part]
        if not path_parts:
            return ""

        first = path_parts[0].strip()
        platform_key = normalize_platform(platform).lower()

        if platform_key == "instagram":
            if host.endswith("instagram.com") and first.lower() not in {"p", "reel", "stories", "explore", "direct"}:
                return first.lstrip("@")
            if first.lower() == "stories" and len(path_parts) > 1:
                return path_parts[1].lstrip("@")
        if platform_key == "tiktok":
            if host.endswith("tiktok.com"):
                return first.lstrip("@")
        if platform_key == "vk":
            if host.endswith("vk.com") or host.endswith("vk.ru"):
                return first.lstrip("@")
        return first.lstrip("@")

    return text.strip().lstrip("@").split("?", 1)[0].split("#", 1)[0].strip("/")


def canonical_profile_url(platform: str, value: str) -> str:
    handle = extract_handle(platform, value)
    if not handle:
        return value.strip()

    platform_key = normalize_platform(platform).lower()
    if platform_key == "instagram":
        return f"https://www.instagram.com/{handle}/"
    if platform_key == "tiktok":
        return f"https://www.tiktok.com/@{handle}"
    if platform_key == "vk":
        return f"https://vk.com/{handle}"
    return value.strip()


def _fetch_title(url: str) -> tuple[str, str]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
        ),
        "Accept-Language": "ru,en;q=0.9",
    }
    try:
        response = requests.get(url, headers=headers, timeout=2, allow_redirects=True)
        response.raise_for_status()
    except requests.RequestException:
        return "", url

    html = response.text[:300_000]
    title = _meta_title(html) or _html_title(html)
    return title, response.url or url


def _meta_title(html: str) -> str:
    for tag in re.findall(r"<meta\s+[^>]+>", html, flags=re.IGNORECASE):
        lowered = tag.lower()
        if "og:title" not in lowered and "twitter:title" not in lowered:
            continue
        content = re.search(r"""content=["']([^"']*)["']""", tag, flags=re.IGNORECASE)
        if content:
            return _collapse(unescape(content.group(1)))
    return ""


def _html_title(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return ""
    return _collapse(unescape(re.sub(r"<[^>]+>", " ", match.group(1))))


def _handle_from_title(platform: str, title: str) -> str:
    if normalize_platform(platform).lower() in {"instagram", "tiktok"}:
        match = re.search(r"@([A-Za-z0-9._]+)", title)
        if match:
            return match.group(1).strip(".")
    return ""


def _clean_profile_title(platform: str, title: str) -> str:
    text = _collapse(title)
    if not text:
        return ""

    platform_key = normalize_platform(platform).lower()
    if platform_key == "instagram":
        text = re.split(r"\s*[•|]\s*Instagram", text, maxsplit=1, flags=re.IGNORECASE)[0]
    elif platform_key == "tiktok":
        text = re.split(r"\s*[|•]\s*TikTok", text, maxsplit=1, flags=re.IGNORECASE)[0]
    elif platform_key == "vk":
        text = re.split(r"\s*[|•]\s*(VK|ВКонтакте)", text, maxsplit=1, flags=re.IGNORECASE)[0]
    return _collapse(text)


def _is_generic_title(platform: str, title: str, source_account_name: str) -> bool:
    text = _collapse(title).lower()
    if not text:
        return True
    if text in {"instagram", "tik tok", "tiktok", "tiktok - make your day", "vk", "вконтакте"}:
        return True

    platform_key = normalize_platform(platform).lower()
    source = source_account_name.lower().lstrip("@")
    if platform_key in {"instagram", "tiktok"} and source and source not in text:
        return True
    if platform_key == "vk" and source and text == "вконтакте":
        return True
    return False


def _collapse(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()
