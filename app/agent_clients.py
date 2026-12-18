import asyncio
import os
import time
from typing import Any

import httpx2
from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import AgentState
from azure.core.credentials import TokenCredential
from azure.core.exceptions import AzureError, ClientAuthenticationError, HttpResponseError
from fastapi.concurrency import run_in_threadpool
from openai import APIStatusError, APITimeoutError, OpenAIError

from .diy_agents import DIY_STEPS, DiyAgentUnavailableError, DiyStep

AGENT_TIMEOUT_SECONDS = 240


class LocalAgentClient:
    def __init__(self) -> None:
        self.host = os.getenv("DIY_AGENT_HOST", "http://127.0.0.1").rstrip("/")

    async def running_steps(self) -> set[str]:
        async with httpx2.AsyncClient(timeout=1.5) as client:
            async def ready(step: DiyStep) -> bool:
                try:
                    response = await client.get(f"{self.host}:{step.port}/readiness")
                except httpx2.HTTPError:
                    return False
                return response.status_code == 200

            running = await asyncio.gather(*(ready(step) for step in DIY_STEPS))
        return {step.name for step, up in zip(DIY_STEPS, running) if up}

    async def invoke(self, step: DiyStep, question: str) -> dict[str, Any]:
        async with httpx2.AsyncClient(timeout=AGENT_TIMEOUT_SECONDS) as client:
            try:
                response = await client.post(f"{self.host}:{step.port}/responses", json={"input": question})
            except httpx2.ConnectError as error:
                raise DiyAgentUnavailableError(step) from error
        response.raise_for_status()
        return response.json()


class FoundryAgentError(Exception):
    def __init__(self, target: str, error: AzureError | OpenAIError) -> None:
        status = error.status_code if isinstance(error, (APIStatusError, HttpResponseError)) else None
        if isinstance(error, ClientAuthenticationError) or status in (401, 403):
            detail = "Check the portal identity and its Foundry project permissions."
        elif status == 404:
            detail = "Check the project endpoint and active agent deployment."
        elif isinstance(error, APITimeoutError):
            detail = "The agent took too long to answer."
        elif status == 429:
            detail = "Too many requests. Try again later."
        else:
            detail = "Check the Foundry project and agent logs."
        super().__init__(f"Foundry request failed for {target}. {detail}")


class FoundryAgentClient:
    def __init__(self, endpoint: str, credential: TokenCredential) -> None:
        self.project = AIProjectClient(endpoint=endpoint, credential=credential, allow_preview=True)
        self._running: set[str] = set()
        self._expires = 0.0
        self._lock = asyncio.Lock()

    def _active_agents(self) -> set[str]:
        return {
            agent.name
            for agent in self.project.agents.list(kind="hosted", limit=100)
            if agent.state == AgentState.ENABLED and agent.versions.latest.get("status") == "active"
        }

    async def running_steps(self) -> set[str]:
        async with self._lock:
            if time.monotonic() >= self._expires:
                try:
                    self._running = await run_in_threadpool(self._active_agents)
                except AzureError as error:
                    raise FoundryAgentError("agent status", error) from error
                self._expires = time.monotonic() + 60
            return self._running

    def _invoke(self, name: str, question: str) -> dict[str, Any]:
        with self.project.get_openai_client(
            agent_name=name, timeout=AGENT_TIMEOUT_SECONDS, max_retries=0
        ) as client:
            return client.responses.create(input=question).model_dump()

    async def invoke(self, step: DiyStep, question: str) -> dict[str, Any]:
        try:
            return await run_in_threadpool(self._invoke, step.name, question)
        except (AzureError, OpenAIError) as error:
            self._expires = 0.0
            raise FoundryAgentError(step.name, error) from error


AgentClient = LocalAgentClient | FoundryAgentClient
