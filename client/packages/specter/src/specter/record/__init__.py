"""Recording what a user does, and turning it into a test script."""
from specter.record.emit import GeneratedScript, generate, generate_scripts
from specter.record.ingest import RecordingError, RecordingSession
from specter.record.model import Event, ObjectRef, Recording
from specter.record.smallest import description, matches, name_for, smallest_query

__all__ = ["Event", "GeneratedScript", "ObjectRef", "Recording", "RecordingError",
           "RecordingSession", "description", "generate", "generate_scripts", "matches", "name_for", "smallest_query"]
