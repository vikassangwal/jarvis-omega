"""Tests for OpenJarvis-inspired scheduler, skills, trace efficiency tracker, and CLI."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.scheduler import AgentScheduler
from core.skills_and_traces import SkillRegistry, TraceEfficiencyTracker


class TestOpenJarvisFeatures(unittest.TestCase):
    def test_scheduler_presets_run_and_persist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "schedules.json"
            notifs: list[dict] = []

            async def notify(payload: dict) -> None:
                notifs.append(payload)

            sched = AgentScheduler(
                storage_path=path,
                metrics_collector=lambda: {"cpu_percent": 12.5, "memory_percent": 45.0, "disk_percent": 60.0},
                notifier=notify,
            )
            presets = sched.list_presets()
            self.assertGreaterEqual(len(presets), 3)

            res = asyncio.run(sched.run_now("monitor_operative"))
            self.assertEqual(res["run_count"], 1)
            self.assertIn("CPU 12.5%", res["last_output"])
            self.assertEqual(len(notifs), 1)

            reloaded = AgentScheduler(storage_path=path)
            self.assertEqual(reloaded.get_schedule("monitor_operative")["run_count"], 1)

    def test_skills_registry_and_trace_efficiency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skills_dir = Path(tmp) / "skills"
            (skills_dir / "deploy-check").mkdir(parents=True)
            (skills_dir / "deploy-check" / "SKILL.md").write_text(
                "---\nname: Deploy Check\ndescription: Verify release readiness\n---\nRun tests before tagging.\n",
                encoding="utf-8",
            )
            reg = SkillRegistry(skills_dir=skills_dir, custom_file=Path(tmp) / "custom.json")
            ids = {s["id"] for s in reg.list_skills()}
            self.assertIn("morning-digest", ids)
            self.assertIn("deploy-check", ids)

            matched = reg.match_skill("Please run morning digest now")
            self.assertIsNotNone(matched)
            self.assertEqual(matched["id"], "morning-digest")

            custom = reg.upsert_skill({
                "name": "API Helper",
                "triggers": ["api helper"],
                "instructions": "Check status codes.",
            })
            self.assertEqual(custom["source"], "custom")

            tracker = TraceEfficiencyTracker(storage_path=Path(tmp) / "traces.json")
            tracker.record(
                kind="chat",
                prompt="hello world",
                response="hello back to you friend",
                provider="test-prov",
                model="fast-model",
                latency_ms=250.0,
                success=True,
                skill_used="morning-digest",
            )
            summary = tracker.get_summary()
            self.assertEqual(summary["total_runs"], 1)
            self.assertEqual(summary["success_rate_pct"], 100.0)
            self.assertGreater(summary["avg_tokens_per_sec"], 0.0)

    def test_cli_doctor_and_skills_and_fastapi_routes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT_DIR / "jarvis.py"), "doctor"],
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
        doctor_data = json.loads(proc.stdout)
        self.assertIn("active_provider", doctor_data)
        self.assertGreaterEqual(doctor_data["skills_count"], 4)

        from fastapi.testclient import TestClient
        import main

        with TestClient(main.app) as client:
            api_key = main.get_settings().api_key
            tok_resp = client.post(
                "/api/v1/auth/token",
                json={"user_id": "tester", "role": "admin", "api_key": api_key},
            )
            self.assertEqual(tok_resp.status_code, 200)
            headers = {"Authorization": f"Bearer {tok_resp.json()['access_token']}"}

            r_sched = client.get("/api/v1/schedules", headers=headers)
            self.assertEqual(r_sched.status_code, 200)
            self.assertGreaterEqual(len(r_sched.json()["schedules"]), 3)

            r_run = client.post("/api/v1/schedules/monitor_operative/run", headers=headers)
            self.assertEqual(r_run.status_code, 200)
            self.assertIn("CPU", r_run.json()["schedule"]["last_output"])

            r_skills = client.get("/api/v1/skills", headers=headers)
            self.assertEqual(r_skills.status_code, 200)
            self.assertGreaterEqual(len(r_skills.json()["skills"]), 4)

            r_eff = client.get("/api/v1/efficiency", headers=headers)
            self.assertEqual(r_eff.status_code, 200)
            self.assertIn("summary", r_eff.json())


if __name__ == "__main__":
    unittest.main()
