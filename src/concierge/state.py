"""Graph state schema for the concierge agent."""

from __future__ import annotations

from langgraph.graph import MessagesState


class ConciergeState(MessagesState):
    """Conversation messages for the concierge agent loop."""
