"""Local repair chat: your documents in a folder, any OpenAI-compatible server on your own machine."""
from .assistant import Assistant
from .llm import LlmClient, LlmUnavailable
from .rag import DocIndex

__all__ = ["Assistant", "LlmClient", "LlmUnavailable", "DocIndex"]
