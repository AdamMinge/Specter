"""What an AI assistant does with a real Qt application, through `specter mcp`."""
import asyncio
import os
import sys
from pathlib import Path

from conftest import APP, LIBRARY
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters


def test_the_way_of_an_assistant(tmp_path: Path) -> None:
    async def way() -> None:
        environment = {**os.environ, "SPECTER_HOME": str(tmp_path / "home")}
        server = StdioServerParameters(command=sys.executable, args=["-m", "specter_app", "mcp", "--alone", "--library", LIBRARY], env=environment)
        async with Client(server) as assistant:
            async def call(tool: str, there: str = "", /, **arguments: object) -> str:
                answer = await assistant.call_tool(tool, arguments)
                said = "\n".join(part.text if part.type == "text" else f"<{part.type}>" for part in answer.content)
                assert not answer.is_error and there in said, f"{tool}: {said}"
                return said

            await call("start_application", "shop", path=APP)
            await call("show_objects", "nameEdit")
            await call("set_value", object="nameEdit", value="Zoë")
            await call("show_objects", "Zoë")  # what is in a field
            await call("set_value", object="ageSpin", value=33)
            await call("click", object="addButton")
            await call("check_property", object="stateLabel", name="text", expected="Added Zoë")
            await call("take_picture", "<image>")
            await call("press_key", object="nameEdit", key="Ctrl+A")
            await call("type_text", object="nameEdit", text="Bob")
            await call("perform", object="tabs", action="setCurrentIndex", arguments={"index": 2})
            await call("perform", object="shelfList", action="dragDrop", arguments={"target": "basketList", "item": "Hammer"})
            await call("read_items", "Hammer", object="basketList")
            await call("perform", object="tabs", action="setCurrentIndex", arguments={"index": 0})
            suite = str(tmp_path / "suite")
            await call("open_suite", path=suite, create=True)
            await call("set_suite_application", path=APP)
            await call("save_steps_as_test", name="first", numbers=[1, 2, 3, 4])
            await call("run_python", "Bob", code="m.waitForObject(names.nameEdit).text")
            await call("set_value", object="passwordEdit", value="geheim")
            for look in ("show_objects", "show_steps"):
                assert "geheim" not in await call(look, "passwordEdit"), look
            await call("leave_application")
            await call("run_tests", "passed     test_first")

    asyncio.run(asyncio.wait_for(way(), 100))
