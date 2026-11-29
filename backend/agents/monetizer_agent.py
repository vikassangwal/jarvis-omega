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
import json
import logging
import os
import shutil
import subprocess
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from agents.base_agent import BaseAgent, AgentConfig, AgentCapability, AgentMessage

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
            return {}
        try:
            event = stripe.Webhook.construct_event(payload, signature, os.getenv("STRIPE_WEBHOOK_SECRET", ""))
            return {"verified": True, "event": event}
        except Exception:
            return {"verified": False}


class RazorpayProcessor(PaymentProcessor):
    """Razorpay payment processor (India)."""

    def __init__(self, key_id: str | None = None, key_secret: str | None = None):
        self.key_id = key_id or os.getenv("RAZORPAY_KEY_ID")
        self.key_secret = key_secret or os.getenv("RAZORPAY_KEY_SECRET")
        self._client = None

    async def _get_client(self):
        if self._client is None and self.key_id and self.key_secret:
            import razorpay
            self._client = razorpay.Client(auth=(self.key_id, self.key_secret))
        return self._client

    async def create_customer(self, email: str, metadata: dict) -> str:
        client = await self._get_client()
        if not client:
            return ""
        customer = client.customer.create({"email": email, "notes": metadata})
        return customer["id"]

    async def create_subscription(self, customer_id: str, price_id: str) -> dict:
        client = await self._get_client()
        if not client:
            return {}
        plan = client.plan.fetch(price_id)
        subscription = client.subscription.create({
            "plan_id": price_id,
            "customer_id": customer_id,
            "total_count": 12,
        })
        return {"subscription_id": subscription["id"], "status": subscription["status"]}

    async def create_payment_link(self, amount: float, currency: str, metadata: dict) -> str:
        client = await self._get_client()
        if not client:
            return ""
        payment_link = client.payment_link.create({
            "amount": int(amount * 100),
            "currency": currency,
            "description": metadata.get("product_name", "JARVIS Service"),
            "customer": {"email": metadata.get("customer_email", "")},
        })
        return payment_link["short_url"]


# =============================================================================
# FREELANCE SCRAPER
# =============================================================================

class FreelanceScraper:
    """Scrape freelance job platforms."""

    def __init__(self):
        self._platforms = ["upwork", "fiverr", "freelancer", "x"]

    async def search_jobs(
        self,
        keywords: list[str],
        max_results: int = 20,
        min_budget: float = 100,
    ) -> list[FreelanceJob]:
        """Search for freelance jobs."""
        jobs = []

        # In production, would use platform APIs or web scraping
        # For now, return mock data structure
        for i, keyword in enumerate(keywords[:3]):
            job = FreelanceJob(
                job_id=f"job_{uuid.uuid4().hex[:8]}",
                platform="upwork",
                title=f"{keyword} Expert Needed",
                description=f"We need an expert in {keyword} for a project...",
                budget=min_budget + i * 500,
                skills_required=[keyword, "Python", "API Integration"],
                url=f"https://upwork.com/jobs/{uuid.uuid4().hex[:8]}",
            )
            jobs.append(job)

        return jobs

    async def get_job_details(self, job_url: str) -> FreelanceJob | None:
        """Get detailed job information."""
        # Would scrape job page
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

        # Ensure template directory exists
        self.TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
        self._create_default_templates()

    def _create_default_templates(self) -> None:
        """Create default agent templates."""
        # Base agent template
        base_template = '''"""
{{AGENT_NAME}} - Custom AI Agent
Auto-generated by JARVIS OMEGA Agent Factory
"""

from agents.base_agent import BaseAgent, AgentConfig, AgentCapability, AgentMessage


class {{AGENT_CLASS}}(BaseAgent):
    def __init__(self, config: AgentConfig, **dependencies):
        super().__init__(config, **dependencies)
        self.persona = """{{PERSONA}}"""

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="{{CAPABILITY_NAME}}",
                description="{{CAPABILITY_DESC}}",
                input_types={{INPUT_TYPES}},
                output_types={{OUTPUT_TYPES}},
            ),
        ]

    async def process(self, message: AgentMessage) -> AgentMessage:
        # Custom agent logic here
        response = await self._handle_task(message.content)
        return AgentMessage(
            id=message.id,
            type="response",
            content=response,
            source="{{AGENT_NAME_LOWER}}",
            target=message.source,
        )

    async def _handle_task(self, task: str) -> str:
        # Implement specific task handling
        return f"{{AGENT_NAME}} processed: {task}"


def create_{{AGENT_NAME_LOWER}}_agent(config: AgentConfig | None = None, **deps) -> {{AGENT_CLASS}}:
    if config is None:
        config = AgentConfig(
            name="{{AGENT_NAME_LOWER}}",
            model="llama3.3:latest",
            temperature=0.7,
        )
    return {{AGENT_CLASS}}(config, **deps)
'''
        (self.TEMPLATE_DIR / "base_agent.py.j2").write_text(base_template)

        # Docker template
        docker_template = '''FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONUNBUFFERED=1

CMD ["python", "-m", "{{AGENT_NAME_LOWER}}_agent"]
'''
        (self.TEMPLATE_DIR / "Dockerfile.j2").write_text(docker_template)

        # Requirements template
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
        (self.TEMPLATE_DIR / "requirements.txt.j2").write_text(req_template)

        # README template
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
        (self.TEMPLATE_DIR / "README.md.j2").write_text(readme_template)

    async def create_agent(
        self,
        spec: CustomAgentSpec,
        progress_callback: Optional[callable] = None,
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

        results = {"agent_dir": str(agent_dir), "files": []}

        for i, (step_name, step_func) in enumerate(steps):
            if progress_callback:
                await progress_callback(step_name, i / len(steps))

            try:
                step_result = await step_func(agent_dir, spec, agent_name, agent_class)
                results["files"].extend(step_result.get("files", []))
                results.update(step_result)
            except Exception as e:
                logger.error(f"Step {step_name} failed: {e}")
                results["error"] = str(e)
                break

        if progress_callback:
            await progress_callback("Complete", 1.0)

        return results

    async def _generate_agent_code(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        template = (self.TEMPLATE_DIR / "base_agent.py.j2").read_text()

        code = template.replace("{{AGENT_NAME}}", spec.name)
        code = code.replace("{{AGENT_CLASS}}", agent_class)
        code = code.replace("{{AGENT_NAME_LOWER}}", agent_name.lower())
        code = code.replace("{{PERSONA}}", spec.persona)
        code = code.replace("{{CAPABILITY_NAME}}", spec.capabilities[0] if spec.capabilities else "custom_task")
        code = code.replace("{{CAPABILITY_DESC}}", spec.description)
        code = code.replace("{{INPUT_TYPES}}", '["text", "voice"]')
        code = code.replace("{{OUTPUT_TYPES}}", '["text", "action"]')

        agent_file = agent_dir / f"{agent_name.lower()}_agent.py"
        agent_file.write_text(code)

        return {"files": [str(agent_file)]}

    async def _generate_requirements(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        template = (self.TEMPLATE_DIR / "requirements.txt.j2").read_text()

        reqs = "\n".join([f"# {tool}" for tool in spec.tools])
        content = template.replace("{{REQUIREMENTS}}", reqs)

        req_file = agent_dir / "requirements.txt"
        req_file.write_text(content)

        return {"files": [str(req_file)]}

    async def _generate_dockerfile(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        template = (self.TEMPLATE_DIR / "Dockerfile.j2").read_text()
        content = template.replace("{{AGENT_NAME_LOWER}}", agent_name.lower())

        dockerfile = agent_dir / "Dockerfile"
        dockerfile.write_text(content)

        return {"files": [str(dockerfile)]}

    async def _generate_readme(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        template = (self.TEMPLATE_DIR / "README.md.j2").read_text()

        content = template.replace("{{AGENT_NAME}}", spec.name)
        content = content.replace("{{AGENT_NAME_LOWER}}", agent_name.lower())
        content = content.replace("{{DESCRIPTION}}", spec.description)
        content = content.replace("{{FEATURES}}", "\n".join([f"- {cap}" for cap in spec.capabilities]))

        readme = agent_dir / "README.md"
        readme.write_text(content)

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
        config_file.write_text(json.dumps(config, indent=2))

        return {"files": [str(config_file)]}

    async def _run_tests(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        # Basic syntax check
        agent_file = agent_dir / f"{agent_name.lower()}_agent.py"
        try:
            result = subprocess.run(
                ["python", "-m", "py_compile", str(agent_file)],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode != 0:
                return {"error": f"Syntax check failed: {result.stderr}"}
        except Exception as e:
            return {"error": f"Test failed: {e}"}

        return {"files": [], "tests_passed": True}

    async def _package_agent(self, agent_dir: Path, spec: CustomAgentSpec, agent_name: str, agent_class: str) -> dict:
        if spec.delivery_format == "docker":
            # Build Docker image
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
                    return {"files": [str(tar_path)], "docker_image": image_name}
            except Exception as e:
                logger.error(f"Docker build failed: {e}")

        # Create ZIP package
        zip_path = agent_dir.parent / f"{agent_name.lower()}_agent.zip"
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for file in agent_dir.rglob('*'):
                if file.is_file():
                    zf.write(file, file.relative_to(agent_dir))

        return {"files": [str(zip_path)], "zip_package": str(zip_path)}


# =============================================================================
# MONETIZER AGENT
# =============================================================================

class MonetizerAgent(BaseAgent):
    """
    Autonomous monetization agent.
    Handles SaaS, freelance, affiliate, and agent marketplace operations.
    """

    def __init__(
        self,
        config: AgentConfig,
        orchestrator=None,
        memory_manager=None,
        event_bus=None,
        websocket_manager=None,
    ):
        super().__init__(config, orchestrator, memory_manager, event_bus, websocket_manager)

        self.payment_processors = {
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

    async def initialize(self) -> bool:
        await super().initialize()
        await self._load_products()
        logger.info("Monetizer Agent initialized")
        return True

    async def _load_products(self) -> None:
        # Load products from memory/database
        pass

    async def process(self, message: AgentMessage) -> AgentMessage:
        """Process monetization tasks."""
        task_type = message.metadata.get("task_type", "general")
        content = message.content

        if task_type == "create_saas":
            result = await self._create_saas_product(content, message.metadata)
        elif task_type == "find_freelance":
            result = await self._find_freelance_jobs(content, message.metadata)
        elif task_type == "create_agent":
            result = await self._create_custom_agent(content, message.metadata)
        elif task_type == "generate_affiliate":
            result = await self._generate_affiliate_content(content, message.metadata)
        else:
            result = await self._general_monetization_advice(content)

        return AgentMessage(
            id=str(uuid.uuid4()),
            type="response",
            content=json.dumps(result) if isinstance(result, dict) else str(result),
            source="monetizer",
            target=message.source,
            metadata={"task_type": task_type},
        )

    async def _create_saas_product(self, description: str, metadata: dict) -> dict:
        """Create a new SaaS product."""
        product = SaaSProduct(
            product_id=str(uuid.uuid4()),
            name=metadata.get("name", "JARVIS Service"),
            description=description,
            price_monthly=metadata.get("price", 10.0),
            currency=metadata.get("currency", "USD"),
            features=metadata.get("features", ["AI-powered", "Automated", "Scalable"]),
        )

        # Create Stripe price
        stripe = self.payment_processors.get("stripe")
        if stripe and stripe.api_key:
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
        return {"product_id": product.product_id, "payment_link": await self._create_payment_link(product)}

    async def _create_payment_link(self, product: SaaSProduct) -> str:
        stripe = self.payment_processors.get("stripe")
        if stripe:
            return await stripe.create_payment_link(
                product.price_monthly,
                product.currency,
                {"product_name": product.name, "product_id": product.product_id}
            )
        return ""

    async def _find_freelance_jobs(self, keywords: str, metadata: dict) -> dict:
        """Find and analyze freelance jobs."""
        kw_list = [k.strip() for k in keywords.split(",")]
        jobs = await self.freelance_scraper.search_jobs(
            kw_list,
            max_results=metadata.get("max_results", 20),
            min_budget=metadata.get("min_budget", 100),
        )

        # Store jobs
        for job in jobs:
            self.active_jobs[job.job_id] = job

        return {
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

    async def _create_custom_agent(self, spec_description: str, metadata: dict) -> dict:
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

        # Generate agent
        result = await self.agent_factory.create_agent(spec)

        return {
            "spec_id": spec.spec_id,
            "agent_dir": result.get("agent_dir"),
            "package_files": result.get("files", []),
            "docker_image": result.get("docker_image"),
            "zip_package": result.get("zip_package"),
        }

    async def _generate_affiliate_content(self, topic: str, metadata: dict) -> dict:
        """Generate affiliate marketing content."""
        platforms = metadata.get("platforms", ["blog", "twitter", "linkedin"])

        content = AffiliateContent(
            content_id=str(uuid.uuid4()),
            content_type=metadata.get("type", "blog"),
            topic=topic,
            affiliate_links=metadata.get("affiliate_links", []),
        )

        # Generate content using LLM
        if self.orchestrator and hasattr(self.orchestrator, 'llm'):
            prompt = f"Write a {content.content_type} about {topic} with affiliate marketing focus. Include natural product recommendations."
            content.content = await self.orchestrator.llm.generate(prompt)

        return {
            "content_id": content.content_id,
            "content": content.content,
            "platforms": platforms,
            "affiliate_links": content.affiliate_links,
        }

    async def _general_monetization_advice(self, query: str) -> str:
        """Provide monetization strategy advice."""
        return f"Based on your query '{query}', here are monetization strategies:\n1. SaaS subscription model\n2. Freelance services\n3. Affiliate marketing\n4. Custom AI agent marketplace\n5. Content monetization"

    def get_stats(self) -> dict:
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
    **dependencies,
) -> MonetizerAgent:
    if config is None:
        config = AgentConfig(
            name="monetizer",
            model="llama3.3:latest",
            temperature=0.7,
        )
    return MonetizerAgent(config, **dependencies)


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