"""
JARVIS OMEGA - Agent Tests
===========================
Tests for the agent system.
"""

import pytest
from agents import (
    BaseAgent,
    AgentConfig,
    AgentState,
    AgentMessage,
    MessageType,
    ToolCall,
    ToolResult,
    AgentContext,
    ExecutorAgent,
    ResearcherAgent,
    CreativeAgent,
    GuardianAgent,
    PlannerAgent,
    ToolsmithAgent,
    create_executor_agent,
    create_researcher_agent,
    create_creative_agent,
    create_guardian_agent,
    create_planner_agent,
    create_toolsmith_agent,
)
from tools import ToolRegistry


@pytest.fixture
def tool_registry():
    """Create tool registry for tests."""
    return ToolRegistry()


@pytest.mark.asyncio
async def test_agent_config():
    """Test agent configuration."""
    config = AgentConfig(
        name="test_agent",
        role="tester",
        description="Test agent",
        model="test",
        temperature=0.5,
        tools=["tool1", "tool2"],
    )
    assert config.name == "test_agent"
    assert config.role == "tester"
    assert "tool1" in config.tools


@pytest.mark.asyncio
async def test_agent_message():
    """Test agent message creation."""
    msg = AgentMessage.create_request(
        source="orchestrator",
        target="executor",
        task="test task",
        context={"key": "value"},
    )
    assert msg.message_type == MessageType.REQUEST
    assert msg.source == "orchestrator"
    assert msg.target == "executor"
    assert msg.payload["task"] == "test task"


@pytest.mark.asyncio
async def test_agent_response():
    """Test agent response creation."""
    parent_msg = AgentMessage.create_request(
        source="orchestrator",
        target="executor",
        task="test",
    )

    response = AgentMessage.create_response(
        source="executor",
        target="orchestrator",
        result="done",
        parent_message_id=parent_msg.message_id,
    )
    assert response.message_type == MessageType.RESPONSE
    assert response.parent_message_id == parent_msg.message_id


@pytest.mark.asyncio
async def test_tool_call():
    """Test tool call structure."""
    call = ToolCall(
        tool="execute_shell",
        parameters={"command": "echo hello"},
        requestor="executor",
    )
    assert call.tool == "execute_shell"
    assert call.parameters["command"] == "echo hello"


@pytest.mark.asyncio
async def test_tool_result():
    """Test tool result structure."""
    result = ToolResult(
        call_id="test-123",
        success=True,
        result="output",
        execution_time=0.1,
    )
    assert result.success is True
    assert result.result == "output"


@pytest.mark.asyncio
async def test_agent_context():
    """Test agent context."""
    context = AgentContext(
        conversation_id="conv-123",
        user_id="user-1",
        session_id="sess-1",
    )
    assert context.conversation_id == "conv-123"
    assert context.user_id == "user-1"


@pytest.mark.asyncio
async def test_executor_agent_creation():
    """Test creating executor agent."""
    agent = ExecutorAgent()
    assert agent.config.name == "executor"
    assert agent.config.role == "executor"
    assert "execute_shell" in agent.config.tools

    via_factory = create_executor_agent()
    assert isinstance(via_factory, ExecutorAgent)
    assert via_factory.config.name == "executor"


@pytest.mark.asyncio
async def test_researcher_agent_creation():
    """Test creating researcher agent."""
    agent = ResearcherAgent()
    assert agent.config.name == "researcher"
    assert agent.config.role == "researcher"
    assert "web_search" in agent.config.tools

    via_factory = create_researcher_agent()
    assert isinstance(via_factory, ResearcherAgent)
    assert via_factory.config.name == "researcher"


@pytest.mark.asyncio
async def test_creative_agent_creation():
    """Test creating creative agent."""
    agent = CreativeAgent()
    assert agent.config.name == "creative"
    assert agent.config.role == "creative"

    via_factory = create_creative_agent()
    assert isinstance(via_factory, CreativeAgent)
    assert via_factory.config.name == "creative"


@pytest.mark.asyncio
async def test_guardian_agent_creation():
    """Test creating guardian agent."""
    agent = GuardianAgent()
    assert agent.config.name == "guardian"
    assert agent.config.role == "guardian"

    via_factory = create_guardian_agent()
    assert isinstance(via_factory, GuardianAgent)
    assert via_factory.config.name == "guardian"


@pytest.mark.asyncio
async def test_planner_agent_creation():
    """Test creating planner agent."""
    agent = PlannerAgent()
    assert agent.config.name == "planner"
    assert agent.config.role == "planner"

    via_factory = create_planner_agent()
    assert isinstance(via_factory, PlannerAgent)
    assert via_factory.config.name == "planner"


@pytest.mark.asyncio
async def test_toolsmith_agent_creation():
    """Test creating toolsmith agent."""
    agent = ToolsmithAgent()
    assert agent.config.name == "toolsmith"
    assert agent.config.role == "toolsmith"
    assert agent.config.can_delegate is True

    via_factory = create_toolsmith_agent()
    assert isinstance(via_factory, ToolsmithAgent)
    assert via_factory.config.name == "toolsmith"


@pytest.mark.asyncio
async def test_agent_state_transitions():
    """Test agent state management."""
    class TestAgent(BaseAgent):
        async def _agent_initialize(self):
            pass

        async def _agent_shutdown(self):
            pass

        async def process_task(self, task, context):
            return "done"

    config = AgentConfig(name="test", role="test", description="Test")
    agent = TestAgent(config=config)

    assert agent.state == AgentState.IDLE
    agent._set_state(AgentState.INITIALIZING)
    assert agent.state == AgentState.INITIALIZING
    agent._set_state(AgentState.RUNNING)
    assert agent.state == AgentState.RUNNING


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
