"""Runs and debugs Specter scripts, each in a process of its own."""
from specter_debugger.events import Breakpoint
from specter_debugger.process import Job, ScriptProcess

__version__ = "0.2.0"

__all__ = ["Breakpoint", "Job", "ScriptProcess"]
