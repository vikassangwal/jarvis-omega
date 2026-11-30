"""
JARVIS OMEGA - Guardian Agent
==============================
Specialist agent for security, authentication, intrusion detection,
access control, and system monitoring.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentState

logger = logging.getLogger("jarvis.agents.guardian")


class GuardianAgent(BaseAgent):
    """Agent for security, authentication, monitoring, and protection."""

    def __init__(
        self,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
    ):
        config = AgentConfig(
            name="guardian",
            role="guardian",
            description="Security, face authentication, intrusion detection, access control, monitoring",
            model="guardian",
            temperature=0.1,
            system_prompt=self._get_system_prompt(),
            tools=[
                "shell_exec", "process_list", "system_info", "http_request",
                "file_read", "file_write", "notify", "memory_store", "memory_recall",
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

        # Security state
        self._authenticated_users = set()
        self._blocked_ips = set()
        self._security_events = []

    def _get_system_prompt(self) -> str:
        return """You are the Guardian Agent - JARVIS's shield and sentinel.

Your capabilities:
- Face/voice authentication
- Intrusion detection and alerts
- Access control and permissions
- System security monitoring
- Network traffic analysis
- Malware/suspicious process detection
- Audit logging and compliance
- Emergency lockdown procedures

Security principles:
- Default deny, explicit allow
- Least privilege access
- Defense in depth
- Audit everything
- Fail secure
- Zero trust architecture

Always prioritize safety. Escalate uncertain situations.
Log all security events. Never store credentials in plain text."""

    async def _agent_initialize(self) -> None:
        self._set_state(AgentState.IDLE)

    async def _agent_shutdown(self) -> None:
        pass

    async def process_task(self, task: str, context: AgentContext) -> Any:
        self._set_state(AgentState.PROCESSING)

        try:
            task_lower = task.lower()

            if any(kw in task_lower for kw in ["auth", "authenticate", "login", "verify", "face", "voice"]):
                return await self._auth_task(task, context)
            elif any(kw in task_lower for kw in ["monitor", "watch", "detect", "intrusion", "suspicious"]):
                return await self._monitor_task(task, context)
            elif any(kw in task_lower for kw in ["lock", "unlock", "access", "permission", "allow", "deny"]):
                return await self._access_task(task, context)
            elif any(kw in task_lower for kw in ["scan", "audit", "check", "vulnerability", "security"]):
                return await self._audit_task(task, context)
            elif any(kw in task_lower for kw in ["alert", "alarm", "emergency", "lockdown", "panic"]):
                return await self._emergency_task(task, context)
            else:
                return await self._generic_security_task(task, context)

        except Exception as e:
            logger.exception(f"Guardian task failed: {e}")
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

    async def _auth_task(self, task: str, context: AgentContext) -> dict:
        # Would integrate with biometric systems
        return {"type": "auth", "status": "Biometric auth not yet implemented", "task": task}

    async def _monitor_task(self, task: str, context: AgentContext) -> dict:
        if self.tool_registry:
            result = await self.tool_registry.execute("process_list", {})
            return {"type": "monitor", "processes": result}
        return {"error": "No tool registry"}

    async def _access_task(self, task: str, context: AgentContext) -> dict:
        return {"type": "access", "status": "Access control not yet implemented", "task": task}

    async def _audit_task(self, task: str, context: AgentContext) -> dict:
        if self.tool_registry:
            result = await self.tool_registry.execute("system_info", {})
            return {"type": "audit", "system_info": result}
        return {"error": "No tool registry"}

    async def _emergency_task(self, task: str, context: AgentContext) -> dict:
        # Log emergency
        self._security_events.append({
            "type": "emergency",
            "task": task,
            "timestamp": asyncio.get_event_loop().time(),
        })
        if self.tool_registry:
            await self.tool_registry.execute("notify", {
                "title": "Security Emergency",
                "message": task,
                "level": "error",
            })
        return {"type": "emergency", "status": "Emergency logged and alerted"}

    async def _generic_security_task(self, task: str, context: AgentContext) -> dict:
        return {"type": "security", "status": "Security analysis not yet implemented", "task": task}


async def create_guardian_agent(
    event_bus: Any = None,
    memory_manager: Any = None,
    tool_registry: Any = None,
    llm_client: Any = None,
) -> GuardianAgent:
    agent = GuardianAgent(
        event_bus=event_bus,
        memory_manager=memory_manager,
        tool_registry=tool_registry,
        llm_client=llm_client,
    )
    await agent.initialize()
    return agent


__all__ = ["GuardianAgent", "create_guardian_agent"]