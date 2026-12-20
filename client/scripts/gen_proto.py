"""Generate the Python protocol code from the one `specter.proto`, which lives with the server.

    uv run python scripts/gen_proto.py          write packages/specter/src/specter/proto/specter_pb2*.py
    uv run python scripts/gen_proto.py --check  fail when those files do not match the .proto (part of scripts/check.py)
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROTO = ROOT.parent / "server" / "proto" / "specter" / "specter.proto"
TARGET = ROOT / "packages" / "specter" / "src" / "specter" / "proto"
NAMES = ("specter_pb2.py", "specter_pb2_grpc.py")


def generate(into: Path) -> dict[str, str]:
    """The generated files by name. Compiled as `specter/proto/specter.proto`, so that the module imports itself right."""
    source = into / "specter" / "proto"
    source.mkdir(parents=True)
    (source / "specter.proto").write_bytes(PROTO.read_bytes())
    subprocess.run(
        [sys.executable, "-m", "grpc_tools.protoc", f"-I{into}", f"--python_out={into}", f"--grpc_python_out={into}",
         "specter/proto/specter.proto"],
        check=True, cwd=into,
    )
    return {name: (source / name).read_text(encoding="utf-8") for name in NAMES}


def without_versions(text: str) -> str:
    """The text without the generator's own version, which says nothing about the protocol."""
    text = re.sub(r"(?m)^# Protobuf Python Version: .*$|^GRPC_GENERATED_VERSION = .*$", "", text)
    return re.sub(r"ValidateProtobufRuntimeVersion\(.*?\)", "", text, flags=re.S)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only compare, write nothing")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="specter-proto-") as folder:
        files = generate(Path(folder))
    if args.check:
        stale = [name for name, text in files.items()
                 if not (TARGET / name).is_file()
                 or without_versions((TARGET / name).read_text(encoding="utf-8")) != without_versions(text)]
        if stale:
            print(f"{', '.join(stale)} do not match {PROTO.name}: run scripts/gen_proto.py")
        return 1 if stale else 0
    for name, text in files.items():
        (TARGET / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {(TARGET / name).relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
