import os
from dataclasses import dataclass
from typing import Literal

from dotenv_azd import load_azd_env


def is_running_in_production() -> bool:
    return os.getenv("RUNNING_IN_PRODUCTION", "").lower() in {"1", "true", "yes"}


def load_local_environment() -> None:
    if not is_running_in_production():
        load_azd_env(quiet=True)


def resolve_agent_mode() -> Literal["local", "foundry"]:
    mode = os.getenv("DIY_AGENT_MODE", "auto").strip().lower()
    if mode == "auto":
        return "foundry" if is_running_in_production() else "local"
    if mode == "local" or mode == "foundry":
        return mode
    raise ValueError("DIY_AGENT_MODE must be auto, local or foundry.")


@dataclass(frozen=True)
class Settings:
    search_endpoint: str
    openai_endpoint: str
    embedding_deployment: str
    embedding_model: str
    chat_deployment: str
    chat_model: str
    managed_identity_client_id: str | None
    storage_account_name: str = ""
    content_understanding_deployment: str = "gpt-5.5"
    content_understanding_model: str = "gpt-5.5"
    agent_mode: Literal["local", "foundry"] = "local"
    project_endpoint: str = ""

    @classmethod
    def from_environment(cls) -> "Settings":
        load_local_environment()
        agent_mode = resolve_agent_mode()
        project_endpoint = os.getenv("AZURE_AI_PROJECT_ENDPOINT", "").strip().rstrip("/")
        if agent_mode == "foundry" and not project_endpoint.startswith("https://"):
            raise ValueError("Foundry mode requires an HTTPS AZURE_AI_PROJECT_ENDPOINT.")
        return cls(
            agent_mode=agent_mode,
            project_endpoint=project_endpoint,
            search_endpoint=os.environ["FOUNDRY_IQ_SEARCH_ENDPOINT"].rstrip("/"),
            openai_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/"),
            embedding_deployment=os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-large"),
            embedding_model=os.getenv("AZURE_OPENAI_EMBEDDING_MODEL", "text-embedding-3-large"),
            chat_deployment=os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "gpt-5.5"),
            chat_model=os.getenv("AZURE_OPENAI_CHAT_MODEL", "gpt-5.5"),
            managed_identity_client_id=os.getenv("AZURE_CLIENT_ID"),
            storage_account_name=os.environ["AZURE_STORAGE_ACCOUNT_NAME"],
            content_understanding_deployment=os.getenv(
                "AZURE_CONTENT_UNDERSTANDING_DEPLOYMENT", "gpt-5.5"
            ),
            content_understanding_model=os.getenv("AZURE_CONTENT_UNDERSTANDING_MODEL", "gpt-5.5"),
        )