"""
JARVIS OMEGA - Commander Agent
===============================
Primary conversation agent and persona controller.
Handles natural language understanding, intent classification,
and routes to specialist agents.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from agents.base_agent import BaseAgent, AgentConfig, AgentCapability, AgentMessage

logger = logging.getLogger("jarvis.agents.commander")


# =============================================================================
# COMMANDER TYPES
# =============================================================================

class IntentCategory(Enum):
    GENERAL_CHAT = "general_chat"
    SYSTEM_CONTROL = "system_control"
    FILE_OPERATION = "file_operation"
    WEB_SEARCH = "web_search"
    CODE_EXECUTION = "code_execution"
    BROWSER_AUTOMATION = "browser_automation"
    MEMORY_QUERY = "memory_query"
    PLANNING = "planning"
    CREATIVE_TASK = "creative_task"
    SECURITY = "security"
    MONETIZATION = "monetization"
    AGENT_CREATION = "agent_creation"
    SETTINGS = "settings"
    UNKNOWN = "unknown"


@dataclass
class Intent:
    category: IntentCategory
    confidence: float
    entities: dict = field(default_factory=dict)
    suggested_agent: str = ""
    reasoning: str = ""


@dataclass
class ConversationContext:
    """Conversation context for commander agent."""
    conversation_id: str
    user_id: str
    language: str = "en"
    history: list[dict] = field(default_factory=list)
    active_agents: list[str] = field(default_factory=list)
    current_task: str | None = None
    metadata: dict = field(default_factory=dict)


# =============================================================================
# INTENT CLASSIFIER
# =============================================================================

class IntentClassifier:
    """Classify user intent from natural language."""

    def __init__(self):
        self._patterns = self._build_patterns()
        self._agent_mapping = {
            IntentCategory.SYSTEM_CONTROL: "executor",
            IntentCategory.FILE_OPERATION: "executor",
            IntentCategory.WEB_SEARCH: "researcher",
            IntentCategory.CODE_EXECUTION: "executor",
            IntentCategory.BROWSER_AUTOMATION: "executor",
            IntentCategory.MEMORY_QUERY: "orchestrator",
            IntentCategory.PLANNING: "planner",
            IntentCategory.CREATIVE_TASK: "creative",
            IntentCategory.SECURITY: "guardian",
            IntentCategory.MONETIZATION: "monetizer",
            IntentCategory.AGENT_CREATION: "toolsmith",
            IntentCategory.SETTINGS: "orchestrator",
        }

    def _build_patterns(self) -> dict[IntentCategory, list[dict]]:
        return {
            IntentCategory.SYSTEM_CONTROL: [
                {"keywords": ["open", "close", "start", "stop", "restart", "launch", "kill", "process", "service", "volume", "brightness", "wifi", "bluetooth", "shutdown", "sleep", "lock"]},
                {"patterns": [r"\b(open|close|start|stop|launch|kill|restart)\b.*\b(app|application|program|service|process)\b"]},
            ],
            IntentCategory.FILE_OPERATION: [
                {"keywords": ["create", "delete", "copy", "move", "rename", "read", "write", "file", "folder", "directory", "search", "find", "archive", "zip", "extract"]},
                {"patterns": [r"\b(create|delete|copy|move|rename|read|write)\b.*\b(file|folder|directory)\b"]},
            ],
            IntentCategory.WEB_SEARCH: [
                {"keywords": ["search", "find", "look up", "google", "research", "what is", "who is", "how to", "latest", "news", "price", "weather"]},
                {"patterns": [r"\b(search|find|look up|google|research)\b"]},
            ],
            IntentCategory.CODE_EXECUTION: [
                {"keywords": ["run", "execute", "python", "script", "code", "bash", "shell", "terminal", "command", "install", "pip", "npm"]},
                {"patterns": [r"\b(run|execute)\b.*\b(python|script|code|bash|shell|command)\b"]},
            ],
            IntentCategory.BROWSER_AUTOMATION: [
                {"keywords": ["browse", "navigate", "click", "fill", "form", "login", "scrape", "screenshot", "website", "webpage", "url"]},
                {"patterns": [r"\b(browse|navigate|click|fill|scrape|screenshot)\b.*\b(website|webpage|url|page)\b"]},
            ],
            IntentCategory.MEMORY_QUERY: [
                {"keywords": ["remember", "recall", "what did", "what was", "search memory", "find in memory", "conversation", "history"]},
                {"patterns": [r"\b(remember|recall|what did i|what was)\b"]},
            ],
            IntentCategory.PLANNING: [
                {"keywords": ["plan", "schedule", "remind", "calendar", "meeting", "appointment", "deadline", "timeline", "roadmap", "strategy"]},
                {"patterns": [r"\b(plan|schedule|remind|calendar|meeting|deadline)\b"]},
            ],
            IntentCategory.CREATIVE_TASK: [
                {"keywords": ["write", "create", "design", "generate", "story", "poem", "article", "email", "document", "presentation", "image", "art", "music"]},
                {"patterns": [r"\b(write|create|design|generate)\b.*\b(story|poem|article|email|document|presentation|image|art|music)\b"]},
            ],
            IntentCategory.SECURITY: [
                {"keywords": ["secure", "encrypt", "decrypt", "password", "vault", "lock", "unlock", "biometric", "face", "voice", "scan", "threat", "firewall", "anonymize"]},
                {"patterns": [r"\b(secure|encrypt|decrypt|password|vault|lock|unlock|biometric|anonymize)\b"]},
            ],
            IntentCategory.MONETIZATION: [
                {"keywords": ["earn", "money", "monetize", "freelance", "saas", "stripe", "payment", "subscription", "client", "proposal", "invoice", "affiliate"]},
                {"patterns": [r"\b(earn|money|monetize|freelance|saas|stripe|payment|subscription)\b"]},
            ],
            IntentCategory.AGENT_CREATION: [
                {"keywords": ["create agent", "build agent", "make agent", "custom agent", "new tool", "create tool", "build tool", "automate"]},
                {"patterns": [r"\b(create|build|make)\b.*\b(agent|tool|automation)\b"]},
            ],
            IntentCategory.SETTINGS: [
                {"keywords": ["settings", "config", "configure", "preferences", "options", "language", "voice", "theme", "model"]},
                {"patterns": [r"\b(settings|config|configure|preferences|options)\b"]},
            ],
        }

    def classify(self, text: str, context: ConversationContext | None = None) -> Intent:
        """Classify intent from text."""
        text_lower = text.lower()

        best_category = IntentCategory.GENERAL_CHAT
        best_score = 0.0
        best_entities = {}

        for category, pattern_list in self._patterns.items():
            score = 0.0
            entities = {}

            for pattern in pattern_list:
                # Keyword matching
                if "keywords" in pattern:
                    for kw in pattern["keywords"]:
                        if kw in text_lower:
                            score += 1.0
                            entities.setdefault("keywords", []).append(kw)

                # Regex pattern matching
                if "patterns" in pattern:
                    import re
                    for pat in pattern["patterns"]:
                        if re.search(pat, text_lower):
                            score += 2.0
                            entities.setdefault("patterns", []).append(pat)

            # Boost score based on context
            if context and context.current_task:
                if category.value in context.current_task.lower():
                    score += 1.0

            if score > best_score:
                best_score = score
                best_category = category
                best_entities = entities

        # Normalize confidence
        confidence = min(1.0, best_score / 5.0)

        # If no strong match, default to general chat
        if confidence < 0.3:
            best_category = IntentCategory.GENERAL_CHAT
            confidence = 0.5

        suggested_agent = self._agent_mapping.get(best_category, "orchestrator")

        return Intent(
            category=best_category,
            confidence=confidence,
            entities=best_entities,
            suggested_agent=suggested_agent,
            reasoning=f"Matched {best_category.value} with confidence {confidence:.2f}",
        )


# =============================================================================
# COMMANDER AGENT
# =============================================================================

class CommanderAgent(BaseAgent):
    """
    Primary conversation agent - the "face" of JARVIS.
    Handles intent classification, conversation management, and agent routing.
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

        self.intent_classifier = IntentClassifier()
        self.conversations: dict[str, ConversationContext] = {}
        self._persona = self._load_persona()

    def _load_persona(self) -> dict:
        return {
            "name": "JARVIS",
            "personality": "professional, helpful, slightly witty, proactive",
            "language_style": "concise, clear, technical when needed",
            "greeting": "Good {time_of_day}, sir. How may I assist you?",
            "farewell": "Goodbye, sir. I'll be here if you need anything.",
            "acknowledgments": ["Understood.", "Right away, sir.", "Consider it done.", "On it."],
        }

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="conversation",
                description="Natural language conversation and intent understanding",
                input_types=["text", "voice"],
                output_types=["text", "action_plan"],
            ),
            AgentCapability(
                name="intent_classification",
                description="Classify user intent and route to appropriate agent",
                input_types=["text"],
                output_types=["intent", "agent_routing"],
            ),
            AgentCapability(
                name="conversation_management",
                description="Manage multi-turn conversations with context",
                input_types=["text", "context"],
                output_types=["response", "context_update"],
            ),
            AgentCapability(
                name="persona_control",
                description="Control JARVIS personality and response style",
                input_types=["settings"],
                output_types=["persona_config"],
            ),
        ]

    async def initialize(self) -> bool:
        await super().initialize()
        await self.intent_classifier.initialize() if hasattr(self.intent_classifier, 'initialize') else None
        logger.info("Commander Agent initialized")
        return True

    async def process(self, message: AgentMessage) -> AgentMessage:
        """Process incoming message and generate response."""
        user_id = message.metadata.get("user_id", "default")
        conversation_id = message.metadata.get("conversation_id", str(uuid.uuid4()))

        # Get or create conversation context
        context = self.conversations.get(conversation_id)
        if not context:
            context = ConversationContext(
                conversation_id=conversation_id,
                user_id=user_id,
                language=message.metadata.get("language", "en"),
            )
            self.conversations[conversation_id] = context

        # Add to history
        context.history.append({
            "role": "user",
            "content": message.content,
            "timestamp": time.time(),
        })

        # Classify intent
        intent = self.intent_classifier.classify(message.content, context)

        # Route to appropriate agent or handle directly
        if intent.category == IntentCategory.GENERAL_CHAT:
            response = await self._handle_general_chat(message.content, context, intent)
        else:
            response = await self._route_to_specialist(message.content, context, intent)

        # Add response to history
        context.history.append({
            "role": "assistant",
            "content": response,
            "timestamp": time.time(),
            "intent": intent.category.value,
            "agent": intent.suggested_agent,
        })

        # Trim history
        if len(context.history) > 50:
            context.history = context.history[-50:]

        return AgentMessage(
            id=str(uuid.uuid4()),
            type="response",
            content=response,
            source="commander",
            target=message.source,
            metadata={
                "conversation_id": conversation_id,
                "intent": intent.category.value,
                "confidence": intent.confidence,
                "routed_to": intent.suggested_agent,
            },
        )

    async def _handle_general_chat(
        self,
        content: str,
        context: ConversationContext,
        intent: Intent,
    ) -> str:
        """Handle general conversation."""
        # Use LLM for general chat
        if self.orchestrator and hasattr(self.orchestrator, 'llm'):
            prompt = self._build_chat_prompt(content, context)
            response = await self.orchestrator.llm.generate(prompt)
            return response

        # Fallback responses
        greetings = ["hello", "hi", "hey", "good morning", "good evening", "good afternoon"]
        if any(g in content.lower() for g in greetings):
            import datetime
            hour = datetime.datetime.now().hour
            if hour < 12:
                tod = "morning"
            elif hour < 17:
                tod = "afternoon"
            else:
                tod = "evening"
            return self._persona["greeting"].format(time_of_day=tod)

        if any(w in content.lower() for w in ["bye", "goodbye", "see you", "farewell"]):
            return self._persona["farewell"]

        if "thank" in content.lower():
            return "You're welcome, sir."

        return "I understand. How can I assist you further?"

    def _build_chat_prompt(self, content: str, context: ConversationContext) -> str:
        """Build prompt for LLM chat."""
        history_str = "\n".join([
            f"{'User' if h['role'] == 'user' else 'JARVIS'}: {h['content']}"
            for h in context.history[-10:]
        ])

        return f"""You are JARVIS, an advanced AI assistant. You are professional, helpful, and slightly witty.

Conversation history:
{history_str}

User: {content}

JARVIS:"""

    async def _route_to_specialist(
        self,
        content: str,
        context: ConversationContext,
        intent: Intent,
    ) -> str:
        """Route task to specialist agent."""
        agent_name = intent.suggested_agent

        if self.orchestrator:
            # Send to orchestrator for agent routing
            result = await self.orchestrator.route_task(
                agent_name=agent_name,
                task=content,
                context={
                    "conversation_id": context.conversation_id,
                    "user_id": context.user_id,
                    "intent": intent.category.value,
                    "entities": intent.entities,
                }
            )

            if isinstance(result, dict):
                return result.get("response", "Task completed.")
            return str(result)

        return f"I'll need to route this to the {agent_name} agent, but the orchestrator is not available."

    async def chat(
        self,
        message: str,
        conversation_id: str | None = None,
        user_id: str = "default",
        language: str = "en",
    ) -> dict:
        """High-level chat interface."""
        conversation_id = conversation_id or str(uuid.uuid4())

        msg = AgentMessage(
            id=str(uuid.uuid4()),
            type="chat",
            content=message,
            source="user",
            target="commander",
            metadata={
                "user_id": user_id,
                "conversation_id": conversation_id,
                "language": language,
            },
        )

        response = await self.process(msg)

        return {
            "response": response.content,
            "conversation_id": conversation_id,
            "intent": response.metadata.get("intent"),
            "confidence": response.metadata.get("confidence"),
            "routed_to": response.metadata.get("routed_to"),
        }

    def get_conversation(self, conversation_id: str) -> ConversationContext | None:
        return self.conversations.get(conversation_id)

    def clear_conversation(self, conversation_id: str) -> bool:
        if conversation_id in self.conversations:
            del self.conversations[conversation_id]
            return True
        return False

    def set_persona(self, persona: dict) -> None:
        self._persona.update(persona)

    def get_persona(self) -> dict:
        return self._persona.copy()

    def get_stats(self) -> dict:
        return {
            **super().get_stats(),
            "active_conversations": len(self.conversations),
            "persona": self._persona["name"],
        }


# =============================================================================
# FACTORY
# =============================================================================

def create_commander_agent(
    config: AgentConfig | None = None,
    **dependencies,
) -> CommanderAgent:
    """Factory function to create Commander Agent."""
    if config is None:
        config = AgentConfig(
            name="commander",
            model="llama3.3:latest",
            temperature=0.7,
            max_tokens=2048,
        )
    return CommanderAgent(config, **dependencies)


__all__ = [
    "CommanderAgent",
    "IntentClassifier",
    "Intent",
    "IntentCategory",
    "ConversationContext",
    "create_commander_agent",
]