"""A scripted chat model for tests: returns prepared AIMessages in order (no network, no key).

It stands in for the LLM so the GRAPH (memory, tool loop, feedback loops, gate) is tested exactly.
It proves nothing about how well Gemini chooses tools: that needs a real run.
"""
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class ScriptedChatModel(BaseChatModel):
    script: list
    position: int = 0
    seen: list = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        if self.position >= len(self.script):
            raise AssertionError("script exhausted: the agent made more model calls than scripted")
        msg = self.script[self.position]
        self.position += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])


def call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}])


def say(text: str) -> AIMessage:
    return AIMessage(content=text)
