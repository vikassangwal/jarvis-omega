"""
JARVIS OMEGA - Agent Factory
=============================
Universal Custom AI Agent Builder & Packager.
On-demand agent synthesis from natural language requirements.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

from agents.base_agent import BaseAgent, AgentConfig, AgentCapability, AgentMessage

logger = logging.getLogger("jarvis.agents.factory")


# =============================================================================
# FACTORY TYPES
# =============================================================================

class AgentTemplate(Enum):
    GENERIC = "generic"
    RESEARCHER = "researcher"
    CODER = "coder"
    CREATIVE = "creative"
    ANALYST = "analyst"
    AUTOMATION = "automation"
    CHATBOT = "chatbot"
    MONITOR = "monitor"


class DeploymentTarget(Enum):
    DOCKER = "docker"
    ZIP = "zip"
    PYTHON_PACKAGE = "python_package"
    CLOUD_FUNCTION = "cloud_function"
    EDGE_DEVICE = "edge_device"


@dataclass
class AgentRequirement:
    """Parsed requirements for agent creation."""
    name: str
    description: str
    use_case: str
    persona: str
    capabilities: list[str]
    tools: list[str]
    integrations: list[str]
    memory_requirements: dict
    deployment_target: DeploymentTarget
    estimated_complexity: str  # simple, medium, complex
    template: AgentTemplate = AgentTemplate.GENERIC


@dataclass
class GeneratedAgent:
    """A generated agent package."""
    agent_id: str
    name: str
    version: str
    source_dir: Path
    package_path: Path | None = None
    docker_image: str | None = None
    requirements: list[str] = field(default_factory=list)
    entry_point: str = ""
    config: dict = field(default_factory=dict)
    tests_passed: bool = False
    created_at: float = field(default_factory=time.time)
    metadata: dict = field(default_factory=dict)


@dataclass
class GenerationPipeline:
    """Pipeline for agent generation."""
    pipeline_id: str
    requirement: AgentRequirement
    status: str = "pending"  # pending, researching, generating, testing, packaging, complete, failed
    current_step: str = ""
    progress: float = 0.0
    started_at: float = field(default_factory=time.time)
    completed_at: float | None = None
    result: GeneratedAgent | None = None
    error: str = ""
    logs: list[str] = field(default_factory=list)


# =============================================================================
# REQUIREMENT PARSER
# =============================================================================

class RequirementParser:
    """Parse natural language requirements into structured agent specs."""

    def __init__(self, llm=None):
        self.llm = llm

    async def parse(self, user_request: str) -> AgentRequirement:
        """Parse user request into agent requirements."""
        # Use LLM for intelligent parsing
        if self.llm:
            return await self._llm_parse(user_request)
        return self._heuristic_parse(user_request)

    async def _llm_parse(self, request: str) -> AgentRequirement:
        """Use LLM to parse requirements."""
        prompt = f"""Analyze this agent creation request and extract structured requirements:

Request: "{request}"

Return JSON with:
- name: Short agent name
- description: What the agent does
- use_case: Specific use case
- persona: Agent personality/instructions
- capabilities: List of capability names
- tools: List of tools needed (web_search, file_ops, code_exec, browser, etc.)
- integrations: External services (slack, notion, github, etc.)
- memory_requirements: Dict with tiers needed
- deployment_target: docker/zip/python_package/cloud_function/edge_device
- estimated_complexity: simple/medium/complex
- template: generic/researcher/coder/creative/analyst/automation/chatbot/monitor"""

        try:
            response = await self.llm.generate(prompt)
            data = json.loads(response)
            return AgentRequirement(
                name=data.get("name", "Custom Agent"),
                description=data.get("description", request),
                use_case=data.get("use_case", "General"),
                persona=data.get("persona", "You are a helpful AI assistant."),
                capabilities=data.get("capabilities", ["custom_task"]),
                tools=data.get("tools", []),
                integrations=data.get("integrations", []),
                memory_requirements=data.get("memory_requirements", {}),
                deployment_target=DeploymentTarget(data.get("deployment_target", "docker")),
                estimated_complexity=data.get("estimated_complexity", "medium"),
                template=AgentTemplate(data.get("template", "generic")),
            )
        except Exception as e:
            logger.error(f"LLM parsing failed: {e}")
            return self._heuristic_parse(request)

    def _heuristic_parse(self, request: str) -> AgentRequirement:
        """Heuristic parsing without LLM."""
        request_lower = request.lower()

        # Detect template
        template = AgentTemplate.GENERIC
        if any(kw in request_lower for kw in ["research", "search", "analyze", "investigate"]):
            template = AgentTemplate.RESEARCHER
        elif any(kw in request_lower for kw in ["code", "program", "develop", "script", "debug"]):
            template = AgentTemplate.CODER
        elif any(kw in request_lower for kw in ["write", "create", "design", "content", "story", "blog"]):
            template = AgentTemplate.CREATIVE
        elif any(kw in request_lower for kw in ["analyze", "data", "metrics", "report", "dashboard"]):
            template = AgentTemplate.ANALYST
        elif any(kw in request_lower for kw in ["automate", "workflow", "schedule", "monitor", "watch"]):
            template = AgentTemplate.AUTOMATION
        elif any(kw in request_lower for kw in ["chat", "converse", "support", "customer", "answer"]):
            template = AgentTemplate.CHATBOT
        elif any(kw in request_lower for kw in ["monitor", "watch", "alert", "observe", "track"]):
            template = AgentTemplate.MONITOR

        # Detect tools
        tools = []
        tool_keywords = {
            "web_search": ["search", "web", "google", "research", "find online"],
            "file_ops": ["file", "read", "write", "folder", "directory", "document"],
            "code_exec": ["code", "python", "script", "execute", "run", "bash", "shell"],
            "browser": ["browse", "navigate", "click", "form", "scrape", "screenshot", "website"],
            "email": ["email", "mail", "send", "inbox", "outlook", "gmail"],
            "calendar": ["calendar", "schedule", "meeting", "appointment", "remind"],
            "slack": ["slack", "channel", "message", "team"],
            "notion": ["notion", "wiki", "notes", "database"],
            "github": ["github", "git", "repository", "commit", "pr", "issue"],
        }

        for tool, keywords in tool_keywords.items():
            if any(kw in request_lower for kw in keywords):
                tools.append(tool)

        # Detect integrations
        integrations = []
        integration_keywords = {
            "slack": ["slack"],
            "notion": ["notion"],
            "github": ["github", "git"],
            "jira": ["jira"],
            "linear": ["linear"],
            "google_drive": ["drive", "google drive"],
            "dropbox": ["dropbox"],
            "aws": ["aws", "amazon web services"],
            "gcp": ["gcp", "google cloud"],
            "azure": ["azure"],
        }

        for integration, keywords in integration_keywords.items():
            if any(kw in request_lower for kw in keywords):
                integrations.append(integration)

        # Estimate complexity
        complexity = "simple"
        if len(tools) > 3 or len(integrations) > 2:
            complexity = "complex"
        elif len(tools) > 1 or len(integrations) > 0:
            complexity = "medium"

        return AgentRequirement(
            name=self._extract_name(request),
            description=request,
            use_case=self._extract_use_case(request, template),
            persona=self._generate_persona(template),
            capabilities=self._generate_capabilities(template, tools),
            tools=tools,
            integrations=integrations,
            memory_requirements={"episodic": True, "semantic": True},
            deployment_target=DeploymentTarget.DOCKER,
            estimated_complexity=complexity,
            template=template,
        )

    def _extract_name(self, request: str) -> str:
        """Extract agent name from request."""
        import re
        # Look for "called X", "named X", "name X"
        patterns = [
            r"(?:called|named|name)\s+([A-Z][a-zA-Z0-9\s]+)",
            r"^([A-Z][a-zA-Z0-9\s]+)\s+agent",
        ]
        for pat in patterns:
            match = re.search(pat, request, re.IGNORECASE)
            if match:
                return match.group(1).strip().title()
        return "Custom Agent"

    def _extract_use_case(self, request: str, template: AgentTemplate) -> str:
        templates = {
            AgentTemplate.RESEARCHER: "Information research and analysis",
            AgentTemplate.CODER: "Code generation and development",
            AgentTemplate.CREATIVE: "Content creation and design",
            AgentTemplate.ANALYST: "Data analysis and reporting",
            AgentTemplate.AUTOMATION: "Workflow automation",
            AgentTemplate.CHATBOT: "Conversational interface",
            AgentTemplate.MONITOR: "Monitoring and alerting",
        }
        return templates.get(template, "General purpose assistance")

    def _generate_persona(self, template: AgentTemplate) -> str:
        personas = {
            AgentTemplate.RESEARCHER: "You are a thorough research analyst. You investigate topics deeply, verify sources, and provide comprehensive, well-cited answers.",
            AgentTemplate.CODER: "You are an expert software engineer. You write clean, efficient, well-documented code. You follow best practices and design patterns.",
            AgentTemplate.CREATIVE: "You are a creative professional. You produce engaging, original content tailored to the audience. You balance creativity with clarity.",
            AgentTemplate.ANALYST: "You are a data analyst. You extract insights from data, create visualizations, and present findings clearly with actionable recommendations.",
            AgentTemplate.AUTOMATION: "You are an automation specialist. You design reliable, maintainable workflows that reduce manual effort and prevent errors.",
            AgentTemplate.CHATBOT: "You are a helpful, friendly conversational agent. You understand context, maintain conversation flow, and provide accurate assistance.",
            AgentTemplate.MONITOR: "You are a vigilant monitoring agent. You watch for anomalies, alert on issues, and provide actionable diagnostics.",
        }
        return personas.get(template, "You are a helpful AI assistant specialized for your designated tasks.")

    def _generate_capabilities(self, template: AgentTemplate, tools: list[str]) -> list[str]:
        base_caps = {
            AgentTemplate.RESEARCHER: ["research", "analysis", "synthesis", "fact_checking"],
            AgentTemplate.CODER: ["code_generation", "debugging", "refactoring", "code_review"],
            AgentTemplate.CREATIVE: ["content_writing", "design", "ideation", "editing"],
            AgentTemplate.ANALYST: ["data_analysis", "visualization", "reporting", "insight_extraction"],
            AgentTemplate.AUTOMATION: ["workflow_design", "task_scheduling", "process_optimization", "monitoring"],
            AgentTemplate.CHATBOT: ["conversation", "context_management", "multi_turn_dialog", "escalation"],
            AgentTemplate.MONITOR: ["anomaly_detection", "alerting", "diagnostics", "reporting"],
        }
        caps = base_caps.get(template, ["custom_task"])
        # Add tool-based capabilities
        tool_caps = {
            "web_search": "web_research",
            "file_ops": "file_management",
            "code_exec": "code_execution",
            "browser": "browser_automation",
            "email": "email_management",
            "calendar": "calendar_management",
        }
        for tool in tools:
            if tool in tool_caps:
                caps.append(tool_caps[tool])
        return caps


# =============================================================================
# CODE GENERATOR
# =============================================================================

class CodeGenerator:
    """Generate agent source code from requirements."""

    TEMPLATES = {
        AgentTemplate.GENERIC: "generic_agent.py.j2",
        AgentTemplate.RESEARCHER: "researcher_agent.py.j2",
        AgentTemplate.CODER: "coder_agent.py.j2",
        AgentTemplate.CREATIVE: "creative_agent.py.j2",
        AgentTemplate.ANALYST: "analyst_agent.py.j2",
        AgentTemplate.AUTOMATION: "automation_agent.py.j2",
        AgentTemplate.CHATBOT: "chatbot_agent.py.j2",
        AgentTemplate.MONITOR: "monitor_agent.py.j2",
    }

    def __init__(self, template_dir: Path | None = None):
        self.template_dir = template_dir or Path(__file__).parent / "templates" / "factory"
        self.template_dir.mkdir(parents=True, exist_ok=True)
        self._create_templates()

    def _create_templates(self) -> None:
        """Create Jinja2-style templates (using simple string replacement)."""
        # Generic template
        generic = '''"""
{{AGENT_NAME}} - {{DESCRIPTION}}
Auto-generated by JARVIS OMEGA Agent Factory
"""

from agents.base_agent import BaseAgent, AgentConfig, AgentCapability, AgentMessage
from typing import Any


class {{AGENT_CLASS}}(BaseAgent):
    def __init__(self, config: AgentConfig, **dependencies):
        super().__init__(config, **dependencies)
        self.persona = """{{PERSONA}}"""
        self.capabilities_list = {{CAPABILITIES}}

    def get_capabilities(self) -> list[AgentCapability]:
        caps = []
        for cap_name in self.capabilities_list:
            caps.append(AgentCapability(
                name=cap_name,
                description=f"{{{{AGENT_NAME}}}} capability: {cap_name}",
                input_types=["text", "voice"],
                output_types=["text", "action"],
            ))
        return caps

    async def process(self, message: AgentMessage) -> AgentMessage:
        # Route to appropriate handler
        result = await self._handle_request(message.content, message.metadata)
        return AgentMessage(
            id=message.id,
            type="response",
            content=result,
            source="{{AGENT_NAME_LOWER}}",
            target=message.source,
            metadata={"agent": "{{AGENT_NAME_LOWER}}"},
        )

    async def _handle_request(self, content: str, metadata: dict) -> Any:
        # Use LLM for processing
        if self.orchestrator and hasattr(self.orchestrator, 'llm'):
            prompt = f"""{self.persona}

User request: {content}

Respond as {{AGENT_NAME}}:"""
            return await self.orchestrator.llm.generate(prompt)
        return f"{{AGENT_NAME}} processed: {content}"


def create_{{AGENT_NAME_LOWER}}_agent(config: AgentConfig | None = None, **deps) -> {{AGENT_CLASS}}:
    if config is None:
        config = AgentConfig(
            name="{{AGENT_NAME_LOWER}}",
            model="llama3.3:latest",
            temperature=0.7,
            max_tokens=2048,
        )
    return {{AGENT_CLASS}}(config, **deps)
'''
        (self.template_dir / "generic_agent.py.j2").write_text(generic)

        # Researcher template
        researcher = generic.replace(
            "async def _handle_request",
            """    async def _research(self, query: str) -> str:
        # Use web search and analysis
        if self.orchestrator:
            # Search web
            search_result = await self.orchestrator.execute_tool("web_search", {"query": query})
            # Analyze results
            analysis_prompt = f"Analyze these search results for: {query}\\n\\n{search_result}"
            return await self.orchestrator.llm.generate(analysis_prompt)
        return f"Research on: {query}"

    async def _handle_request"""
        )
        (self.template_dir / "researcher_agent.py.j2").write_text(researcher)

        # Coder template
        coder = generic.replace(
            "async def _handle_request",
            """    async def _write_code(self, spec: str, language: str = "python") -> str:
        # Generate code using LLM
        prompt = f\"\"\"Write {language} code for: {spec}

Requirements:
- Clean, documented, production-ready
- Follow best practices
- Include error handling
- Add type hints\"\"\"
        if self.orchestrator and hasattr(self.orchestrator, 'llm'):
            return await self.orchestrator.llm.generate(prompt)
        return f"# Code for: {spec}"

    async def _handle_request"""
        )
        (self.template_dir / "coder_agent.py.j2").write_text(coder)

    def generate(
        self,
        requirement: AgentRequirement,
        output_dir: Path,
    ) -> dict:
        """Generate agent source code."""
        agent_name = requirement.name.replace(" ", "").replace("-", "")
        agent_class = f"{agent_name}Agent"
        agent_file = output_dir / f"{agent_name.lower()}_agent.py"

        template_path = self.template_dir / self.TEMPLATES.get(requirement.template, "generic_agent.py.j2")
        template = template_path.read_text()

        # Simple template replacement
        code = template.replace("{{AGENT_NAME}}", requirement.name)
        code = code.replace("{{AGENT_CLASS}}", agent_class)
        code = code.replace("{{AGENT_NAME_LOWER}}", agent_name.lower())
        code = code.replace("{{DESCRIPTION}}", requirement.description)
        code = code.replace("{{PERSONA}}", requirement.persona)
        code = code.replace("{{CAPABILITIES}}", json.dumps(requirement.capabilities))

        agent_file.write_text(code)

        return {
            "agent_file": str(agent_file),
            "agent_class": agent_class,
            "entry_point": f"{agent_name.lower()}_agent:create_{agent_name.lower()}_agent",
        }


# =============================================================================
# TEST RUNNER
# =============================================================================

class TestRunner:
    """Run tests on generated agents."""

    def __init__(self):
        self.test_template = '''
import asyncio
import sys
sys.path.insert(0, "{{AGENT_DIR}}")

from {{AGENT_MODULE}} import create_{{AGENT_NAME_LOWER}}_agent
from agents.base_agent import AgentConfig


async def test_agent():
    config = AgentConfig(name="test_{{AGENT_NAME_LOWER}}", model="llama3.3:latest")
    agent = create_{{AGENT_NAME_LOWER}}_agent(config)

    # Test initialization
    assert await agent.initialize() == True
    print("✓ Initialization passed")

    # Test capabilities
    caps = agent.get_capabilities()
    assert len(caps) > 0
    print(f"✓ Capabilities: {[c.name for c in caps]}")

    # Test basic processing
    from agents.base_agent import AgentMessage
    msg = AgentMessage(
        id="test-1",
        type="test",
        content="Hello, test message",
        source="test",
        target="{{AGENT_NAME_LOWER}}",
    )
    response = await agent.process(msg)
    assert response is not None
    print(f"✓ Processing: {response.content[:50]}...")

    print("All tests passed!")
    return True


if __name__ == "__main__":
    result = asyncio.run(test_agent())
    sys.exit(0 if result else 1)
'''

    async def run_tests(self, agent_dir: Path, agent_name: str) -> tuple[bool, str]:
        """Run tests on generated agent."""
        agent_module = f"{agent_name.lower()}_agent"

        # Write test file
        test_code = self.test_template.replace("{{AGENT_DIR}}", str(agent_dir))
        test_code = test_code.replace("{{AGENT_MODULE}}", agent_module)
        test_code = test_code.replace("{{AGENT_NAME_LOWER}}", agent_name.lower())

        test_file = agent_dir / "test_agent.py"
        test_file.write_text(test_code)

        # Run tests
        try:
            result = subprocess.run(
                [sys.executable, str(test_file)],
                cwd=str(agent_dir),
                capture_output=True,
                text=True,
                timeout=60,
            )

            if result.returncode == 0:
                return True, result.stdout
            return False, result.stderr

        except subprocess.TimeoutExpired:
            return False, "Test timeout"
        except Exception as e:
            return False, str(e)


# =============================================================================
# PACKAGER
# =============================================================================

class Packager:
    """Package agents for deployment."""

    def __init__(self):
        pass

    async def package(
        self,
        agent_dir: Path,
        agent_name: str,
        target: DeploymentTarget,
        requirements: list[str],
    ) -> dict:
        """Package agent for deployment target."""
        if target == DeploymentTarget.DOCKER:
            return await self._package_docker(agent_dir, agent_name, requirements)
        elif target == DeploymentTarget.ZIP:
            return await self._package_zip(agent_dir, agent_name)
        elif target == DeploymentTarget.PYTHON_PACKAGE:
            return await self._package_python(agent_dir, agent_name, requirements)
        elif target == DeploymentTarget.CLOUD_FUNCTION:
            return await self._package_cloud_function(agent_dir, agent_name, requirements)
        elif target == DeploymentTarget.EDGE_DEVICE:
            return await self._package_edge(agent_dir, agent_name, requirements)
        return {"error": f"Unknown target: {target}"}

    async def _package_docker(self, agent_dir: Path, agent_name: str, requirements: list[str]) -> dict:
        """Build Docker image."""
        dockerfile = f'''FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONUNBUFFERED=1
ENV OLLAMA_HOST=http://host.docker.internal:11434

CMD ["python", "-m", "{agent_name.lower()}_agent"]
'''
        (agent_dir / "Dockerfile").write_text(dockerfile)

        # Requirements
        reqs = "\n".join(["jarvis-omega-core"] + requirements)
        (agent_dir / "requirements.txt").write_text(reqs)

        # Build
        image_name = f"{agent_name.lower()}:latest"
        try:
            result = subprocess.run(
                ["docker", "build", "-t", image_name, str(agent_dir)],
                capture_output=True, text=True, timeout=300
            )
            if result.returncode == 0:
                # Save image
                tar_path = agent_dir.parent / f"{agent_name.lower()}.tar"
                subprocess.run(["docker", "save", "-o", str(tar_path), image_name])
                return {"docker_image": image_name, "tar_path": str(tar_path), "success": True}
            return {"error": result.stderr, "success": False}
        except Exception as e:
            return {"error": str(e), "success": False}

    async def _package_zip(self, agent_dir: Path, agent_name: str) -> dict:
        """Create ZIP package."""
        import zipfile
        zip_path = agent_dir.parent / f"{agent_name.lower()}_agent.zip"
        try:
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                for file in agent_dir.rglob('*'):
                    if file.is_file() and not file.name.startswith('test_') and file.suffix != '.tar':
                        zf.write(file, file.relative_to(agent_dir))
            return {"zip_path": str(zip_path), "success": True}
        except Exception as e:
            return {"error": str(e), "success": False}

    async def _package_python(self, agent_dir: Path, agent_name: str, requirements: list[str]) -> dict:
        """Create Python package."""
        # setup.py
        setup_py = f'''from setuptools import setup, find_packages

setup(
    name="{agent_name.lower()}-agent",
    version="1.0.0",
    description="JARVIS OMEGA Generated Agent: {agent_name}",
    packages=find_packages(),
    install_requires={requirements + ["jarvis-omega-core"]},
    entry_points={{
        "console_scripts": [
            "{agent_name.lower()}-agent={agent_name.lower()}_agent:main",
        ],
    }},
    python_requires=">=3.10",
)
'''
        (agent_dir / "setup.py").write_text(setup_py)

        reqs = "\n".join(["jarvis-omega-core"] + requirements)
        (agent_dir / "requirements.txt").write_text(reqs)

        try:
            result = subprocess.run(
                [sys.executable, "setup.py", "sdist", "bdist_wheel"],
                cwd=str(agent_dir),
                capture_output=True, text=True, timeout=120
            )
            if result.returncode == 0:
                dist_files = list((agent_dir / "dist").glob("*"))
                return {"dist_files": [str(f) for f in dist_files], "success": True}
            return {"error": result.stderr, "success": False}
        except Exception as e:
            return {"error": str(e), "success": False}

    async def _package_cloud_function(self, agent_dir: Path, agent_name: str, requirements: list[str]) -> dict:
        """Package for cloud functions (AWS Lambda, GCP Cloud Functions, Azure Functions)."""
        # Create handler file
        handler = f'''import json
import sys
sys.path.insert(0, "/var/task")

from {agent_name.lower()}_agent import create_{agent_name.lower()}_agent
from agents.base_agent import AgentConfig, AgentMessage


# Global agent instance
_agent = None


def get_agent():
    global _agent
    if _agent is None:
        config = AgentConfig(name="{agent_name.lower()}", model="llama3.3:latest")
        _agent = create_{agent_name.lower()}_agent(config)
        import asyncio
        asyncio.run(_agent.initialize())
    return _agent


def handler(event, context):
    """Cloud function entry point."""
    try:
        # Parse event
        body = json.loads(event.get("body", "{{}}"))
        message = body.get("message", "")

        agent = get_agent()

        # Create message
        msg = AgentMessage(
            id=event.get("requestContext", {{}}).get("requestId", "unknown"),
            type="chat",
            content=message,
            source="cloud",
            target="{agent_name.lower()}",
        )

        # Process (sync wrapper)
        import asyncio
        response = asyncio.run(agent.process(msg))

        return {{
            "statusCode": 200,
            "body": json.dumps({{
                "response": response.content,
                "metadata": response.metadata,
            }}),
        }}
    except Exception as e:
        return {{
            "statusCode": 500,
            "body": json.dumps({{"error": str(e)}}),
        }}
'''
        (agent_dir / "handler.py").write_text(handler)

        reqs = "\n".join(["jarvis-omega-core"] + requirements)
        (agent_dir / "requirements.txt").write_text(reqs)

        return {"handler": "handler.handler", "success": True}

    async def _package_edge(self, agent_dir: Path, agent_name: str, requirements: list[str]) -> dict:
        """Package for edge devices (Raspberry Pi, Jetson, etc.)."""
        # Create lightweight requirements
        edge_reqs = [r for r in requirements if "torch" not in r and "tensorflow" not in r]
        reqs = "\n".join(["jarvis-omega-core"] + edge_reqs)
        (agent_dir / "requirements-edge.txt").write_text(reqs)

        # Create startup script
        startup = f'''#!/bin/bash
# Edge device startup script for {agent_name}

export OLLAMA_HOST=http://localhost:11434
export MODEL=llama3.2:3b  # Smaller model for edge
export TEMPERATURE=0.7

python -m {agent_name.lower()}_agent
'''
        startup_file = agent_dir / "start_edge.sh"
        startup_file.write_text(startup)
        startup_file.chmod(0o755)

        return {"startup_script": str(startup_file), "success": True}


# =============================================================================
# AGENT FACTORY (MAIN CLASS)
# =============================================================================

class AgentFactory:
    """
    Universal Custom AI Agent Factory.
    Creates, tests, and packages agents from natural language requirements.
    """

    def __init__(
        self,
        output_dir: Path | None = None,
        llm=None,
    ):
        self.output_dir = output_dir or Path.home() / ".jarvis-omega" / "agents" / "factory"
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.parser = RequirementParser(llm)
        self.generator = CodeGenerator()
        self.tester = TestRunner()
        self.packager = Packager()

        self._pipelines: dict[str, GenerationPipeline] = {}

    async def create_agent_from_request(
        self,
        user_request: str,
        progress_callback: Optional[Callable[[str, float], Any]] = None,
        deployment_target: DeploymentTarget = DeploymentTarget.DOCKER,
    ) -> GeneratedAgent:
        """
        Create a complete agent from natural language request.

        Args:
            user_request: Natural language description of desired agent
            progress_callback: Async callback(step_name, progress 0-1)
            deployment_target: Target deployment format

        Returns:
            GeneratedAgent with package info
        """
        pipeline_id = str(uuid.uuid4())

        # Parse requirements
        if progress_callback:
            await progress_callback("Parsing requirements", 0.05)

        requirement = await self.parser.parse(user_request)
        requirement.deployment_target = deployment_target

        pipeline = GenerationPipeline(
            pipeline_id=pipeline_id,
            requirement=requirement,
        )
        self._pipelines[pipeline_id] = pipeline

        # Create agent directory
        agent_name = requirement.name.replace(" ", "").replace("-", "")
        agent_dir = self.output_dir / f"{agent_name.lower()}_{uuid.uuid4().hex[:8]}"
        agent_dir.mkdir(parents=True, exist_ok=True)

        try:
            # Step 1: Research (if complex)
            if requirement.estimated_complexity in ["medium", "complex"]:
                pipeline.status = "researching"
                pipeline.current_step = "Researching best practices"
                if progress_callback:
                    await progress_callback("Researching best practices", 0.15)
                await self._research_step(requirement)

            # Step 2: Generate code
            pipeline.status = "generating"
            pipeline.current_step = "Generating agent code"
            if progress_callback:
                await progress_callback("Generating agent code", 0.35)

            gen_result = self.generator.generate(requirement, agent_dir)

            # Step 3: Generate supporting files
            pipeline.current_step = "Creating supporting files"
            if progress_callback:
                await progress_callback("Creating supporting files", 0.55)

            await self._create_supporting_files(agent_dir, requirement, agent_name, gen_result)

            # Step 4: Run tests
            pipeline.status = "testing"
            pipeline.current_step = "Running tests"
            if progress_callback:
                await progress_callback("Running tests", 0.70)

            tests_passed, test_output = await self.tester.run_tests(agent_dir, agent_name)

            # Step 5: Package
            pipeline.status = "packaging"
            pipeline.current_step = f"Packaging for {deployment_target.value}"
            if progress_callback:
                await progress_callback(f"Packaging for {deployment_target.value}", 0.85)

            package_result = await self.packager.package(
                agent_dir, agent_name, deployment_target, requirement.tools
            )

            # Create result
            agent = GeneratedAgent(
                agent_id=pipeline_id,
                name=requirement.name,
                version="1.0.0",
                source_dir=agent_dir,
                package_path=Path(package_result.get("zip_path", "")) if package_result.get("zip_path") else None,
                docker_image=package_result.get("docker_image"),
                requirements=requirement.tools,
                entry_point=gen_result.get("entry_point", ""),
                config={
                    "requirement": requirement.__dict__,
                    "template": requirement.template.value,
                    "deployment_target": deployment_target.value,
                },
                tests_passed=tests_passed,
                metadata={
                    "pipeline_id": pipeline_id,
                    "test_output": test_output,
                    "package_result": package_result,
                },
            )

            pipeline.status = "complete"
            pipeline.progress = 1.0
            pipeline.completed_at = time.time()
            pipeline.result = agent

            if progress_callback:
                await progress_callback("Complete", 1.0)

            return agent

        except Exception as e:
            pipeline.status = "failed"
            pipeline.error = str(e)
            pipeline.completed_at = time.time()
            logger.error(f"Agent generation failed: {e}")
            raise

    async def _research_step(self, requirement: AgentRequirement) -> None:
        """Research best practices for agent type."""
        # Would search web for patterns, libraries, etc.
        pass

    async def _create_supporting_files(
        self,
        agent_dir: Path,
        requirement: AgentRequirement,
        agent_name: str,
        gen_result: dict,
    ) -> None:
        """Create requirements, README, config, etc."""

        # Requirements
        reqs = ["jarvis-omega-core"] + requirement.tools
        (agent_dir / "requirements.txt").write_text("\n".join(reqs))

        # Config
        config = {
            "name": requirement.name,
            "description": requirement.description,
            "persona": requirement.persona,
            "capabilities": requirement.capabilities,
            "tools": requirement.tools,
            "integrations": requirement.integrations,
            "memory_requirements": requirement.memory_requirements,
            "template": requirement.template.value,
        }
        (agent_dir / "agent_config.json").write_text(json.dumps(config, indent=2))

        # README
        readme = f'''# {requirement.name} Agent

{requirement.description}

## Use Case
{requirement.use_case}

## Capabilities
{chr(10).join(f"- {cap}" for cap in requirement.capabilities)}

## Tools
{chr(10).join(f"- {tool}" for tool in requirement.tools)}

## Integrations
{chr(10).join(f"- {integ}" for integ in requirement.integrations)}

## Deployment
Target: {requirement.deployment_target.value}

## Installation
```bash
pip install -r requirements.txt
python -m {agent_name.lower()}_agent
```

## Generated by JARVIS OMEGA Agent Factory
'''
        (agent_dir / "README.md").write_text(readme)

    def get_pipeline(self, pipeline_id: str) -> GenerationPipeline | None:
        return self._pipelines.get(pipeline_id)

    def list_pipelines(self) -> list[dict]:
        return [
            {
                "pipeline_id": p.pipeline_id,
                "name": p.requirement.name,
                "status": p.status,
                "progress": p.progress,
                "current_step": p.current_step,
                "started_at": p.started_at,
                "completed_at": p.completed_at,
            }
            for p in self._pipelines.values()
        ]


# =============================================================================
# FACTORY FUNCTIONS
# =============================================================================

_global_factory: AgentFactory | None = None


def get_agent_factory(output_dir: Path | None = None, llm=None) -> AgentFactory:
    global _global_factory
    if _global_factory is None:
        _global_factory = AgentFactory(output_dir, llm)
    return _global_factory


async def create_agent(
    request: str,
    deployment_target: DeploymentTarget = DeploymentTarget.DOCKER,
    progress_callback: Optional[Callable[[str, float], Any]] = None,
) -> GeneratedAgent:
    """Convenience function to create an agent."""
    factory = get_agent_factory()
    return await factory.create_agent_from_request(request, progress_callback, deployment_target)


__all__ = [
    "AgentFactory",
    "RequirementParser",
    "CodeGenerator",
    "TestRunner",
    "Packager",
    "AgentRequirement",
    "GeneratedAgent",
    "GenerationPipeline",
    "AgentTemplate",
    "DeploymentTarget",
    "get_agent_factory",
    "create_agent",
]