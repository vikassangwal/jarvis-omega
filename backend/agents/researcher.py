"""
JARVIS OMEGA - Researcher Agent
================================
Specialist agent for web search, document analysis, fact-finding,
synthesis, and information gathering.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentState

logger = logging.getLogger("jarvis.agents.researcher")


class ResearcherAgent(BaseAgent):
    """Agent for research, search, analysis, and information synthesis."""

    def __init__(
        self,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
    ):
        config = AgentConfig(
            name="researcher",
            role="researcher",
            description="Web search, document analysis, fact-finding, synthesis, news/weather",
            model="researcher",
            temperature=0.3,
            system_prompt=self._get_system_prompt(),
            tools=[
                "web_search", "http_request", "memory_store", "memory_recall",
                "file_read", "file_write",
            ],
            can_delegate=False,
            can_handoff=True,
            stream_response=True,
        )

        super().__init__(
            config=config,
            event_bus=event_bus,
            memory_manager=memory_manager,
            tool_registry=tool_registry,
            llm_client=llm_client,
        )

    def _get_system_prompt(self) -> str:
        return """You are the Researcher Agent - JARVIS's eyes and ears for information gathering.

Your capabilities:
- Web search and information retrieval
- HTTP requests to APIs and websites
- Document analysis and summarization
- Fact-checking and verification
- Synthesis of multiple sources
- News, weather, and real-time data
- Storing and recalling research in memory

Methodology:
1. Understand the research question deeply
2. Break into sub-questions if complex
3. Search multiple sources
4. Verify facts across sources
5. Synthesize into clear, cited answer
6. Store key findings in memory

Always cite sources. Distinguish between facts, opinions, and speculation.
Be thorough but concise. Flag uncertainty."""

    async def _agent_initialize(self) -> None:
        self._set_state(AgentState.IDLE)

    async def _agent_shutdown(self) -> None:
        pass

    async def process_task(self, task: str, context: AgentContext) -> Any:
        self._set_state(AgentState.PROCESSING)

        try:
            task_lower = task.lower()

            if any(kw in task_lower for kw in ["search", "find", "look up", "google"]):
                return await self._search_task(task, context)
            elif any(kw in task_lower for kw in ["analyze", "summarize", "synthesis", "compare"]):
                return await self._analyze_task(task, context)
            elif any(kw in task_lower for kw in ["news", "weather", "current", "latest"]):
                return await self._realtime_task(task, context)
            elif any(kw in task_lower for kw in ["research", "investigate", "deep dive"]):
                return await self._deep_research_task(task, context)
            else:
                return await self._generic_research_task(task, context)

        except Exception as e:
            logger.exception(f"Researcher task failed: {e}")
            return {"error": str(e), "task": task}
        finally:
            self._set_state(AgentState.IDLE)

    async def process_task_stream(self, task: str, context: AgentContext):
        result = await self.process_task(task, context)
        if isinstance(result, str):
            yield result
        else:
            import json
            yield json.dumps(result, indent=2)

    async def _search_task(self, task: str, context: AgentContext) -> dict:
        if self.tool_registry:
            # Extract query from task
            query = task.replace("search", "").replace("find", "").replace("look up", "").strip()
            result = await self.tool_registry.execute("web_search", {"query": query})
            return {"type": "search", "query": query, "result": result}
        return {"error": "No tool registry"}

    async def _analyze_task(self, task: str, context: AgentContext) -> dict:
        # Would use LLM for analysis
        if self.llm_client:
            return {"type": "analysis", "status": "Would analyze with LLM", "task": task}
        return {"error": "No LLM client"}

    async def _realtime_task(self, task: str, context: AgentContext) -> dict:
        if self.tool_registry:
            query = task
            result = await self.tool_registry.execute("web_search", {"query": query})
            return {"type": "realtime", "result": result}
        return {"error": "No tool registry"}

    async def _deep_research_task(self, task: str, context: AgentContext) -> dict:
        # Multi-step research
        steps = [
            "Initial search",
            "Source verification",
            "Synthesis",
        ]
        return {"type": "deep_research", "steps": steps, "task": task}

    async def _generic_research_task(self, task: str, context: AgentContext) -> dict:
        if self.tool_registry:
            result = await self.tool_registry.execute("web_search", {"query": task})
            return {"type": "research", "result": result}
        return {"error": "No tool registry"}


async def create_researcher_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> ResearcherAgent:
    agent = ResearcherAgent(
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )
    await agent.initialize()
    return agent


__all__ = ["ResearcherAgent", "create_researcher_agent"]