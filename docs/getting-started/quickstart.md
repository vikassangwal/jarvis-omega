# Quick Start

## 1. Start the Agent

```bash
# Terminal 1: Start backend
python -m backend.main

# Terminal 2: Start VS Code with extension
code .
```

## 2. First Voice Command

In VS Code, press `Ctrl+Shift+P` → "JARVIS: Start Voice" or click the microphone icon in the sidebar.

Say: **"Hey Jarvis, create a simple FastAPI hello world endpoint"**

You'll see:
1. Agent creates `main.py` with FastAPI app
2. Adds `/health` and `/hello` endpoints
3. Creates `test_main.py` with pytest tests
4. Runs tests → all pass
5. Shows diff for review

## 3. First Text Command

In the JARVIS sidebar chat, type:

```
Create a Python CLI tool that converts JSON to CSV with arguments for input/output files
```

The agent will:
- Create `json2csv.py` with `argparse`, `json`, `csv` modules
- Handle nested JSON flattening
- Add comprehensive tests
- Show file diff before saving

## 4. GitHub Integration

```bash
# In chat or voice:
"Go to my repo vikassangwal/jarvis-omega, create issue for adding rate limiting, then implement it and create PR"
```

The agent will:
1. Create GitHub issue with description
2. Create branch `feature/rate-limiting`
3. Implement rate limiting middleware
4. Add tests
5. Commit, push, create PR
6. Link PR to issue

## 5. Browser Automation

```
"Go to github.com, search for 'fastapi', click first result, get the star count"
```

The agent will:
1. Launch Playwright browser
2. Navigate to GitHub
3. Search and click
4. Extract star count via visual grounding
5. Return result

## 6. Code Search

```
"Where is the payment processing logic? Show me Stripe webhook handling"
```

The agent will:
1. Query ChromaDB with CodeBERT embeddings
2. Return relevant functions with file paths
3. Show dependency graph
4. Explain the flow

## 7. Self-Correction Demo

Create a broken file:
```python
# broken.py
def divide(a, b):
    return a / b  # No zero check

print(divide(10, 0))
```

Run:
```
"Fix the bug in broken.py and add tests"
```

The agent will:
1. Run → ZeroDivisionError
2. Analyze error → missing zero check
3. Fix: add `if b == 0: raise ValueError`
4. Add test for zero division
5. Re-run → all tests pass

## 8. Multi-Agent Task

```
"Build a complete user authentication system with registration, login, JWT tokens, password reset, and OAuth2 (Google/GitHub). Use the development team."
```

The supervisor will:
1. Decompose into tasks
2. Assign to researcher, 3 coders, reviewer, tester, documenter
3. Execute in parallel/hierarchical
4. Aggregate results
5. Present complete PR

## Next Steps

- [Installation Guide](installation.md) — Detailed installation and prerequisites
- [API Reference](../API_REFERENCE.md) — Explore agents, tools, and configuration APIs
- [Benchmarks](../BENCHMARK.md) — View evaluation tasks and benchmark metrics