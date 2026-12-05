"""
JARVIS OMEGA - Tool Registry Tests
===================================
Tests for the tool registry system.
"""

import pytest

from tools import (
    Tool,
    ToolMetadata,
    ToolParameter,
    ToolRegistry,
    ToolResult,
    ToolValidationError,
)
from tools.builtin import file_tools


@pytest.fixture
def tool_registry():
    """Create tool registry with built-in tools for tests."""
    return ToolRegistry(register_builtin=True)


@pytest.fixture
def isolated_workspace(tmp_path):
    """Redirect built-in file tools and security policy to a temporary workspace."""
    from security.security_governance import (
        PermissionCategory,
        PermissionDecision,
        reset_security_governance,
    )

    previous = file_tools.get_workspace().workspace_root
    file_tools.set_workspace_root(tmp_path)
    gov = reset_security_governance(tmp_path / "security_policy.json")
    gov.set_permission(
        PermissionCategory.FILESYSTEM,
        PermissionDecision.ALLOW_SCOPED,
        allowed_scopes=[str(tmp_path)],
    )
    try:
        yield tmp_path
    finally:
        file_tools.set_workspace_root(previous)
        reset_security_governance()


def test_tool_registry_initialization(tool_registry):
    """Test tool registry initializes with built-in tools."""
    tools = tool_registry.list_tools()
    assert len(tools) > 0

    tool_names = [t["name"] for t in tools]
    for expected in (
        "file_read",
        "file_write",
        "file_list",
        "file_delete",
        "web_search",
        "fetch_page",
        "system_info",
        "process_list",
        "browser_navigate",
        "webhook_send",
    ):
        assert expected in tool_names


def test_tool_registration(tool_registry):
    """Test registering custom tools via Tool wrapper and metadata."""
    def custom_tool(param: str) -> str:
        return f"custom: {param}"

    tool = Tool(
        name="custom_tool",
        description="A custom test tool",
        parameters={
            "type": "object",
            "properties": {
                "param": {"type": "string"},
            },
            "required": ["param"],
        },
        function=custom_tool,
        category="test",
    )

    tool_registry.register(tool)

    tools = tool_registry.list_tools()
    tool_names = [t["name"] for t in tools]
    assert "custom_tool" in tool_names


def test_tool_unregistration(tool_registry):
    """Test unregistering tools."""
    def custom_tool() -> str:
        return "test"

    tool = Tool(
        name="temp_tool",
        description="Temporary tool",
        parameters={},
        function=custom_tool,
    )
    tool_registry.register(tool)
    assert tool_registry.has_tool("temp_tool")

    success = tool_registry.unregister("temp_tool")
    assert success is True
    assert tool_registry.has_tool("temp_tool") is False

    tools = tool_registry.list_tools()
    tool_names = [t["name"] for t in tools]
    assert "temp_tool" not in tool_names


@pytest.mark.asyncio
async def test_custom_tool_execution_and_result(tool_registry):
    """Test executing a custom Tool with both raw and ToolResult modes."""
    def greet(name: str) -> str:
        return f"hello {name}"

    tool_registry.register(
        Tool(
            name="greet_tool",
            description="Greet a user",
            parameters={
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
            function=greet,
            category="test",
        )
    )

    raw = await tool_registry.execute("greet_tool", {"name": "JARVIS"})
    assert raw == "hello JARVIS"

    structured = await tool_registry.execute_result("greet_tool", {"name": "OMEGA"})
    assert isinstance(structured, ToolResult)
    assert structured.success is True
    assert structured.result == "hello OMEGA"
    assert structured.error is None


@pytest.mark.asyncio
async def test_tool_execution_success(tool_registry):
    """Test successful built-in system_info tool execution."""
    result = await tool_registry.execute_result("system_info", {"detailed": False})
    assert result.success is True
    assert result.result["success"] is True
    info = result.result["info"]
    assert "platform" in info
    assert "python_version" in info


@pytest.mark.asyncio
async def test_tool_execution_not_found(tool_registry):
    """Test executing non-existent tool in both ToolResult and raw modes."""
    result = await tool_registry.execute("nonexistent_tool", {}, return_result=True)
    assert isinstance(result, ToolResult)
    assert result.success is False
    assert result.error is not None
    assert "not found" in result.error.lower()

    with pytest.raises(KeyError):
        await tool_registry.execute("nonexistent_tool", {})


@pytest.mark.asyncio
async def test_tool_validation_error(tool_registry):
    """Test parameter validation failure in raw and ToolResult modes."""
    tool_registry.register(
        "strict_tool",
        lambda params: params,
        ToolMetadata(
            name="strict_tool",
            description="Requires integer count",
            parameters=[ToolParameter("count", "integer", "Count", required=True)],
        ),
    )

    with pytest.raises(ToolValidationError):
        await tool_registry.execute("strict_tool", {"count": "bad"})

    res = await tool_registry.execute_result("strict_tool", {})
    assert res.success is False
    assert res.error is not None
    assert "missing required parameter" in res.error.lower()


@pytest.mark.asyncio
async def test_file_operations(tool_registry, isolated_workspace):
    """Test built-in file read/write/list/delete operations inside isolated workspace."""
    test_path = "jarvis_test_file.txt"
    test_content = "Test file content"

    # Write (using approved single-use token or scoped write permission)
    from security.security_governance import get_security_governance
    gov = get_security_governance()

    write_first = await tool_registry.execute_result("file_write", {
        "path": test_path,
        "content": test_content,
    })
    if not write_first.success and write_first.metadata.get("approval_required"):
        aid = write_first.metadata["approval_request"]["approval_id"]
        gov.resolve_approval(aid, True, user_id="dev_local")
        tok = gov.get_approval_token(aid, user_id="dev_local")
        write_res = await tool_registry.execute_result(
            "file_write",
            {"path": test_path, "content": test_content},
            approval_token=tok,
        )
    else:
        write_res = write_first
    assert write_res.success is True
    assert write_res.result["success"] is True

    # Read
    read_res = await tool_registry.execute_result("file_read", {
        "path": test_path,
    })
    assert read_res.success is True
    assert read_res.result["success"] is True
    assert read_res.result["content"] == test_content

    # List
    list_res = await tool_registry.execute_result("file_list", {
        "path": ".",
        "pattern": "jarvis_test*",
    })
    assert list_res.success is True
    assert list_res.result["success"] is True
    assert list_res.result["count"] == 1
    assert list_res.result["files"][0]["name"] == test_path

    # Delete requires approval (Level 3 destructive): fail-closed first, then execute with single-use token
    del_blocked = await tool_registry.execute_result("file_delete", {"path": test_path})
    assert del_blocked.success is False
    del_aid = del_blocked.metadata["approval_request"]["approval_id"]
    gov.resolve_approval(del_aid, True, user_id="dev_local")
    del_tok = gov.get_approval_token(del_aid, user_id="dev_local")
    del_res = await tool_registry.execute_result(
        "file_delete",
        {"path": test_path},
        approval_token=del_tok,
    )
    assert del_res.success is True
    assert del_res.result["success"] is True


@pytest.mark.asyncio
async def test_process_list_tool(tool_registry):
    """Test process_list tool."""
    result = await tool_registry.execute_result("process_list", {"limit": 5})
    assert result.success is True
    assert result.result["success"] is True
    assert isinstance(result.result["processes"], list)
    assert len(result.result["processes"]) > 0


@pytest.mark.asyncio
async def test_tool_categories_and_async_list_tools(tool_registry):
    """Test tool categories and dual sync/async list_tools compatibility."""
    categories = tool_registry.get_categories()
    for expected_cat in ("file", "system", "web", "browser", "media", "communication"):
        assert expected_cat in categories

    sync_list = tool_registry.list_tools(category="file")
    async_list = await tool_registry.list_tools(category="file")
    assert sync_list == async_list
    tool_names = [t["name"] for t in sync_list]
    assert "file_read" in tool_names
    assert "file_write" in tool_names
    assert "file_list" in tool_names
    assert "file_delete" in tool_names


@pytest.mark.asyncio
async def test_tool_stats(tool_registry):
    """Test tool registry statistics tracking."""
    await tool_registry.execute_result("system_info", {"detailed": False})
    await tool_registry.execute_result("file_read", {"path": "does_not_exist.txt"})

    stats = tool_registry.get_stats()
    assert stats["tools_registered"] > 0
    assert stats["total_calls"] >= 2
    assert stats["successful_calls"] >= 2
    assert stats["failed_calls"] >= 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
