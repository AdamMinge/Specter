"""A server library that does not fit the application is refused before it goes into it."""
import subprocess
import sys

import pytest

from specter.client import fits
from specter.client.attach import AttachException, attach_to_existing_process
from specter.client.fits import Build
from specter.client.ports import choose_port

LIBRARY = b"\x7fELF\0\0specter-build: version=0.0.1 qt=6.8.2 kind=release compiler=GCC 14.2.0\0\0rest"
QT = b"junk\0Qt %b (x86_64-little_endian-lp64 shared (dynamic) %b build; by GCC 14.2.0)\0junk"


def test_what_a_library_was_built_with(tmp_path):
    file = tmp_path / "libspecter.so"
    file.write_bytes(LIBRARY)
    assert fits.library_build(str(file)) == Build((6, 8, 2), False, "GCC 14.2.0")
    file.write_bytes(b"an older one")
    assert fits.library_build(str(file)) is None
    file.write_bytes(b"")
    assert fits.library_build(str(file)) is None
    assert fits.library_build(str(tmp_path / "nothing")) is None


@pytest.mark.parametrize("application, windows, words", [
    (Build((6, 8, 0), False), True, ""),
    (Build((6, 9, 1), False), True, ""),
    (Build((6, 5, 3), False), True, "built with Qt 6.8.2, and the application has the older Qt 6.5.3"),
    (Build((5, 15, 2), False), True, "uses Qt 5.15.2, and this Specter server library is for Qt 6. Specter needs an application with Qt 6"),
    (Build((6, 8, 2), True), True, "use specter-d.dll, which `./dev build --debug` makes"),
    (Build((6, 8, 2), True), False, ""),
    (None, True, ""),
])
def test_what_fits(application, windows, words):
    said = fits.why_not(Build((6, 8, 2), False), application, windows)
    assert words in said and bool(said) == bool(words)


@pytest.mark.skipif(sys.platform != "linux", reason="the process maps a file that only looks like Qt")
def test_the_wrong_library_is_not_injected(tmp_path):
    library, qt = tmp_path / "libspecter.so", tmp_path / "libQt6Core.so.6.5.3"
    library.write_bytes(LIBRARY)
    qt.write_bytes(QT % (b"6.5.3", b"release") + bytes(5000))
    code = "import mmap,sys,time; f = open(sys.argv[1], 'rb'); m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ); print('ready', flush=True); time.sleep(60)"
    process = subprocess.Popen([sys.executable, "-c", code, str(qt)], stdout=subprocess.PIPE)
    try:
        assert process.stdout is not None and process.stdout.readline() == b"ready\n"
        assert fits.application_build(process.pid) == Build((6, 5, 3), False)
        with pytest.raises(AttachException, match="does not fit .* older Qt 6.5.3"):
            attach_to_existing_process("127.0.0.1", choose_port("127.0.0.1", 0), process.pid, str(library))
        assert process.poll() is None, "nothing has happened to the application"
    finally:
        process.kill()
        process.wait()
