#!/usr/bin/env python3
"""
JARVIS OMEGA - Fast Unified CLI (OpenJarvis-style instant workflow)
=====================================================================
Usage:
  py -3 jarvis.py chat "Hello"
  py -3 jarvis.py chat
  py -3 jarvis.py init --preset morning-digest
  py -3 jarvis.py schedule list
  py -3 jarvis.py schedule run morning_digest
  py -3 jarvis.py skills
  py -3 jarvis.py efficiency
  py -3 jarvis.py doctor
  py -3 jarvis.py gui
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


async def cmd_chat(prompt: str | None) -> int:
    from core.inference_providers import get_inference_manager
    from core.skills_and_traces import get_efficiency_tracker, get_skill_registry

    mgr = get_inference_manager()
    skills = get_skill_registry()
    tracker = get_efficiency_tracker()

    async def ask_once(text: str) -> None:
        started = time.perf_counter()
        active = mgr.get_active_provider()
        provider_id = active.id if active else mgr.active_provider_id
        model_id = active.default_model if active else "default"
        matched_skill = skills.match_skill(text)
        messages = []
        if matched_skill:
            messages.append({"role": "system", "content": f"Apply skill '{matched_skill['name']}': {matched_skill['instructions']}"})
        messages.append({"role": "user", "content": text})

        try:
            reply = await mgr.complete(messages)
            ms = (time.perf_counter() - started) * 1000.0
            tracker.record(
                kind="cli_chat",
                prompt=text,
                response=reply,
                provider=provider_id,
                model=model_id,
                latency_ms=ms,
                success=True,
                skill_used=matched_skill["id"] if matched_skill else None,
            )
            print(reply)
            print(f"\n[{provider_id} / {model_id} · {ms:.0f} ms]", file=sys.stderr)
        except Exception as exc:
            ms = (time.perf_counter() - started) * 1000.0
            tracker.record(
                kind="cli_chat",
                prompt=text,
                provider=provider_id,
                model=model_id,
                latency_ms=ms,
                success=False,
                error=str(exc),
            )
            print(f"Error: {exc}", file=sys.stderr)

    if prompt:
        await ask_once(prompt)
        return 0

    print("JARVIS OMEGA CLI Chat (type 'exit' or Ctrl+C to quit)")
    while True:
        try:
            line = input("\nYou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line or line.lower() in {"exit", "quit"}:
            break
        await ask_once(line)
    return 0


def cmd_init(preset: str, force: bool) -> int:
    from core.scheduler import SCHEDULE_PRESETS, get_scheduler
    from core.skills_and_traces import get_skill_registry

    sched = get_scheduler()
    reg = get_skill_registry()
    normalized = preset.replace("-", "_")

    if normalized in SCHEDULE_PRESETS:
        existing = sched.get_schedule(normalized)
        if existing and existing.get("enabled") and not force:
            print(f"Preset '{normalized}' already enabled (use --force to reset).")
            return 0
        updated = sched.upsert_schedule({"preset": normalized, "enabled": True})
        print(json.dumps({"initialized_schedule": updated}, indent=2))
        return 0

    skill = reg.get_skill(preset)
    if skill:
        print(json.dumps({"ready_skill": skill}, indent=2))
        return 0

    print(f"Unknown preset '{preset}'. Available schedules: {list(SCHEDULE_PRESETS.keys())}, skills: {[s['id'] for s in reg.list_skills()]}")
    return 1


def cmd_doctor() -> int:
    from core.inference_providers import get_inference_manager
    from core.skills_and_traces import get_efficiency_tracker, get_skill_registry

    checks: dict[str, str] = {}
    for pkg in ("fastapi", "uvicorn", "httpx", "psutil", "websockets", "edge_tts", "PIL"):
        spec = importlib.util.find_spec(pkg)
        checks[pkg] = "OK" if spec is not None else "MISSING"

    mgr = get_inference_manager()
    summary = get_efficiency_tracker().get_summary()
    skills = get_skill_registry().list_skills()
    report = {
        "python": sys.version.split()[0],
        "packages": checks,
        "active_provider": mgr.active_provider_id,
        "configured_providers": [p["id"] for p in mgr.list_providers(include_status=False)],
        "skills_count": len(skills),
        "efficiency": summary,
    }
    print(json.dumps(report, indent=2))
    return 0


def cmd_gui() -> int:
    print("Starting JARVIS OMEGA backend (127.0.0.1:8080) & frontend (http://localhost:5173)...")
    back = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8080"],
        cwd=str(BACKEND_DIR),
    )
    front = subprocess.Popen(
        ["npm", "run", "dev"],
        cwd=str(ROOT_DIR / "frontend"),
        shell=True,
    )
    try:
        back.wait()
        front.wait()
    except KeyboardInterrupt:
        back.terminate()
        front.terminate()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="jarvis", description="JARVIS OMEGA Fast CLI")
    sub = parser.add_subparsers(dest="command")

    p_chat = sub.add_parser("chat", help="One-shot or interactive terminal chat")
    p_chat.add_argument("prompt", nargs="*", help="Optional prompt text")

    p_init = sub.add_parser("init", help="Initialize a preset routine or skill")
    p_init.add_argument("--preset", required=True, help="Preset name (morning-digest, monitor-operative, code-assistant, etc.)")
    p_init.add_argument("--force", action="store_true", help="Force overwrite/enable preset")

    p_sched = sub.add_parser("schedule", help="Manage scheduled agent routines")
    p_sched.add_argument("action", choices=["list", "run"], help="list or run")
    p_sched.add_argument("target", nargs="?", help="Schedule ID for run")

    sub.add_parser("skills", help="List loaded skills")
    sub.add_parser("efficiency", help="Show trace efficiency metrics")
    sub.add_parser("doctor", help="Diagnose environment, packages, providers, and skills")
    sub.add_parser("gui", help="Launch FastAPI + Vite dev UI")

    args = parser.parse_args()
    if args.command == "chat" or args.command is None:
        text = " ".join(args.prompt).strip() if getattr(args, "prompt", None) else None
        return asyncio.run(cmd_chat(text or None))
    if args.command == "init":
        return cmd_init(args.preset, args.force)
    if args.command == "schedule":
        from core.scheduler import get_scheduler
        sched = get_scheduler()
        if args.action == "list":
            print(json.dumps(sched.list_schedules(), indent=2))
            return 0
        if args.action == "run" and args.target:
            res = asyncio.run(sched.run_now(args.target))
            print(json.dumps(res, indent=2))
            return 0
        print("Specify schedule ID to run.")
        return 1
    if args.command == "skills":
        from core.skills_and_traces import get_skill_registry
        print(json.dumps(get_skill_registry().list_skills(), indent=2))
        return 0
    if args.command == "efficiency":
        from core.skills_and_traces import get_efficiency_tracker
        print(json.dumps({"summary": get_efficiency_tracker().get_summary(), "recent": get_efficiency_tracker().list_traces(10)}, indent=2))
        return 0
    if args.command == "doctor":
        return cmd_doctor()
    if args.command == "gui":
        return cmd_gui()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
