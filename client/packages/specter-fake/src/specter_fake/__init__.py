"""A stand-in for an application with the Specter server in it: for developing and testing the client without Qt."""
from specter_fake.app import FakeApp
from specter_fake.server import FakeServer
from specter_fake.user import FakeUser

__version__ = "0.2.0"

__all__ = ["FakeApp", "FakeServer", "FakeUser"]
