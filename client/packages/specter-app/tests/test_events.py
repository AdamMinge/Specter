from __future__ import annotations

from specter_app.events import Batcher
from specter_fake.testing import wait_for


def test_an_error_does_not_end_the_batcher() -> None:
    flushed: list[int] = []

    def flush() -> None:
        flushed.append(1)
        if len(flushed) == 1:
            raise ValueError("once")

    batcher = Batcher(0.01, flush, "specter-test")
    try:
        batcher.poke()
        wait_for(lambda: flushed)
        batcher.poke()
        wait_for(lambda: len(flushed) == 2)
    finally:
        batcher.close()
