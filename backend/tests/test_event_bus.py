"""
JARVIS OMEGA - Event Bus Tests
===============================
Tests for the event bus system.
"""

import pytest
import asyncio
from backend.core.event_bus import EventBus, Event


@pytest.fixture
async def event_bus():
    """Create and start event bus for tests."""
    bus = EventBus(persist_events=False)
    await bus.start()
    yield bus
    await bus.stop()


@pytest.mark.asyncio
async def test_event_bus_publish_subscribe(event_bus):
    """Test basic publish/subscribe."""
    received = []

    def handler(event):
        received.append(event)

    event_bus.subscribe("test.event", handler)

    event = Event(event_type="test.event", source="test", payload={"data": "hello"})
    await event_bus.publish(event)

    await asyncio.sleep(0.1)  # Allow async processing

    assert len(received) == 1
    assert received[0].event_type == "test.event"
    assert received[0].payload["data"] == "hello"


@pytest.mark.asyncio
async def test_event_bus_wildcard_subscription(event_bus):
    """Test wildcard pattern matching."""
    received = []

    def handler(event):
        received.append(event)

    event_bus.subscribe("agent.*", handler)

    event1 = Event(event_type="agent.executor", source="test", payload={})
    event2 = Event(event_type="agent.researcher", source="test", payload={})
    event3 = Event(event_type="system.startup", source="test", payload={})

    await event_bus.publish(event1)
    await event_bus.publish(event2)
    await event_bus.publish(event3)

    await asyncio.sleep(0.1)

    assert len(received) == 2
    assert received[0].event_type == "agent.executor"
    assert received[1].event_type == "agent.researcher"


@pytest.mark.asyncio
async def test_event_bus_unsubscribe(event_bus):
    """Test unsubscribing."""
    received = []

    def handler(event):
        received.append(event)

    unsubscribe = event_bus.subscribe("test.event", handler)

    event = Event(event_type="test.event", source="test", payload={})
    await event_bus.publish(event)
    await asyncio.sleep(0.1)

    assert len(received) == 1

    unsubscribe()

    event2 = Event(event_type="test.event", source="test", payload={})
    await event_bus.publish(event2)
    await asyncio.sleep(0.1)

    assert len(received) == 1  # Should not receive second event


@pytest.mark.asyncio
async def test_event_bus_filter(event_bus):
    """Test event filtering."""
    received = []

    def handler(event):
        received.append(event)

    def filter_fn(event):
        return event.payload.get("important", False)

    event_bus.subscribe("test.event", handler, filter_fn)

    event1 = Event(event_type="test.event", source="test", payload={"important": True})
    event2 = Event(event_type="test.event", source="test", payload={"important": False})

    await event_bus.publish(event1)
    await event_bus.publish(event2)
    await asyncio.sleep(0.1)

    assert len(received) == 1
    assert received[0].payload["important"] is True


@pytest.mark.asyncio
async def test_event_history(event_bus):
    """Test event history retrieval."""
    event1 = Event(event_type="history.test", source="test", payload={"num": 1})
    event2 = Event(event_type="history.test", source="test", payload={"num": 2})

    await event_bus.publish(event1)
    await event_bus.publish(event2)
    await asyncio.sleep(0.1)

    history = event_bus.get_event_history(event_type="history.test", limit=10)
    assert len(history) == 2
    assert history[0].payload["num"] == 1
    assert history[1].payload["num"] == 2


@pytest.mark.asyncio
async def test_event_bus_stats(event_bus):
    """Test event bus statistics."""
    stats = event_bus.get_stats()
    assert "events_published" in stats
    assert "events_delivered" in stats
    assert "handler_errors" in stats


if __name__ == "__main__":
    pytest.main([__file__, "-v"])