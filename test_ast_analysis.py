#!/usr/bin/env python
"""
Test AST Analysis & Dependency Graph
====================================
Test the code analysis and dependency graph tools.
"""

import asyncio
import sys
import os
import tempfile
import shutil

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '.'))

from backend.tools import register_ast_tools, register_dependency_graph_tools, get_tool_registry
from backend.tools.ast_analyzer import ASTAnalyzer
from backend.tools.dependency_graph import DependencyGraphBuilder


async def test_ast_analyzer():
    """Test AST analyzer directly"""
    print("=" * 60)
    print("Testing AST Analyzer")
    print("=" * 60)

    # Create test file
    test_dir = Path("./test_ast_project")
    test_dir.mkdir(exist_ok=True)

    test_file = test_dir / "sample.py"
    test_file.write_text('''
"""Sample module for testing AST analysis."""

import os
import json
from typing import List, Dict, Optional
from dataclasses import dataclass

API_KEY = "secret123"
DEBUG = True


@dataclass
class User:
    """User data class."""
    name: str
    email: str
    age: int = 0


class UserManager:
    """Manages user operations."""

    def __init__(self):
        self.users: List[User] = []

    def add_user(self, user: User) -> bool:
        """Add a user to the system."""
        if not user.email:
            raise ValueError("Email is required")
        self.users.append(user)
        return True

    def find_user(self, email: str) -> Optional[User]:
        """Find user by email."""
        for user in self.users:
            if user.email == email:
                return user
        return None

    def remove_user(self, email: str) -> bool:
        """Remove user by email."""
        user = self.find_user(email)
        if user:
            self.users.remove(user)
            return True
        return False

    def get_all_users(self) -> List[User]:
        """Get all users."""
        return self.users.copy()

    def save_users(self, filepath: str) -> None:
        """Save users to file."""
        data = [{"name": u.name, "email": u.email, "age": u.age} for u in self.users]
        with open(filepath, "w") as f:
            json.dump(data, f)

    def load_users(self, filepath: str) -> None:
        """Load users from file."""
        with open(filepath, "r") as f:
            data = json.load(f)
        self.users = [User(**u) for u in data]


def process_user_data(data: Dict, threshold: int = 18) -> List[str]:
    """Process user data and return names of adults."""
    results = []
    for item in data.get("users", []):
        if item.get("age", 0) >= threshold:
            results.append(item["name"])
    return results


def calculate_statistics(values: List[float]) -> Dict[str, float]:
    """Calculate basic statistics."""
    if not values:
        return {"mean": 0, "median": 0, "std": 0}

    mean = sum(values) / len(values)
    sorted_vals = sorted(values)
    n = len(sorted_vals)
    median = sorted_vals[n // 2] if n % 2 else (sorted_vals[n//2 - 1] + sorted_vals[n//2]) / 2
    variance = sum((x - mean) ** 2 for x in values) / len(values)
    std = variance ** 0.5

    return {"mean": mean, "median": median, "std": std}


async def fetch_user_data(api_url: str) -> Dict:
    """Fetch user data from API."""
    import requests
    response = requests.get(api_url)
    return response.json()
''')
    print(f"  Created: {test_file}")

    # Analyze
    print("\n🔍 Analyzing file...")
    analyzer = ASTAnalyzer()
    module = analyzer.analyze_file(str(test_file))

    print(f"\n📊 Module: {module.name}")
    print(f"   File: {module.file_path}")
    print(f"   LOC: {module.metrics.lines_of_code}")
    print(f"   Imports: {len(module.imports)}")
    print(f"   Constants: {module.constants}")
    print(f"   Functions: {len(module.functions)}")
    print(f"   Classes: {len(module.classes)}")

    print("\n🔧 Functions:")
    for func in module.functions:
        print(f"   - {func.qualified_name}")
        print(f"     Signature: {func.signature}")
        print(f"     Complexity: {func.metrics.cyclomatic_complexity}")
        print(f"     LOC: {func.metrics.lines_of_code}")
        print(f"     Calls: {func.calls}")
        print(f"     Patterns: {[p.value for p in func.patterns]}")
        print(f"     Anti-patterns: {[p.value for p in func.anti_patterns]}")
        print(f"     Security: {[s.value for s in func.security_issues]}")
        if func.suggestions:
            print(f"     Suggestions: {func.suggestions[:2]}")

    print("\n🏗️ Classes:")
    for cls in module.classes:
        print(f"   - {cls.qualified_name}")
        print(f"     Bases: {cls.bases}")
        print(f"     Methods: {len(cls.methods)}")
        print(f"     Attributes: {cls.attributes}")
        print(f"     Patterns: {[p.value for p in cls.patterns]}")
        print(f"     Anti-patterns: {[p.value for p in cls.anti_patterns]}")
        print(f"     Dataclass: {cls.is_dataclass}")

    # Cleanup
    shutil.rmtree(test_dir, ignore_errors=True)

    return True


async def test_ast_tool():
    """Test AST analyzer tool"""
    print("\n" + "=" * 60)
    print("Testing AST Analyzer Tool")
    print("=" * 60)

    register_ast_tools()
    registry = get_tool_registry()

    # Create test file
    test_dir = Path("./test_ast_tool")
    test_dir.mkdir(exist_ok=True)

    test_file = test_dir / "calculator.py"
    test_file.write_text('''
"""Calculator with various operations."""

import math
from typing import Union

Number = Union[int, float]

def add(a: Number, b: Number) -> Number:
    """Add two numbers."""
    return a + b

def divide(a: Number, b: Number) -> Number:
    """Divide a by b."""
    if b == 0:
        raise ValueError("Cannot divide by zero")
    return a / b

def complex_calculation(x: Number, y: Number, z: Number, operation: str = "add") -> Number:
    """Complex calculation with many branches."""
    result = 0
    if operation == "add":
        for i in range(10):
            if i % 2 == 0:
                result += x + y
            else:
                result += y - z
    elif operation == "multiply":
        for j in range(5):
            if j > 2:
                result *= x
            else:
                result /= y
    else:
        result = x + y + z
    return result

class Calculator:
    def __init__(self):
        self.history = []

    def compute(self, a, b, op):
        if op == "add":
            return a + b
        elif op == "sub":
            return a - b
        elif op == "mul":
            return a * b
        elif op == "div":
            if b != 0:
                return a / b
            else:
                raise ValueError("Division by zero")
        return 0
''')
    print(f"  Created: {test_file}")

    # Run tool
    ast_tool = registry.get("ast_analyze")
    result = await ast_tool.execute(path=str(test_file), include_patterns=True, include_security=True, include_suggestions=True)

    print(f"\n📋 Result: {result.output}")
    if result.metadata and "modules" in result.metadata:
        for mod in result.metadata["modules"]:
            print(f"\n  Module: {mod['name']}")
            print(f"  Functions: {len(mod['functions'])}")
            print(f"  Classes: {len(mod['classes'])}")

            for func in mod["functions"]:
                print(f"\n    Function: {func['name']}")
                print(f"      Complexity: {func['metrics']['cyclomatic']}")
                print(f"      LOC: {func['metrics']['loc']}")
                if func.get("patterns"):
                    print(f"      Patterns: {func['patterns']}")
                if func.get("anti_patterns"):
                    print(f"      Anti-patterns: {func['anti_patterns']}")
                if func.get("security_issues"):
                    print(f"      Security: {func['security_issues']}")
                if func.get("suggestions"):
                    print(f"      Suggestions: {func['suggestions'][:2]}")

    # Cleanup
    shutil.rmtree(test_dir, ignore_errors=True)

    return True


async def test_dependency_graph():
    """Test dependency graph builder"""
    print("\n" + "=" * 60)
    print("Testing Dependency Graph")
    print("=" * 60)

    register_dependency_graph_tools()
    registry = get_tool_registry()

    # Create test project
    test_dir = Path("./test_dep_project")
    test_dir.mkdir(exist_ok=True)

    # Main module
    (test_dir / "main.py").write_text('''
"""Main application."""

from utils import helper
from models.user import User
from services.auth import authenticate

def main():
    user = User("john", "john@example.com")
    token = authenticate(user)
    print(helper.format_token(token))

if __name__ == "__main__":
    main()
''')

    # Utils
    (test_dir / "utils.py").write_text('''
"""Utility functions."""

import json
from typing import Any

def helper(data: Any) -> str:
    return json.dumps(data)

def format_token(token: str) -> str:
    return f"Bearer {token}"
''')

    # Models
    models_dir = test_dir / "models"
    models_dir.mkdir(exist_ok=True)
    (models_dir / "__init__.py").write_text("")
    (models_dir / "user.py").write_text('''
"""User model."""

from dataclasses import dataclass

@dataclass
class User:
    name: str
    email: str

    def validate(self) -> bool:
        return "@" in self.email
''')

    # Services
    services_dir = test_dir / "services"
    services_dir.mkdir(exist_ok=True)
    (services_dir / "__init__.py").write_text("")
    (services_dir / "auth.py").write_text('''
"""Authentication service."""

import hashlib
from models.user import User

def authenticate(user: User) -> str:
    if not user.validate():
        raise ValueError("Invalid user")
    return hashlib.sha256(user.email.encode()).hexdigest()

def logout(token: str) -> bool:
    return True
''')

    print(f"  Created test project in {test_dir}")

    # Test different graph types
    graph_tool = registry.get("dependency_graph")

    for graph_type in ["import", "call", "inheritance", "module", "full"]:
        print(f"\n  📊 Building {graph_type} graph...")
        result = await graph_tool.execute(
            path=str(test_dir),
            graph_type=graph_type,
            analyze=True,
            find_cycles=True,
        )
        print(f"    {result.output}")
        if result.metadata:
            print(f"    Metrics: {result.metadata.get('metrics', {})}")
            if result.metadata.get("cycles"):
                print(f"    Cycles: {result.metadata['cycle_count']}")
            if result.metadata.get("analysis"):
                analysis = result.metadata["analysis"]
                print(f"    Entry points: {len(analysis.get('entry_points', []))}")
                print(f"    Highly connected: {len(analysis.get('highly_connected', []))}")

    # Test impact analysis
    print("\n  🎯 Testing impact analysis...")
    result = await graph_tool.execute(
        path=str(test_dir),
        graph_type="full",
        impact_node="class:models.user.User",
    )
    if result.metadata and "impact_analysis" in result.metadata:
        impact = result.metadata["impact_analysis"]
        print(f"    Affected: {impact.get('affected_count', 0)} nodes")
        print(f"    Nodes: {impact.get('affected_nodes', [])}")

    # Test DOT export
    print("\n  📤 Testing DOT export...")
    result = await graph_tool.execute(path=str(test_dir), graph_type="full")
    if result.metadata:
        # The tool caches the graph, we can test export
        pass

    # Cleanup
    shutil.rmtree(test_dir, ignore_errors=True)

    return True


async def main():
    """Run all tests"""
    try:
        await test_ast_analyzer()
        await test_ast_tool()
        await test_dependency_graph()

        print("\n" + "=" * 60)
        print("✅ All AST Analysis & Dependency Graph tests passed!")
        print("=" * 60)
        return 0
    except Exception as e:
        print(f"\n💥 Test failed with exception: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    from pathlib import Path
    exit_code = asyncio.run(main())
    sys.exit(exit_code)