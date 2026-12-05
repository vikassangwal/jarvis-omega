"""
JARVIS OMEGA - Repo Auto-Doctor
==============================
Diagnostics scanner for backend Python syntax cleanliness, optional runtime
dependencies (RAG, CV/MediaPipe, Playwright, PyAutoGUI), and permission-gated
hardware checks.
"""

from __future__ import annotations

import ast
import importlib
import os
import sys
from pathlib import Path
from typing import Any


class RepoAutoDoctor:
    def __init__(self, repo_root: str | Path | None = None) -> None:
        self.repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[2]

    def check_dependencies(self) -> dict[str, bool]:
        packages = [
            "fastapi",
            "uvicorn",
            "cryptography",
            "pydantic",
            "numpy",
            "cv2",
            "mediapipe",
            "pyautogui",
            "playwright",
            "pyttsx3",
            "openpyxl",
            "pypdf",
            "docx",
        ]
        report: dict[str, bool] = {}
        for mod in packages:
            try:
                importlib.import_module(mod)
                report[mod] = True
            except Exception:
                report[mod] = False
        return report

    def audit_repo_python_files(self, max_files: int = 1000) -> dict[str, Any]:
        ignore = {".git", "__pycache__", "node_modules", ".venv", "venv", "target", "dist"}
        errors: list[dict[str, Any]] = []
        total = 0
        for root, dirs, fns in os.walk(self.repo_root):
            dirs[:] = [d for d in dirs if d not in ignore]
            for fn in fns:
                if fn.endswith(".py"):
                    total += 1
                    fp = Path(root) / fn
                    try:
                        ast.parse(fp.read_text(encoding="utf-8", errors="ignore"), filename=str(fp))
                    except SyntaxError as se:
                        errors.append({"file": str(fp), "line": se.lineno, "msg": se.msg})
                    if total >= max_files:
                        break
            if total >= max_files:
                break
        return {"python": sys.version, "scanned": total, "syntax_errors": errors}

    def run_full_diagnostic(self) -> dict[str, Any]:
        return {
            "code_audit": self.audit_repo_python_files(),
            "dependencies": self.check_dependencies(),
        }
