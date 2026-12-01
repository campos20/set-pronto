"""User-facing errors.

The API returns {"error_code": ...}; the renderer maps codes to i18n messages.
"""

from __future__ import annotations


class AppError(Exception):
    status_code = 400

    def __init__(self, error_code: str, message: str | None = None, **details: object) -> None:
        super().__init__(message or error_code)
        self.error_code = error_code
        self.details = details


class NotFound(AppError):
    status_code = 404


class Conflict(AppError):
    status_code = 409
