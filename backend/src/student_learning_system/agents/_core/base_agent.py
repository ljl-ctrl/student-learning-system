"""Minimal shared types for agent implementations."""

from typing import Generic, TypeVar

ResultT = TypeVar("ResultT")


class BaseAgent(Generic[ResultT]):
    """Small common base for agents that expose a stable name."""

    name = ""

    def __repr__(self) -> str:
        return f"{type(self).__name__}(name={self.name!r})"
