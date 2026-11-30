"""
JARVIS-OMEGA Main Entry Point
=============================
Initializes and runs the JARVIS-OMEGA agent system.
"""

import asyncio
import uuid
import signal
import sys
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.config import settings, get_llm_config, get_sandbox_config
from backend.llm import get_llm_client, close_all_clients
from backend.tools import register_builtin_tools, get_tool_registry, register_github_tools, register_code_memory_tools, register_ast_tools, register_dependency_graph_tools
from backend.sandbox import get_sandbox, close_sandbox
from backend.agents import OrchestratorAgent, AgentContext
from backend.agents.base_agent import AgentConfig
from backend.memory import get_code_memory, initialize_code_memory


# Global instances
orchestrator: Optional[OrchestratorAgent] = None
active_connections: dict[str, WebSocket] = {}


class TaskRequest(BaseModel):
    """Task request model"""
    task: str
    user_id: str = "default"
    session_id: Optional[str] = None
    context: dict = {}


class TaskResponse(BaseModel):
    """Task response model"""
    task_id: str
    success: bool
    output: str
    error: Optional[str] = None
    duration_ms: float
    iterations: int


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager"""
    global orchestrator

    # Startup
    print("🚀 Starting JARVIS-OMEGA...")

    # Register builtin tools
    register_builtin_tools()
    print("✅ Builtin tools registered")

    # Register GitHub tools
    register_github_tools()
    print("✅ GitHub tools registered")

    # Register AST analysis tools
    register_ast_tools()
    print("✅ AST analysis tools registered")

    # Register dependency graph tools
    register_dependency_graph_tools()
    print("✅ Dependency graph tools registered")

    # Initialize LLM client
    llm_config = get_llm_config()
    llm_client = get_llm_client(
        provider=llm_config.default_provider,
        model=llm_config.default_model,
    )
    print(f"✅ LLM client initialized: {llm_config.default_provider}:{llm_config.default_model}")

    # Initialize sandbox
    sandbox_config = get_sandbox_config()
    sandbox = get_sandbox(sandbox_config)
    health = await sandbox.health_check()
    print(f"✅ Sandbox initialized: {sandbox_config.type.value} (healthy: {health})")

    # Initialize code memory
    code_memory = await initialize_code_memory()
    print("✅ Code memory initialized")

    # Register code memory tools
    register_code_memory_tools(code_memory)
    print("✅ Code memory tools registered")

    # Initialize orchestrator
    orchestrator = OrchestratorAgent()
    print("✅ Orchestrator initialized")

    print("🎯 JARVIS-OMEGA ready!")

    yield

    # Shutdown
    print("🛑 Shutting down JARVIS-OMEGA...")
    await close_all_clients()
    await close_sandbox()
    print("✅ Shutdown complete")


app = FastAPI(
    title="JARVIS-OMEGA",
    description="Autonomous AI Agent System",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "JARVIS-OMEGA",
        "version": "1.0.0",
    }


@app.get("/status")
async def status():
    """System status"""
    return {
        "orchestrator": orchestrator.get_status() if orchestrator else None,
        "tools": len(get_tool_registry()._tools),
        "active_connections": len(active_connections),
    }


@app.post("/task", response_model=TaskResponse)
async def execute_task(request: TaskRequest):
    """Execute a task"""
    if not orchestrator:
        return TaskResponse(
            task_id="",
            success=False,
            output="",
            error="Orchestrator not initialized",
            duration_ms=0,
            iterations=0,
        )

    task_id = str(uuid.uuid4())[:8]
    session_id = request.session_id or str(uuid.uuid4())[:8]

    context = AgentContext(
        task_id=task_id,
        user_id=request.user_id,
        session_id=session_id,
        variables=request.context,
    )

    try:
        result = await orchestrator.execute(request.task, context)

        return TaskResponse(
            task_id=task_id,
            success=result.success,
            output=str(result.output) if result.output else "",
            error=result.error,
            duration_ms=result.duration_ms,
            iterations=result.iterations,
        )
    except Exception as e:
        return TaskResponse(
            task_id=task_id,
            success=False,
            output="",
            error=str(e),
            duration_ms=0,
            iterations=0,
        )


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    """WebSocket endpoint for real-time communication"""
    await websocket.accept()
    active_connections[session_id] = websocket

    try:
        while True:
            data = await websocket.receive_json()

            if data.get("type") == "task":
                task_id = str(uuid.uuid4())[:8]
                context = AgentContext(
                    task_id=task_id,
                    user_id=data.get("user_id", "default"),
                    session_id=session_id,
                    variables=data.get("context", {}),
                )

                # Send acknowledgment
                await websocket.send_json({
                    "type": "task_started",
                    "task_id": task_id,
                })

                # Execute task
                result = await orchestrator.execute(data["task"], context)

                # Send result
                await websocket.send_json({
                    "type": "task_completed",
                    "task_id": task_id,
                    "success": result.success,
                    "output": str(result.output) if result.output else "",
                    "error": result.error,
                    "duration_ms": result.duration_ms,
                    "iterations": result.iterations,
                })

    except WebSocketDisconnect:
        pass
    except Exception as e:
        await websocket.send_json({
            "type": "error",
            "error": str(e),
        })
    finally:
        active_connections.pop(session_id, None)


async def run_cli():
    """Run CLI interactive mode"""
    print("\n🤖 JARVIS-OMEGA CLI")
    print("Type 'exit' to quit, 'help' for commands\n")

    session_id = str(uuid.uuid4())[:8]
    context = AgentContext(
        task_id="",
        user_id="cli",
        session_id=session_id,
    )

    while True:
        try:
            task = input("🎯 Task> ").strip()

            if not task:
                continue

            if task.lower() in ("exit", "quit", "q"):
                break

            if task.lower() == "help":
                print("""
Commands:
  help     - Show this help
  exit     - Exit CLI
  status   - Show system status
  agents   - List available agents
  tools    - List available tools
                """)
                continue

            if task.lower() == "status":
                print(f"Orchestrator: {orchestrator.get_status() if orchestrator else 'Not initialized'}")
                print(f"Tools: {len(get_tool_registry()._tools)}")
                continue

            if task.lower() == "agents":
                print("Available agents:")
                print("  - orchestrator (main coordinator)")
                print("  - executor (code/system execution)")
                print("  - researcher (web research)")
                print("  - creative (content/code generation)")
                print("  - guardian (security analysis)")
                print("  - planner (task planning)")
                print("  - toolsmith (tool creation)")
                continue

            if task.lower() == "tools":
                registry = get_tool_registry()
                print(f"Available tools ({len(registry._tools)}):")
                for name in sorted(registry._tools.keys()):
                    print(f"  - {name}")
                continue

            # Execute task
            context.task_id = str(uuid.uuid4())[:8]
            result = await orchestrator.execute(task, context)

            if result.success:
                print(f"\n✅ Result ({result.duration_ms:.0f}ms, {result.iterations} iterations):")
                print(result.output)
            else:
                print(f"\n❌ Error: {result.error}")

            print()

        except KeyboardInterrupt:
            break
        except EOFError:
            break
        except Exception as e:
            print(f"Error: {e}")

    print("\n👋 Goodbye!")


def main():
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description="JARVIS-OMEGA Autonomous AI Agent")
    parser.add_argument("--cli", action="store_true", help="Run in CLI mode")
    parser.add_argument("--host", default=settings.api_host, help="API host")
    parser.add_argument("--port", type=int, default=settings.api_port, help="API port")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload")

    args = parser.parse_args()

    if args.cli:
        # Initialize for CLI
        asyncio.run(initialize_for_cli())
        asyncio.run(run_cli())
    else:
        # Run API server
        import uvicorn
        uvicorn.run(
            "backend.main:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
        )


async def initialize_for_cli():
    """Initialize components for CLI mode"""
    global orchestrator

    register_builtin_tools()
    register_github_tools()
    register_ast_tools()
    register_dependency_graph_tools()

    llm_config = get_llm_config()
    get_llm_client(provider=llm_config.default_provider, model=llm_config.default_model)

    sandbox_config = get_sandbox_config()
    get_sandbox(sandbox_config)

    # Initialize code memory
    code_memory = await initialize_code_memory()

    # Register code memory tools
    register_code_memory_tools(code_memory)

    orchestrator = OrchestratorAgent()
    print("✅ JARVIS-OMEGA initialized for CLI")


if __name__ == "__main__":
    main()