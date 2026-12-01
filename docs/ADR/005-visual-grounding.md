# ADR 005: Visual Grounding for Browser Automation

## Status
Accepted

## Context
Traditional browser automation relies on brittle CSS/XPath selectors. Visual grounding enables natural language commands like "click the blue submit button" by combining screenshot analysis with LLM vision.

## Decision
Implement a visual grounding pipeline:
1. Capture screenshot (full page or element)
2. Send to LLM with vision (GPT-4o, Claude 3.5 Sonnet, Gemini)
3. LLM returns element descriptions, bounding boxes, center coordinates
4. Map to browser automation coordinates
5. Execute click/type at coordinates

## Consequences
- **Positive**: Resilient to UI changes, natural language interface, works without selectors
- **Negative**: Latency (vision API call), cost (vision tokens), accuracy depends on model

## Architecture
- `backend/vision/grounding.py` - VisualGrounding class
- `backend/browser/vision.py` - Browser integration
- `backend/vision/models.py` - Shared models

## Fallback Strategy
- Heuristic DOM analysis when vision unavailable
- Cache recent analyses (5s TTL)
- Multi-model support for cost/quality tradeoff