"""Runs first in the packaged programs, before PyInstaller's own hooks: they point Qt to the Qt that Specter brings,
and the applications that Specter starts must not get that (see specter.client.programs)."""
import os
import sys

sys._specter_environment = dict(os.environ)  # type: ignore[attr-defined]
