"""Errors whose message is written for the user; the server turns them into answers (see `server.create_app`)."""
from __future__ import annotations


class AppError(Exception):
    """It cannot be done, and the message says why (HTTP 400)."""


class NotNow(AppError):
    """It could be done at another time: something is running, or there is no connection (HTTP 409)."""


class Cancelled(AppError):
    """The user ended it before it was done; the page has nothing to say about it (HTTP 409, code "cancelled")."""


class Exists(AppError):
    """Something of that name is there; the page asks whether to replace it (HTTP 409, code "exists")."""


class Missing(AppError):
    """There is no such thing (HTTP 404)."""
