# ADR 004: Multi-Agent Supervision with LangGraph-style Orchestration

## Status
Accepted

## Context
Complex tasks require multiple specialized agents (researcher, coder, reviewer, tester) working together. Need orchestration with shared state, checkpointing, and human-in-the-loop.

## Decision
Implement a supervisor agent with LangGraph-inspired patterns:
- Process types: sequential, parallel, hierarchical, consensus, ReAct
- Shared `GraphState` with checkpointing (in-memory, Redis, file)
- Human-in-the-loop for approvals and input
- Agent teams with role-based collaboration

## Consequences
- **Positive**: Flexible orchestration, state persistence, human oversight, reusable patterns
- **Negative**: Complexity in state management, checkpoint serialization, debugging distributed workflows

## Process Types
1. **Sequential**: Agents run in order with dependency resolution
2. **Parallel**: Independent agents run concurrently with max parallelism
3. **Hierarchical**: Leader delegates to sub-supervisors
4. **Consensus**: Agents vote on decisions
5. **ReAct**: Reasoning + Acting loop with observation

## Implementation
- `backend/agents/supervisor.py` - Supervisor agent
- `backend/agents/team.py` - Agent teams
- `backend/core/graph_state.py` - Checkpointed state
- `backend/core/human_in_loop.py` - Interrupt/approval system