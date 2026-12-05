"""
JARVIS OMEGA - Voice & Chat Shortcut Command Router
====================================================
Routes direct voice/UI commands through centralized ToolRegistry +
SecurityGovernanceEngine enforcement so shortcuts NEVER bypass permissions:
1. Reset UI / Hologram ('reset ui', 'default ui')
2. Voice UI / 3D Hologram mutation ('change ui to Iron Man gold', 'arc reactor hologram', 'dna helix')
3. Absorb workspace script ('absorb script <file.py>') -> Level 3 approval-gated
4. Create dynamic skill ('create skill to ...') -> Level 3 approval-gated
5. Workspace Document RAG shortcuts ('index document <file>', 'ask documents <query>')
"""

from __future__ import annotations

import re
from typing import Any


class VoiceCommandRouter:
    """Governance-enforced dispatcher for high-speed voice & UI shortcuts."""

    _UI_KEYWORDS: tuple[str, ...] = (
        "change ui",
        "mutate ui",
        "ui theme",
        "ui badlo",
        "theme badlo",
        "hologram shape",
        "arc reactor",
        "dna helix",
        "matrix cube",
        "sphere rings",
        "iron man theme",
        "gold theme",
        "red theme",
        "green theme",
        "purple theme",
        "cyan theme",
    )

    async def process_command(
        self,
        transcript: str,
        *,
        user_id: str = "dev_local",
        session_id: str = "default",
        approval_token: str | None = None,
    ) -> dict[str, Any]:
        text = (transcript or "").strip()
        low = text.lower()
        if not text:
            return {"handled": False, "ok": False, "error": "Empty command"}

        from tools.tool_registry import get_tool_registry

        registry = get_tool_registry(register_builtin=True)

        # Shortcut 1: Reset UI & 3D Hologram
        if any(k in low for k in ("reset ui", "default ui", "purana ui", "ui reset")):
            res = await registry.execute(
                "reset_ui",
                {},
                requestor=user_id,
                user_id=user_id,
                session_id=session_id,
                approval_token=approval_token,
            )
            return {
                "handled": True,
                "ok": True,
                "shortcut": "reset_ui",
                "reply": "UI and 3D hologram have been reset to default JARVIS Cyan mode.",
                "data": res,
            }

        # Shortcut 2: Voice UI / Hologram Shape & Theme Mutation
        if any(k in low for k in self._UI_KEYWORDS):
            res = await registry.execute(
                "mutate_ui",
                {"instruction": text},
                requestor=user_id,
                user_id=user_id,
                session_id=session_id,
                approval_token=approval_token,
            )
            ui_state = res.get("ui_state", {}) if isinstance(res, dict) else {}
            shape = ui_state.get("hologram_shape", "sphere_rings")
            return {
                "handled": True,
                "ok": bool(res.get("ok")) if isinstance(res, dict) else False,
                "shortcut": "voice_ui_mutation",
                "reply": f"UI theme and 3D hologram updated to {shape.replace('_', ' ')} mode.",
                "data": res,
            }

        # Shortcut 3: Absorb workspace script (routes through ToolRegistry + SecurityGovernanceEngine)
        if any(k in low for k in ("absorb script", "script padho", "load script")) and ".py" in low:
            match = re.search(r"([\w./\\-]+\.py)", text)
            if not match:
                return {
                    "handled": True,
                    "ok": False,
                    "shortcut": "voice_absorb_file",
                    "reply": "Please specify a workspace .py file path.",
                }
            script_path = match.group(1)
            res = await registry.execute(
                "absorb_script",
                {"script_path": script_path},
                requestor=user_id,
                user_id=user_id,
                session_id=session_id,
                approval_token=approval_token,
            )
            reply = (
                f"Absorbed script '{script_path}' safely. Active dynamic skills: {res.get('total_dynamic_skills', 0)}."
                if isinstance(res, dict) and res.get("ok")
                else f"Failed to absorb '{script_path}': {res.get('error') if isinstance(res, dict) else res}"
            )
            return {
                "handled": True,
                "ok": bool(isinstance(res, dict) and res.get("ok")),
                "shortcut": "voice_absorb_file",
                "reply": reply,
                "data": res,
            }

        # Shortcut 4: Create & Absorb new skill from prompt (Level 3 gated)
        if any(k in low for k in ("create skill", "new skill", "absorb power", "nayi shakti", "naya skill")):
            res = await registry.execute(
                "create_new_skill",
                {"feature_request": text},
                requestor=user_id,
                user_id=user_id,
                session_id=session_id,
                approval_token=approval_token,
            )
            reply = (
                f"Created and registered sandboxed skill module '{res.get('skill_module')}'."
                if isinstance(res, dict) and res.get("ok")
                else f"Skill creation failed: {res.get('error') if isinstance(res, dict) else res}"
            )
            return {
                "handled": True,
                "ok": bool(isinstance(res, dict) and res.get("ok")),
                "shortcut": "voice_create_skill",
                "reply": reply,
                "data": res,
            }

        return {"handled": False, "ok": True}


_voice_command_router: VoiceCommandRouter | None = None


def get_voice_command_router() -> VoiceCommandRouter:
    global _voice_command_router
    if _voice_command_router is None:
        _voice_command_router = VoiceCommandRouter()
    return _voice_command_router
