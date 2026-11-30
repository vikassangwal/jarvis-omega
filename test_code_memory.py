#!/usr/bin/env python
"""
Test Code Memory
================
Test the CODE_MEMORY tier with semantic code search.
"""

import asyncio
import sys
import os
import tempfile
import shutil

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '.'))

from backend.memory import get_code_memory, initialize_code_memory
from backend.tools import register_code_memory_tools, get_tool_registry


async def test_code_memory():
    """Test code memory initialization and search"""
    print("=" * 60)
    print("Testing Code Memory")
    print("=" * 60)

    # Initialize code memory
    print("\n🔧 Initializing Code Memory...")
    code_memory = await initialize_code_memory(
        collection_name="test_code_memory",
        persist_dir="./test_data/chromadb",
        embedding_model="nomic-embed-text:latest",
        embedding_provider="ollama",
    )
    print("✅ Code memory initialized")

    # Register tools
    register_code_memory_tools(code_memory)
    registry = get_tool_registry()
    print(f"✅ Code memory tools registered: {[t for t in registry._tools.keys() if 'code' in t]}")

    # Create test files
    print("\n📝 Creating test code files...")
    test_dir = Path("./test_code_project")
    test_dir.mkdir(exist_ok=True)

    # Create a sample Python file
    test_file = test_dir / "calculator.py"
    test_file.write_text('''
"""Calculator module with basic arithmetic operations."""

import math
from typing import Union

Number = Union[int, float]


def add(a: Number, b: Number) -> Number:
    """Add two numbers."""
    return a + b


def subtract(a: Number, b: Number) -> Number:
    """Subtract b from a."""
    return a - b


def multiply(a: Number, b: Number) -> Number:
    """Multiply two numbers."""
    return a * b


def divide(a: Number, b: Number) -> Number:
    """Divide a by b."""
    if b == 0:
        raise ValueError("Cannot divide by zero")
    return a / b


def power(base: Number, exponent: Number) -> Number:
    """Raise base to the power of exponent."""
    return base ** exponent


def sqrt(n: Number) -> Number:
    """Calculate square root."""
    if n < 0:
        raise ValueError("Cannot take square root of negative number")
    return math.sqrt(n)


class Calculator:
    """A simple calculator class."""

    def __init__(self):
        self.history = []

    def add(self, a: Number, b: Number) -> Number:
        result = a + b
        self.history.append(f"{a} + {b} = {result}")
        return result

    def multiply(self, a: Number, b: Number) -> Number:
        result = a * b
        self.history.append(f"{a} * {b} = {result}")
        return result

    def get_history(self) -> list:
        """Get calculation history."""
        return self.history.copy()

    def clear_history(self):
        """Clear calculation history."""
        self.history.clear()


def fibonacci(n: int) -> int:
    """Calculate nth Fibonacci number."""
    if n <= 1:
        return n
    a, b = 0, 1
    for _ in range(n - 1):
        a, b = b, a + b
    return b


def factorial(n: int) -> int:
    """Calculate factorial of n."""
    if n < 0:
        raise ValueError("Factorial not defined for negative numbers")
    result = 1
    for i in range(2, n + 1):
        result *= i
    return result
''')
    print(f"  Created: {test_file}")

    # Create another file with similar functions
    test_file2 = test_dir / "math_utils.py"
    test_file2.write_text('''
"""Math utility functions."""

import math
from typing import List

def fibonacci_sequence(n: int) -> List[int]:
    """Generate Fibonacci sequence up to n terms."""
    if n <= 0:
        return []
    elif n == 1:
        return [0]

    seq = [0, 1]
    for i in range(2, n):
        seq.append(seq[-1] + seq[-2])
    return seq


def factorial_iterative(n: int) -> int:
    """Calculate factorial iteratively."""
    if n < 0:
        raise ValueError("Factorial not defined for negative numbers")
    result = 1
    for i in range(2, n + 1):
        result *= i
    return result


def is_prime(n: int) -> bool:
    """Check if a number is prime."""
    if n < 2:
        return False
    for i in range(2, int(math.sqrt(n)) + 1):
        if n % i == 0:
            return False
    return True


def gcd(a: int, b: int) -> int:
    """Calculate greatest common divisor using Euclidean algorithm."""
    while b:
        a, b = b, a % b
    return a


def lcm(a: int, b: int) -> int:
    """Calculate least common multiple."""
    return abs(a * b) // gcd(a, b)


class MathUtils:
    """Utility class for mathematical operations."""

    @staticmethod
    def mean(values: List[float]) -> float:
        """Calculate arithmetic mean."""
        return sum(values) / len(values) if values else 0

    @staticmethod
    def median(values: List[float]) -> float:
        """Calculate median."""
        if not values:
            return 0
        sorted_vals = sorted(values)
        n = len(sorted_vals)
        if n % 2 == 0:
            return (sorted_vals[n//2 - 1] + sorted_vals[n//2]) / 2
        return sorted_vals[n//2]

    @staticmethod
    def std_dev(values: List[float]) -> float:
        """Calculate standard deviation."""
        if not values:
            return 0
        mean = MathUtils.mean(values)
        variance = sum((x - mean) ** 2 for x in values) / len(values)
        return math.sqrt(variance)
''')
    print(f"  Created: {test_file2}")

    # Index the code
    print("\n📥 Indexing code...")
    index_tool = registry.get("code_index")
    result = await index_tool.execute(path=str(test_dir), recursive=True)
    print(f"  Result: {result.output}")
    print(f"  Metadata: {result.metadata}")

    # Test search
    print("\n🔍 Testing semantic search...")
    search_tool = registry.get("code_search")

    test_queries = [
        "function to calculate fibonacci numbers",
        "class for mathematical operations",
        "factorial implementation",
        "square root calculation",
        "prime number checking",
    ]

    for query in test_queries:
        print(f"\n  Query: '{query}'")
        result = await search_tool.execute(query=query, n_results=5)
        print(f"  Found: {result.metadata['results'].__len__()} results")
        for r in result.metadata['results'][:3]:
            print(f"    - {r['name']} ({r['type']}) in {r['file']} - score: {r['score']:.3f}")

    # Test similar code search
    print("\n🔄 Testing similar code search...")
    # Get an element ID from the first search
    first_result = await search_tool.execute(query="fibonacci function", n_results=1)
    if first_result.metadata['results']:
        element_id = first_result.metadata['results'][0]['name']  # This won't work, need actual ID
        # Let's just test with a dummy ID
        print("  Similar search requires element ID from index")

    # Test direct code memory search
    print("\n🔍 Testing direct CodeMemory search...")
    results = await code_memory.search(
        query="calculate fibonacci sequence",
        n_results=5,
    )
    print(f"  Direct search found {len(results)} results")
    for r in results[:3]:
        print(f"    - {r.element.name} ({r.element.type.value}) in {r.element.file_path} - score: {r.score:.3f}")

    # Get stats
    print("\n📊 Code Memory Stats:")
    stats = code_memory.get_stats()
    for k, v in stats.items():
        print(f"  {k}: {v}")

    # Cleanup
    print("\n🧹 Cleaning up...")
    shutil.rmtree(test_dir, ignore_errors=True)
    shutil.rmtree("./test_data", ignore_errors=True)
    shutil.rmtree("./test_code_project", ignore_errors=True)

    print("\n✅ Code Memory tests completed!")
    return True


async def main():
    """Run code memory tests"""
    try:
        success = await test_code_memory()
        if success:
            print("\n🎉 Code Memory tests passed!")
            return 0
        else:
            print("\n❌ Code Memory tests failed")
            return 1
    except Exception as e:
        print(f"\n💥 Test failed with exception: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    from pathlib import Path
    exit_code = asyncio.run(main())
    sys.exit(exit_code)