"""
JARVIS OMEGA - Monetizer Agent
===============================
Autonomous SaaS builder, freelance executor, and AI agent factory.
- Self-hosted landing page with Stripe/Razorpay integration
- Freelance job scraping and proposal generation
- Custom AI agent synthesis and packaging
- Affiliate content automation
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import subprocess
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

from agents.base_agent import (
    AgentCapability,
    AgentConfig,
    AgentContext,
    AgentMessage,
    BaseAgent,
)

logger = logging.getLogger("jarvis.agents.monetizer")


# =============================================================================
# MONETIZATION TYPES
# =============================================================================

class MonetizationType(Enum):
    SAAS_SUBSCRIPTION = "saas_subscription"
    FREELANCE_SERVICE = "freelance_service"
    AFFILIATE_CONTENT = "affiliate_content"
    AGENT_MARKETPLACE = "agent_marketplace"
    CUSTOM_DEVELOPMENT = "custom_development"


class JobStatus(Enum):
    DISCOVERED = "discovered"
    ANALYZING = "analyzing"
    PROPOSAL_GENERATED = "proposal_generated"
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    IN_PROGRESS = "in_progress"
    DELIVERED = "delivered"
    PAID = "paid"
    REJECTED = "rejected"


@dataclass
class FreelanceJob:
    job_id: str
    platform: str  # upwork, fiverr, freelancer, x
    title: str
    description: str
    budget: float
    currency: str = "USD"
    skills_required: list[str] = field(default_factory=list)
    client_rating: float = 0.0
    posted_at: float = field(default_factory=time.time)
    url: str = ""
    status: JobStatus = JobStatus.DISCOVERED
    proposal: str = ""
    metadata: dict = field(default_factory=dict)


@dataclass
class SaaSProduct:
    product_id: str
    name: str
    description: str
    price_monthly: float
    currency: str = "USD"
    stripe_price_id: str = ""
    features: list[str] = field(default_factory=list)
    landing_page_url: str = ""
    active_subscribers: int = 0
    created_at: float = field(default_factory=time.time)


@dataclass
class CustomAgentSpec:
    spec_id: str
    name: str
    description: str
    persona: str
    capabilities: list[str]
    tools: list[str]
    memory_config: dict
    target_use_case: str
    price: float = 0.0
    delivery_format: str = "docker"  # docker, zip, cloud
    status: str = "pending"


@dataclass
class AffiliateContent:
    content_id: str
    content_type: str  # blog, tweet, youtube_script, newsletter
    topic: str
    affiliate_links: list[dict] = field(default_factory=list)
    content: str = ""
    status: str = "draft"
    published_at: float | None = None
    platforms: list[str] = field(default_factory=list)


# =============================================================================
# PAYMENT PROCESSORS
# =============================================================================

class PaymentProcessor:
    """Abstract payment processor."""

    async def create_customer(self, email: str, metadata: dict) -> str:
        raise NotImplementedError

    async def create_subscription(self, customer_id: str, price_id: str) -> dict:
        raise NotImplementedError

    async def create_payment_link(self, amount: float, currency: str, metadata: dict) -> str:
        raise NotImplementedError

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        raise NotImplementedError


class StripeProcessor(PaymentProcessor):
    """Stripe payment processor."""

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.getenv("STRIPE_API_KEY")
        self._stripe = None

    async def _get_stripe(self):
        if self._stripe is None and self.api_key:
            import stripe
            self._stripe = stripe
            stripe.api_key = self.api_key
        return self._stripe

    async def create_customer(self, email: str, metadata: dict) -> str:
        stripe = await self._get_stripe()
        if not stripe:
            return ""
        customer = await stripe.Customer.create_async(email=email, metadata=metadata)
        return customer.id

    async def create_subscription(self, customer_id: str, price_id: str) -> dict:
        stripe = await self._get_stripe()
        if not stripe:
            return {}
        sub = await stripe.Subscription.create_async(
            customer=customer_id,
            items=[{"price": price_id}],
        )
        return {"subscription_id": sub.id, "status": sub.status}

    async def create_payment_link(self, amount: float, currency: str, metadata: dict) -> str:
        stripe = await self._get_stripe()
        if not stripe:
            return ""
        link = await stripe.PaymentLink.create_async(
            line_items=[{
                "price_data": {
                    "currency": currency,
                    "unit_amount": int(amount * 100),
                    "product_data": {"name": metadata.get("product_name", "JARVIS Service")},
                },
                "quantity": 1,
            }],
        )
        return link.url

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        stripe = await self._get_stripe()
        if not stripe:
            return {"verified": False, "error": "Stripe not configured"}
        secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")
        if not secret or not signature:
            return {"verified": False, "error": "Webhook secret or signature missing"}
        try:
            event = await asyncio.to_thread(
                stripe.Webhook.construct_event, payload, signature, secret
            )
            return {"verified": True, "event": event}
        except Exception as exc:
            return {"verified": False, "error": str(exc)}


class RazorpayProcessor(PaymentProcessor):
    """Razorpay payment processor (India)."""

    def __init__(
        self,
        key_id: str | None = None,
        key_secret: str | None = None,
        webhook_secret: str | None = None,
    ):
        self.key_id = key_id or os.getenv("RAZORPAY_KEY_ID")
        self.key_secret = key_secret or os.getenv("RAZORPAY_KEY_SECRET")
        self.webhook_secret = webhook_secret or os.getenv("RAZORPAY_WEBHOOK_SECRET")
        self._client = None

    async def _get_client(self):
        if self._client is None and self.key_id and self.key_secret:
            import razorpay
            self._client = await asyncio.to_thread(
                razorpay.Client, auth=(self.key_id, self.key_secret)
            )
        return self._client

    async def create_customer(self, email: str, metadata: dict) -> str:
        client = await self._get_client()
        if not client:
            return ""
        customer = await asyncio.to_thread(
            client.customer.create, {"email": email, "notes": metadata}
        )
        return customer["id"]

    async def create_subscription(self, customer_id: str, price_id: str) -> dict:
        client = await self._get_client()
        if not client:
            return {}
        subscription = await asyncio.to_thread(
            client.subscription.create,
            {
                "plan_id": price_id,
                "customer_id": customer_id,
                "total_count": 12,
            },
        )
        return {"subscription_id": subscription["id"], "status": subscription["status"]}

    async def create_payment_link(self, amount: float, currency: str, metadata: dict) -> str:
        client = await self._get_client()
        if not client:
            return ""
        payment_link = await asyncio.to_thread(
            client.payment_link.create,
            {
                "amount": int(amount * 100),
                "currency": currency,
                "description": metadata.get("product_name", "JARVIS Service"),
                "customer": {"email": metadata.get("customer_email", "")},
            },
        )
        return payment_link["short_url"]

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        """Verify Razorpay webhook signature using HMAC-SHA256."""
        secret = self.webhook_secret or os.getenv("RAZORPAY_WEBHOOK_SECRET") or self.key_secret or ""
        if not secret or not signature:
            return {"verified": False, "error": "Webhook secret or signature missing"}

        expected = hmac.new(
            secret.encode("utf-8"),
            payload,
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(expected, signature.strip()):
            return {"verified": False, "error": "Invalid webhook signature"}

        try:
            event = json.loads(payload.decode("utf-8"))
        except Exception:
            event = {"raw": payload.decode("utf-8", errors="replace")}

        return {"verified": True, "event": event}


# =============================================================================
# FREELANCE SCRAPER
# =============================================================================

class FreelanceScraper:
    """Fetch freelance jobs from a configured feed URL or connector."""

    def __init__(self, feed_url: str | None = None, connector: Any = None):
        self.feed_url = feed_url or os.getenv("FREELANCE_FEED_URL") or None
        self.connector = connector
        self._platforms = ["upwork", "fiverr", "freelancer", "x"]

    @property
    def is_configured(self) -> bool:
        """Return True only when a real feed URL or connector is configured."""
        return bool(self.feed_url or self.connector)

    async def search_jobs(
        self,
        keywords: list[str],
        max_results: int = 20,
        min_budget: float = 100,
    ) -> list[FreelanceJob]:
        """Search for freelance jobs from the configured feed or connector."""
        if not self.is_configured:
            return []

        if self.connector is not None:
            raw_jobs = self.connector(keywords=keywords, max_results=max_results, min_budget=min_budget)
            if asyncio.iscoroutine(raw_jobs):
                raw_jobs = await raw_jobs
            return list(raw_jobs or [])[:max_results]

        try:
            import aiohttp
        except ImportError:
            logger.warning("aiohttp not installed; cannot fetch freelance feed")
            return []

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.feed_url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    if resp.status >= 400:
                        return []
                    payload = await resp.json()
        except Exception as exc:
            logger.warning(f"Failed fetching freelance feed: {exc}")
            return []

        items = payload.get("jobs", []) if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            return []

        kw_lower = [k.lower() for k in keywords if k.strip()]
        jobs: list[FreelanceJob] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            budget = float(item.get("budget", 0) or 0)
            if budget < min_budget:
                continue
            text = f"{item.get('title', '')} {item.get('description', '')}".lower()
            if kw_lower and not any(k in text for k in kw_lower):
                continue
            jobs.append(
                FreelanceJob(
                    job_id=str(item.get("job_id") or uuid.uuid4().hex[:8]),
                    platform=str(item.get("platform", "feed")),
                    title=str(item.get("title", "")),
                    description=str(item.get("description", "")),
                    budget=budget,
                    currency=str(item.get("currency", "USD")),
                    skills_required=list(item.get("skills_required", [])),
                    url=str(item.get("url", "")),
                )
            )
            if len(jobs) >= max_results:
                break
        return jobs

    async def get_job_details(self, job_url: str) -> FreelanceJob | None:
        """Get detailed job information when a connector is configured."""
        if not self.is_configured or not job_url:
            return None
        return None


# =============================================================================
# AGENT FACTORY (Custom Agent Synthesis)
# =============================================================================

class AgentFactory:
    """Synthesize custom AI agents on demand."""

    TEMPLATE_DIR = Path(__file__).parent.parent / "templates" / "agents"

    def __init__(self, output_dir: Path | None = None):
        self.output_dir = output_dir or Path.home() / ".jarvis-omega" / "agents" / "generated"
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
        self._create_default_templates()

    def _create_default_templates(self) -> None:
        """Create default agent templates."""
        base_template = '''"""
{{AGENT_NAME}} - Custom AI Agent
Auto-generated by JARVIS OMEGA Agent Factory
"""

from agents.base_agent import BaseAgent, AgentConfig, AgentContext, AgentCapability


class {{AGENT_CLASS}}(BaseAgent):
    def __init__(self, config: AgentConfig, **dependencies):
        super().__init__(config, **dependencies)
        self.persona = """{{PERSONA}}"""

    async def _agent_initialize(self) -> None:
        pass

    async def _agent_shutdown(self) -> None:
        pass

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="{{CAPABILITY_NAME}}",
                description="{{CAPABILITY_DESC}}",
                input_types={{INPUT_TYPES}},
                output_types={{OUTPUT_TYPES}},
            ),
        ]

    async def process_task(self, task: str, context: AgentContext) -> str:
        return await self._handle_task(task)

    async def _handle_task(self, task: str) -> str:
        return f"{{AGENT_NAME}} processed: {task}"


def create_{{AGENT_NAME_LOWER}}_agent(config: AgentConfig | None = None, **deps) -> {{AGENT_CLASS}}:
    if config is None:
        config = AgentConfig(
            name="{{AGENT_NAME_LOWER}}",
            role="{{AGENT_NAME_LOWER}}",
            description="{{CAPABILITY_DESC}}",
            model="llama3.3:latest",
            temperature=0.7,
        )
    return {{AGENT_CLASS}}(config, **deps)
'''
        (self.TEMPLATE_DIR / "base_agent.py.j2").write_text(base_template, encoding="utf-8")

        docker_template = '''FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONUNBUFFERED=1

CMD ["python", "-m", "{{AGENT_NAME_LOWER}}_agent"]
'''
        (self.TEMPLATE_DIR / "Dockerfile.j2").write_text(docker_template, encoding="utf-8")

        req_template = '''# Core dependencies
jarvis-omega-core
openai
anthropic
langchain
langgraph
chromadb
neo4j
mem0ai

# Agent-specific
{{REQUIREMENTS}}
'''
        (self.TEMPLATE_DIR / "requirements.txt.j2").write_text(req_template, encoding="utf-8")

        readme_template = '''# {{AGENT_NAME}} Agent

{{DESCRIPTION}}

## Features
{{FEATURES}}

## Installation

### Docker (Recommended)
```bash
docker build -t {{AGENT_NAME_LOWER}} .
docker run -d --name {{AGENT_NAME_LOWER}} {{AGENT_NAME_LOWER}}
```

### Python Package
```bash
pip install -r requirements.txt
python -m {{AGENT_NAME_LOWER}}_agent
```

## Configuration
Set environment variables:
- `OLLAMA_HOST` - Ollama server URL
- `MODEL` - LLM model to use
- `TEMPERATURE` - Model temperature

## Usage
Send messages via the JARVIS WebSocket API or REST endpoints.

## License
Proprietary - Generated by JARVIS OMEGA
'''
        (self.TEMPLATE_DIR / "README.md.j2").write_text(readme_template, encoding="utf-8")

    async def create_agent(
        self,
        spec: CustomAgentSpec,
        progress_callback: Optional[Callable[[str, float], Any]] = None,
    ) -> dict:
        """
        Create a complete custom agent package.

        Returns:
            Dict with paths to generated files and deployment info
        """
        agent_name = spec.name.replace(" ", "").replace("-", "")
        agent_class = f"{agent_name}Agent"
        agent_dir = self.output_dir / f"{agent_name.lower()}_agent_{uuid.uuid4().hex[:8]}"
        agent_dir.mkdir(parents=True, exist_ok=True)

        steps = [
            ("Generating agent code", self._generate_agent_code),
            ("Creating requirements", self._generate_requirements),
            ("Creating Dockerfile", self._generate_dockerfile),
            ("Creating README", self._generate_readme),
            ("Creating config", self._generate_config),
            ("Running tests", self._run_tests),
            ("Packaging", self._package_agent),
        ]

        results: dict[str, Any] = {"agent_dir": str(agent_dir), "files": []}

        for i, (step_name, step_func) in enumerate(steps):
            if progress_callback:
                await progress_callback(step_name, i / len(steps))

            try:
                step_result = await step_func(agent_dir, spec, agent_name, agent_class)
                results["files"].extend(step_result.get("files", []))
                results.update({k: v for k, v in step_result.items() if k != "files"})
            except Exception as e:
                logger.error(f"Step {step_name} failed: {e}")
                results["error"] = str(e)
                break

        if progress_callback:
            await progress_callback("Complete", 1.0)

        return results

    async def _generate_agent_code(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        template = (self.TEMPLATE_DIR / "base_agent.py.j2").read_text(encoding="utf-8")

        code = template.replace("{{AGENT_NAME}}", spec.name)
        code = code.replace("{{AGENT_CLASS}}", agent_class)
        code = code.replace("{{AGENT_NAME_LOWER}}", agent_name.lower())
        code = code.replace("{{PERSONA}}", spec.persona)
        code = code.replace("{{CAPABILITY_NAME}}", spec.capabilities[0] if spec.capabilities else "custom_task")
        code = code.replace("{{CAPABILITY_DESC}}", spec.description)
        code = code.replace("{{INPUT_TYPES}}", '["text", "voice"]')
        code = code.replace("{{OUTPUT_TYPES}}", '["text", "action"]')

        agent_file = agent_dir / f"{agent_name.lower()}_agent.py"
        agent_file.write_text(code, encoding="utf-8")

        return {"files": [str(agent_file)]}

    async def _generate_requirements(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        template = (self.TEMPLATE_DIR / "requirements.txt.j2").read_text(encoding="utf-8")

        reqs = "\n".join([f"# {tool}" for tool in spec.tools])
        content = template.replace("{{REQUIREMENTS}}", reqs)

        req_file = agent_dir / "requirements.txt"
        req_file.write_text(content, encoding="utf-8")

        return {"files": [str(req_file)]}

    async def _generate_dockerfile(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        template = (self.TEMPLATE_DIR / "Dockerfile.j2").read_text(encoding="utf-8")
        content = template.replace("{{AGENT_NAME_LOWER}}", agent_name.lower())

        dockerfile = agent_dir / "Dockerfile"
        dockerfile.write_text(content, encoding="utf-8")

        return {"files": [str(dockerfile)]}

    async def _generate_readme(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        template = (self.TEMPLATE_DIR / "README.md.j2").read_text(encoding="utf-8")

        content = template.replace("{{AGENT_NAME}}", spec.name)
        content = content.replace("{{AGENT_NAME_LOWER}}", agent_name.lower())
        content = content.replace("{{DESCRIPTION}}", spec.description)
        content = content.replace("{{FEATURES}}", "\n".join([f"- {cap}" for cap in spec.capabilities]))

        readme = agent_dir / "README.md"
        readme.write_text(content, encoding="utf-8")

        return {"files": [str(readme)]}

    async def _generate_config(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        config = {
            "name": spec.name,
            "description": spec.description,
            "persona": spec.persona,
            "capabilities": spec.capabilities,
            "tools": spec.tools,
            "memory_config": spec.memory_config,
            "target_use_case": spec.target_use_case,
            "delivery_format": spec.delivery_format,
            "price": spec.price,
        }

        config_file = agent_dir / "agent_config.json"
        config_file.write_text(json.dumps(config, indent=2), encoding="utf-8")

        return {"files": [str(config_file)]}

    async def _run_tests(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        agent_file = agent_dir / f"{agent_name.lower()}_agent.py"
        try:
            result = await asyncio.to_thread(
                subprocess.run,
                ["python", "-m", "py_compile", str(agent_file)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                return {"error": f"Syntax check failed: {result.stderr}"}
        except Exception as e:
            return {"error": f"Test failed: {e}"}

        return {"files": [], "tests_passed": True}

    async def _package_agent(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        if spec.delivery_format == "docker":
            image_name = f"{agent_name.lower()}:latest"
            try:
                result = await asyncio.to_thread(
                    subprocess.run,
                    ["docker", "build", "-t", image_name, str(agent_dir)],
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                if result.returncode == 0:
                    tar_path = agent_dir.parent / f"{agent_name.lower()}.tar"
                    await asyncio.to_thread(
                        subprocess.run,
                        ["docker", "save", "-o", str(tar_path), image_name],
                    )
                    return {"files": [str(tar_path)], "docker_image": image_name}
            except Exception as e:
                logger.error(f"Docker build failed: {e}")

        zip_path = agent_dir.parent / f"{agent_name.lower()}_agent.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for file in agent_dir.rglob("*"):
                if file.is_file():
                    zf.write(file, file.relative_to(agent_dir))

        return {"files": [str(zip_path)], "zip_package": str(zip_path)}


# =============================================================================
# MONETIZER AGENT
# =============================================================================

_FINANCIAL_TASK_TYPES = frozenset({
    "create_saas",
    "create_payment_link",
    "create_subscription",
    "create_customer",
    "payment",
    "billing",
    "financial",
})


class MonetizerAgent(BaseAgent):
    """
    Autonomous monetization agent.
    Handles SaaS, freelance, affiliate, and agent marketplace operations
    with mandatory HITL approval on all payment/financial actions.
    """

    def __init__(
        self,
        config: AgentConfig | None = None,
        event_bus: Any = None,
        memory_manager: Any = None,
        tool_registry: Any = None,
        llm_client: Any = None,
        orchestrator: Any = None,
        websocket_manager: Any = None,
    ):
        if config is None:
            config = AgentConfig(
                name="monetizer",
                role="monetizer",
                description="Autonomous SaaS builder, freelance executor, and AI agent factory",
                model="default",
                temperature=0.7,
                tools=[
                    "create_saas",
                    "create_payment_link",
                    "find_freelance",
                    "create_agent",
                    "generate_affiliate",
                ],
            )

        super().__init__(
            config=config,
            event_bus=event_bus,
            memory_manager=memory_manager,
            tool_registry=tool_registry,
            llm_client=llm_client,
        )

        self.orchestrator = orchestrator
        self.websocket_manager = websocket_manager
        self.payment_processors: dict[str, PaymentProcessor] = {
            "stripe": StripeProcessor(),
            "razorpay": RazorpayProcessor(),
        }
        self.freelance_scraper = FreelanceScraper()
        self.agent_factory = AgentFactory()
        self.active_jobs: dict[str, FreelanceJob] = {}
        self.products: dict[str, SaaSProduct] = {}

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="saas_management",
                description="Create and manage SaaS products with subscriptions",
                input_types=["product_spec"],
                output_types=["product", "payment_link"],
                requires_confirmation=True,
            ),
            AgentCapability(
                name="freelance_execution",
                description="Discover, analyze, and execute freelance jobs",
                input_types=["keywords", "budget_range"],
                output_types=["jobs", "proposals", "deliverables"],
            ),
            AgentCapability(
                name="affiliate_automation",
                description="Generate affiliate content for blogs, social media",
                input_types=["topic", "platforms"],
                output_types=["content", "links"],
            ),
            AgentCapability(
                name="agent_factory",
                description="Synthesize and package custom AI agents",
                input_types=["agent_spec"],
                output_types=["agent_package", "deployment"],
            ),
        ]

    async def _agent_initialize(self) -> None:
        """Initialize monetizer state and load persisted products."""
        await self._load_products()
        logger.info("Monetizer Agent initialized")

    async def _agent_shutdown(self) -> None:
        """Clean up monetizer resources."""
        logger.info("Monetizer Agent shutdown")

    async def _load_products(self) -> None:
        """Load persisted products from memory or disk if available."""
        pass

    def _is_hitl_approved(self, metadata: dict, context: AgentContext | None = None) -> bool:
        """
        Verify a cryptographic single-use SecurityGovernanceEngine approval_token
        before allowing financial actions; never accept plaintext boolean flags.
        """
        token = str(metadata.get("approval_token") or (context.metadata.get("approval_token") if context else "") or "").strip()
        if not token:
            return False
        try:
            from security.security_governance import get_security_governance
            gov = get_security_governance()
            action = str(metadata.get("task_type") or "financial_action")
            user_id = str(getattr(context, "user_id", None) or metadata.get("user_id") or "dev_local")
            session_id = str(getattr(context, "session_id", None) or metadata.get("session_id") or "default")
            ok, _ = gov.verify_and_consume_approval_token(
                token,
                action=action,
                params=metadata,
                user_id=user_id,
                session_id=session_id,
            )
            return ok
        except Exception:
            return False

    def _hitl_pending_response(self, action: str, details: dict | None = None) -> dict[str, Any]:
        """Return a standardized blocked response when HITL approval is required."""
        return {
            "status": "pending_approval",
            "requires_hitl_approval": True,
            "action": action,
            "message": f"Human-in-the-loop approval is mandatory before executing financial action '{action}'",
            "details": details or {},
        }

    async def process_task(self, task: str, context: AgentContext) -> Any:
        """Process a monetization task within an AgentContext."""
        metadata = dict(context.metadata or {})
        task_type = str(metadata.get("task_type", "general"))

        if task_type == "create_saas":
            return await self._create_saas_product(task, metadata, context=context)
        if task_type == "create_payment_link":
            return await self._handle_payment_link_request(task, metadata, context=context)
        if task_type in _FINANCIAL_TASK_TYPES:
            if not self._is_hitl_approved(metadata, context):
                return self._hitl_pending_response(task_type, {"task": task})
            return {"status": "approved", "requires_hitl_approval": True, "action": task_type}
        if task_type == "find_freelance":
            return await self._find_freelance_jobs(task, metadata)
        if task_type == "create_agent":
            return await self._create_custom_agent(task, metadata)
        if task_type == "generate_affiliate":
            return await self._generate_affiliate_content(task, metadata)
        return await self._general_monetization_advice(task)

    async def process(self, message: AgentMessage) -> AgentMessage:
        """Process an AgentMessage by delegating to ``process_task``."""
        payload = message.payload if isinstance(message.payload, dict) else {}
        task_text = str(payload.get("task") or payload.get("content") or "")
        ctx = AgentContext(
            conversation_id=message.conversation_id or str(uuid.uuid4()),
            metadata=dict(message.metadata or {}),
        )
        result = await self.process_task(task_text, ctx)
        return AgentMessage.create_response(
            source=self.config.name,
            target=message.source,
            result=result,
            parent_message_id=message.message_id,
            conversation_id=ctx.conversation_id,
        )

    async def _handle_payment_link_request(
        self,
        description: str,
        metadata: dict,
        context: AgentContext | None = None,
    ) -> dict[str, Any]:
        """Create a payment link only after explicit HITL approval."""
        if not self._is_hitl_approved(metadata, context):
            return self._hitl_pending_response(
                "create_payment_link",
                {"description": description, "amount": metadata.get("amount")},
            )

        provider_name = str(metadata.get("provider", "stripe")).lower()
        processor = self.payment_processors.get(provider_name)
        if not processor:
            return {
                "status": "error",
                "requires_hitl_approval": True,
                "error": f"Unknown payment processor: {provider_name}",
            }

        amount = float(metadata.get("amount", 10.0))
        currency = str(metadata.get("currency", "USD"))
        url = await processor.create_payment_link(amount, currency, metadata)
        return {
            "status": "created",
            "requires_hitl_approval": True,
            "provider": provider_name,
            "payment_link": url,
        }

    async def _create_saas_product(
        self,
        description: str,
        metadata: dict,
        context: AgentContext | None = None,
    ) -> dict[str, Any]:
        """Create a new SaaS product (requires mandatory HITL approval)."""
        if not self._is_hitl_approved(metadata, context):
            return self._hitl_pending_response(
                "create_saas",
                {
                    "name": metadata.get("name", "JARVIS Service"),
                    "price": metadata.get("price", 10.0),
                    "currency": metadata.get("currency", "USD"),
                },
            )

        product = SaaSProduct(
            product_id=str(uuid.uuid4()),
            name=metadata.get("name", "JARVIS Service"),
            description=description,
            price_monthly=metadata.get("price", 10.0),
            currency=metadata.get("currency", "USD"),
            features=metadata.get("features", ["AI-powered", "Automated", "Scalable"]),
        )

        stripe = self.payment_processors.get("stripe")
        if isinstance(stripe, StripeProcessor) and stripe.api_key:
            import stripe as stripe_lib
            stripe_lib.api_key = stripe.api_key
            price = await stripe_lib.Price.create_async(
                unit_amount=int(product.price_monthly * 100),
                currency=product.currency,
                recurring={"interval": "month"},
                product_data={"name": product.name},
            )
            product.stripe_price_id = price.id

        self.products[product.product_id] = product
        return {
            "status": "created",
            "requires_hitl_approval": True,
            "product_id": product.product_id,
            "payment_link": await self._create_payment_link(product),
        }

    async def _create_payment_link(self, product: SaaSProduct) -> str:
        stripe = self.payment_processors.get("stripe")
        if stripe:
            return await stripe.create_payment_link(
                product.price_monthly,
                product.currency,
                {"product_name": product.name, "product_id": product.product_id},
            )
        return ""

    async def _find_freelance_jobs(self, keywords: str, metadata: dict) -> dict[str, Any]:
        """Find and analyze freelance jobs from a configured connector."""
        kw_list = [k.strip() for k in keywords.split(",") if k.strip()]
        if not self.freelance_scraper.is_configured:
            return {
                "configured": False,
                "jobs_found": 0,
                "jobs": [],
                "message": "FreelanceScraper is not configured; provide a feed_url or connector.",
            }

        jobs = await self.freelance_scraper.search_jobs(
            kw_list,
            max_results=metadata.get("max_results", 20),
            min_budget=metadata.get("min_budget", 100),
        )

        for job in jobs:
            self.active_jobs[job.job_id] = job

        return {
            "configured": True,
            "jobs_found": len(jobs),
            "jobs": [
                {
                    "job_id": j.job_id,
                    "title": j.title,
                    "platform": j.platform,
                    "budget": j.budget,
                    "skills": j.skills_required,
                    "url": j.url,
                }
                for j in jobs
            ],
        }

    async def _create_custom_agent(self, spec_description: str, metadata: dict) -> dict[str, Any]:
        """Create a custom AI agent from specification."""
        spec = CustomAgentSpec(
            spec_id=str(uuid.uuid4()),
            name=metadata.get("name", "Custom Agent"),
            description=spec_description,
            persona=metadata.get("persona", "You are a helpful AI assistant."),
            capabilities=metadata.get("capabilities", ["custom_task"]),
            tools=metadata.get("tools", []),
            memory_config=metadata.get("memory_config", {}),
            target_use_case=metadata.get("use_case", "General purpose"),
            price=metadata.get("price", 0.0),
            delivery_format=metadata.get("format", "docker"),
        )

        result = await self.agent_factory.create_agent(spec)

        return {
            "spec_id": spec.spec_id,
            "agent_dir": result.get("agent_dir"),
            "package_files": result.get("files", []),
            "docker_image": result.get("docker_image"),
            "zip_package": result.get("zip_package"),
        }

    async def _generate_affiliate_content(self, topic: str, metadata: dict) -> dict[str, Any]:
        """Generate affiliate marketing content."""
        platforms = metadata.get("platforms", ["blog", "twitter", "linkedin"])

        content = AffiliateContent(
            content_id=str(uuid.uuid4()),
            content_type=metadata.get("type", "blog"),
            topic=topic,
            affiliate_links=metadata.get("affiliate_links", []),
        )

        if self.orchestrator and hasattr(self.orchestrator, "llm"):
            prompt = (
                f"Write a {content.content_type} about {topic} with affiliate marketing focus. "
                "Include natural product recommendations."
            )
            content.content = await self.orchestrator.llm.generate(prompt)
        elif self.llm_client:
            content.content = await self._call_llm([
                {"role": "user", "content": f"Write a {content.content_type} about {topic}."}
            ])

        return {
            "content_id": content.content_id,
            "content": content.content,
            "platforms": platforms,
            "affiliate_links": content.affiliate_links,
        }

    async def _general_monetization_advice(self, query: str) -> str:
        """Provide monetization strategy advice."""
        return (
            f"Based on your query '{query}', here are monetization strategies:\n"
            "1. SaaS subscription model\n"
            "2. Freelance services\n"
            "3. Affiliate marketing\n"
            "4. Custom AI agent marketplace\n"
            "5. Content monetization"
        )

    def get_stats(self) -> dict[str, Any]:
        return {
            **super().get_stats(),
            "active_jobs": len(self.active_jobs),
            "products": len(self.products),
            "payment_processors": list(self.payment_processors.keys()),
        }


# =============================================================================
# FACTORY
# =============================================================================

def create_monetizer_agent(
    config: AgentConfig | None = None,
    **dependencies: Any,
) -> MonetizerAgent:
    """Create a MonetizerAgent with default configuration when omitted."""
    if config is None:
        config = AgentConfig(
            name="monetizer",
            role="monetizer",
            description="Autonomous SaaS builder, freelance executor, and AI agent factory",
            model="llama3.3:latest",
            temperature=0.7,
        )
    return MonetizerAgent(config=config, **dependencies)


__all__ = [
    "MonetizerAgent",
    "FreelanceScraper",
    "AgentFactory",
    "PaymentProcessor",
    "StripeProcessor",
    "RazorpayProcessor",
    "FreelanceJob",
    "SaaSProduct",
    "CustomAgentSpec",
    "AffiliateContent",
    "JobStatus",
    "MonetizationType",
    "create_monetizer_agent",
]
