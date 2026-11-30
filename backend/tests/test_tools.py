"""
JARVIS OMEGA - Tool Registry Tests
===================================
Tests for the tool registry system.
"""

import pytest
import asyncio
from backend.tools import ToolRegistry, Tool, ToolResult


@pytest.fixture
def tool_registry():
    """Create tool registry for tests."""
    return ToolRegistry()


def test_tool_registry_initialization(tool_registry):
    """Test tool registry initializes with built-in tools."""
    tools = tool_registry.list_tools()
    assert len(tools) > 0

    # Check for expected built-in tools
    tool_names = [t["name"] for t in tools]
    assert "file_read" in tool_names
    assert "file_write" in tool_names
    assert "shell_exec" in tool_names
    assert "http_request" in tool_names
    assert "python_exec" in tool_names
    assert "web_search" in tool_names
    assert "system_info" in tool_names


def test_tool_registration(tool_registry):
    """Test registering custom tools."""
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
    # First register a tool
    def custom_tool() -> str:
        return "test"

    tool = Tool(
        name="temp_tool",
        description="Temporary tool",
        parameters={},
        function=custom_tool,
    )
    tool_registry.register(tool)

    # Now unregister
    success = tool_registry.unregister("temp_tool")
    assert success

    tools = tool_registry.list_tools()
    tool_names = [t["name"] for t in tools]
    assert "temp_tool" not in tool_names


@pytest.mark.asyncio
async def test_tool_execution_success(tool_registry):
    """Test successful tool execution."""
    result = await tool_registry.execute("system_info", {})
    assert result.success is True
    assert result.result is not None
    assert "platform" in result.result
    assert "cpu_count" in result.result


@pytest.mark.asyncio
async def test_tool_execution_not_found(tool_registry):
    """Test executing non-existent tool."""
    result = await tool_registry.execute("nonexistent_tool", {})
    assert result.success is False
    assert "not found" in result.error.lower()


@pytest.mark.asyncio
async def test_tool_execution_with_params(tool_registry):
    """Test tool execution with parameters."""
    result = await tool_registry.execute("file_write", {
        "path": "/tmp/test_tool.txt",
        "content": "Hello from tool!",
    })
    assert result.success is True
    assert result.result["success"] is True


@pytest.mark.asyncio
async def test_shell_exec_tool(tool_registry):
    """Test shell_exec tool."""
    result = await tool_registry.execute("shell_exec", {
        "command": "echo hello",
    })
    assert result.success is True
    assert "hello" in result.result["stdout"]


@pytest.mark.asyncio
async def test_file_operations(tool_registry):
    """Test file read/write/list operations."""
    test_path = "/tmp/jarvis_test_file.txt"
    test_content = "Test file content"

    # Write
    result = await tool_registry.execute("file_write", {
        "path": test_path,
        "content": test_content,
    })
    assert result.success is True

    # Read
    result = await tool_registry.execute("file_read", {
        "path": test_path,
    })
    assert result.success is True
    assert result.result == test_content

    # List
    result = await tool_registry.execute("file_list", {
        "path": "/tmp",
        "pattern": "jarvis_test*",
    })
    assert result.success is True
    assert len(result.result) > 0

    # Delete
    result = await tool_registry.execute("file_delete", {
        "path": test_path,
    })
    assert result.success is True


@pytest.mark.asyncio
async def test_process_list_tool(tool_registry):
    """Test process_list tool."""
    result = await tool_registry.execute("process_list", {})
    assert result.success is True
    assert isinstance(result.result, list)
    assert len(result.result) > 0


@pytest.mark.asyncio
async def test_tool_categories(tool_registry):
    """Test tool categories."""
    categories = tool_registry.get_categories()
    assert "files" in categories
    assert "system" in categories
    assert "network" in categories
    assert "code" in categories
    assert "memory" in categories
    assert "scheduling" in categories
    assert "notifications" in categories


@pytest.mark.asyncio
async def test_list_tools_by_category(tool_registry):
    """Test listing tools by category."""
    file_tools = tool_registry.list_tools(category="files")
    tool_names = [t["name"] for t in file_tools]
    assert "file_read" in tool_names
    assert "file_write" in tool_names
    assert "file_list" in tool_names
    assert "file_delete" in tool_names


@pytest.mark.asyncio
async def test_tool_stats(tool_registry):
    """Test tool registry statistics."""
    stats = tool_registry.get_stats()
    assert "tools_registered" in stats
    assert "total_calls" in stats
    assert "successful_calls" in stats
    assert "failed_calls" in stats


if __name__ == "__main__":
    pytest.main([__file__, "-v"])