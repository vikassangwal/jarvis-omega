"""
JARVIS OMEGA - Creative Agent
==============================
Specialist agent for content generation: images, video, music, writing, design.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentState

logger = logging.getLogger("jarvis.agents.creative")


class CreativeAgent(BaseAgent):
    """Agent for creative generation: images, video, music, writing, design."""

    def __init__(
        self,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
    ):
        config = AgentConfig(
            name="creative",
            role="creative",
            description="Image/video/music generation, content creation, design, presentations",
            model="creative",
            temperature=0.8,
            system_prompt=self._get_system_prompt(),
            tools=[
                "http_request", "file_write", "memory_store", "memory_recall",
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
        return """You are the Creative Agent - JARVIS's imagination and artistic expression.

Your capabilities:
- Creative writing (stories, poems, articles, scripts)
- Image generation prompts (for DALL-E, Midjourney, Stable Diffusion)
- Video concept and script writing
- Music composition ideas and lyrics
- Design concepts and presentations
- Code for creative projects (shaders, visualizations, games)
- Brainstorming and ideation

Creative process:
1. Understand the creative brief
2. Explore multiple angles/concepts
3. Iterate and refine
4. Deliver polished output
5. Explain creative choices

Be imaginative but grounded. Ask clarifying questions for ambiguous requests.
Provide options when appropriate. Explain your creative reasoning."""

    async def _agent_initialize(self) -> None:
        self._set_state(AgentState.IDLE)

    async def _agent_shutdown(self) -> None:
        pass

    async def process_task(self, task: str, context: AgentContext) -> Any:
        self._set_state(AgentState.PROCESSING)

        try:
            task_lower = task.lower()

            if any(kw in task_lower for kw in ["write", "story", "poem", "article", "script", "content"]):
                return await self._writing_task(task, context)
            elif any(kw in task_lower for kw in ["image", "picture", "art", "draw", "generate", "dalle", "midjourney"]):
                return await self._image_task(task, context)
            elif any(kw in task_lower for kw in ["video", "movie", "animation", "film"]):
                return await self._video_task(task, context)
            elif any(kw in task_lower for kw in ["music", "song", "lyrics", "compose", "melody"]):
                return await self._music_task(task, context)
            elif any(kw in task_lower for kw in ["design", "presentation", "slide", "ui", "ux"]):
                return await self._design_task(task, context)
            elif any(kw in task_lower for kw in ["brainstorm", "idea", "concept", "ideate"]):
                return await self._brainstorm_task(task, context)
            else:
                return await self._generic_creative_task(task, context)

        except Exception as e:
            logger.exception(f"Creative task failed: {e}")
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

    async def _writing_task(self, task: str, context: AgentContext) -> dict:
        if self.llm_client:
            return {"type": "writing", "status": "Would write with LLM", "task": task}
        return {"error": "No LLM client"}

    async def _image_task(self, task: str, context: AgentContext) -> dict:
        # Would integrate with image generation APIs
        return {"type": "image", "status": "Image generation not yet implemented", "prompt": task}

    async def _video_task(self, task: str, context: AgentContext) -> dict:
        return {"type": "video", "status": "Video generation not yet implemented", "concept": task}

    async def _music_task(self, task: str, context: AgentContext) -> dict:
        return {"type": "music", "status": "Music generation not yet implemented", "concept": task}

    async def _design_task(self, task: str, context: AgentContext) -> dict:
        return {"type": "design", "status": "Design generation not yet implemented", "brief": task}

    async def _brainstorm_task(self, task: str, context: AgentContext) -> dict:
        if self.llm_client:
            return {"type": "brainstorm", "status": "Would brainstorm with LLM", "task": task}
        return {"error": "No LLM client"}

    async def _generic_creative_task(self, task: str, context: AgentContext) -> dict:
        if self.llm_client:
            return {"type": "creative", "status": "Would create with LLM", "task": task}
        return {"error": "No LLM client"}


async def create_creative_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> CreativeAgent:
    agent = CreativeAgent(
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )
    await agent.initialize()
    return agent


__all__ = ["CreativeAgent", "create_creative_agent"]