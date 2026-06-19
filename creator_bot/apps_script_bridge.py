from __future__ import annotations

import json
import logging
import random
import time
from dataclasses import dataclass
from typing import Any

import gspread
import requests


logger = logging.getLogger(__name__)

# Операции, результат которых можно безопасно кэшировать на короткий TTL.
READ_OPS = {
    "row_values",
    "col_values",
    "get_all_values",
    "get_all_records",
    "sheet_exists",
    "worksheets",
}
# Любая из этих операций меняет данные книги -> кэш чтений сбрасывается.
WRITE_OPS = {
    "append_row",
    "append_rows",
    "update",
    "clear",
    "hide_sheet",
    "show_sheet",
    "move_sheet",
    "add_worksheet",
}
# Коды, на которых имеет смысл повторить запрос (rate limit / временные сбои).
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class AppsScriptError(RuntimeError):
    pass


@dataclass
class AppsScriptWorksheet:
    spreadsheet: "AppsScriptSpreadsheet"
    title: str

    def row_values(self, row: int) -> list[str]:
        return self.spreadsheet.call("row_values", {"sheet": self.title, "row": row})["values"]

    def col_values(self, col: int) -> list[str]:
        return self.spreadsheet.call("col_values", {"sheet": self.title, "col": col})["values"]

    def get_all_values(self) -> list[list[str]]:
        return self.spreadsheet.call("get_all_values", {"sheet": self.title})["values"]

    def get_all_records(self) -> list[dict[str, Any]]:
        return self.spreadsheet.call("get_all_records", {"sheet": self.title})["records"]

    def append_row(self, row: list[Any], value_input_option: str = "USER_ENTERED") -> None:
        self.spreadsheet.call(
            "append_row",
            {
                "sheet": self.title,
                "row": row,
                "valueInputOption": value_input_option,
            },
        )

    def append_rows(self, rows: list[list[Any]], value_input_option: str = "USER_ENTERED") -> None:
        self.spreadsheet.call(
            "append_rows",
            {
                "sheet": self.title,
                "rows": rows,
                "valueInputOption": value_input_option,
            },
        )

    def update(self, range_name: str, values: list[list[Any]], value_input_option: str = "USER_ENTERED") -> None:
        self.spreadsheet.call(
            "update",
            {
                "sheet": self.title,
                "range": range_name,
                "values": values,
                "valueInputOption": value_input_option,
            },
        )

    def clear(self) -> None:
        self.spreadsheet.call("clear", {"sheet": self.title})

    def hide(self) -> None:
        self.spreadsheet.call("hide_sheet", {"sheet": self.title})

    def show(self) -> None:
        self.spreadsheet.call("show_sheet", {"sheet": self.title})

    def move(self, index: int) -> None:
        self.spreadsheet.call("move_sheet", {"sheet": self.title, "index": index})


class AppsScriptSpreadsheet:
    def __init__(
        self,
        url: str,
        secret: str,
        timeout_seconds: int = 60,
        cache_ttl_seconds: float = 15.0,
        max_attempts: int = 4,
    ):
        self.url = url
        self.secret = secret
        self.timeout_seconds = timeout_seconds
        self.cache_ttl_seconds = cache_ttl_seconds
        self.max_attempts = max(1, max_attempts)
        # key -> (expires_at_monotonic, data)
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def call(self, op: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}

        cache_key: str | None = None
        if op in READ_OPS and self.cache_ttl_seconds > 0:
            cache_key = op + "|" + json.dumps(payload, sort_keys=True, default=str)
            cached = self._cache.get(cache_key)
            if cached is not None and cached[0] > time.monotonic():
                return cached[1]

        data = self._request(op, payload)

        if op in WRITE_OPS:
            # Данные изменились — весь кэш чтений мог устареть.
            self._cache.clear()
        elif cache_key is not None:
            self._cache[cache_key] = (time.monotonic() + self.cache_ttl_seconds, data)

        return data

    def _request(self, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = {
            "secret": self.secret,
            "op": op,
            "payload": payload,
        }
        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = requests.post(self.url, json=body, timeout=self.timeout_seconds)
            except requests.RequestException as exc:
                last_error = exc
                if attempt >= self.max_attempts:
                    raise AppsScriptError(
                        f"Apps Script network error after {attempt} attempts: {exc}"
                    ) from exc
                self._sleep_backoff(op, attempt, str(exc))
                continue

            if response.status_code in RETRYABLE_STATUS and attempt < self.max_attempts:
                self._sleep_backoff(op, attempt, f"HTTP {response.status_code}")
                continue

            response.raise_for_status()
            data = response.json()
            if not data.get("ok"):
                message = str(data.get("error", "Apps Script bridge error"))
                if message == "worksheet_not_found":
                    raise gspread.WorksheetNotFound(message)
                raise AppsScriptError(message)
            return data

        raise AppsScriptError(
            f"Apps Script request '{op}' failed after {self.max_attempts} attempts"
        ) from last_error

    def _sleep_backoff(self, op: str, attempt: int, reason: str) -> None:
        delay = min(8.0, 2.0 ** (attempt - 1)) + random.uniform(0.0, 0.5)
        logger.warning(
            "Apps Script '%s' retry %s/%s in %.1fs (%s)",
            op,
            attempt,
            self.max_attempts,
            delay,
            reason,
        )
        time.sleep(delay)

    def worksheet(self, title: str) -> AppsScriptWorksheet:
        exists = self.call("sheet_exists", {"sheet": title}).get("exists")
        if not exists:
            raise gspread.WorksheetNotFound(title)
        return AppsScriptWorksheet(self, title)

    def add_worksheet(self, title: str, rows: int, cols: int) -> AppsScriptWorksheet:
        self.call("add_worksheet", {"sheet": title, "rows": rows, "cols": cols})
        return AppsScriptWorksheet(self, title)

    def worksheets(self) -> list[AppsScriptWorksheet]:
        titles = self.call("worksheets")["sheets"]
        return [AppsScriptWorksheet(self, title) for title in titles]
