"""The API: thin, the services do the work. Every answer is JSON; what changes comes over `/api/events`.

One file per topic, each with a `router` of its own; `common.py` has what they share.
"""
from fastapi import APIRouter

from specter_app.routes import application, assistant, objects, recorder, scripts, suite, ui

router = APIRouter()
for topic in (application, assistant, objects, recorder, scripts, suite, ui):
    router.include_router(topic.router)
