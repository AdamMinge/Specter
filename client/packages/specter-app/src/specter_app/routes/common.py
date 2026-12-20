"""What the routes of every topic share."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request, Response
from pydantic import BaseModel

from specter_app.context import AppContext


def context(request: Request) -> AppContext:
    ctx: AppContext = request.app.state.ctx
    return ctx


async def _a_place(request: Request) -> AsyncIterator[None]:
    places: asyncio.Semaphore = request.app.state.places
    async with places:
        yield


Ctx = Annotated[AppContext, Depends(context)]
# Requests are answered by a limited number of threads. Those that wait for the application get a part of them: when it
# hangs, files can still be saved and it can still be disconnected.
PLACES = 20
ASKS_THE_APPLICATION = Depends(_a_place)
OK = {"ok": True}


class Body(BaseModel, extra="forbid"):
    pass


def png(data: bytes) -> Response:
    # A picture's address is never used for another one.
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, max-age=3600, immutable"})
