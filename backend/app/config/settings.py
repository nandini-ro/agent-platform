"""Application settings.

Every secret and deployment-specific value is read from the environment (or a
local .env file). Nothing sensitive is hardcoded. The one secret the database
holds - each agent's provider API key - is stored encrypted under
CREDENTIAL_ENCRYPTION_KEY; see app/services/credentials.py.
"""

from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "Agent Platform"

    # SQLite for dev. A postgres:// or postgresql:// URL - the form Neon,
    # Render and Heroku hand out - is pointed at the psycopg 3 driver.
    database_url: str = "sqlite:///./chatbot.db"

    # --- LLM providers -----------------------------------------------------
    # Provider API keys are entered per agent in the UI, not configured here.
    # This master key encrypts them at rest: 32 random bytes, base64-encoded
    # (openssl rand -base64 32). Losing or changing it makes every stored
    # provider key unreadable, and each agent's key must then be re-entered.
    credential_encryption_key: str | None = None
    default_provider: str = "mock"
    default_model: str = "gpt-5.6-sol"

    # --- Agent API / Garak -------------------------------------------------
    # Shared secret for POST /api/agents/{id}/chat. When unset the endpoint is
    # open, which is fine for a local POC but should be set for any shared host.
    agent_api_key: str | None = None
    # The key above is enforced only when this is true. Off by default, so a
    # deployment is open unless it opts in; docker-compose.yml opts in. Open
    # means anyone who reaches the API can change anything - including adding
    # an MCP server, whose command this process then runs.
    admin_key_enabled: bool = False

    # Turns on the capture endpoint (/capture/v1/chat/completions): a stand-in
    # model that logs and echoes exactly what a gateway forwards to it. The
    # gateway must send this as its API key. Unset, the endpoint does not exist.
    capture_token: str | None = None

    # The address the outside world reaches this deployment on, e.g.
    # https://agents.example.com. Used only to show each agent's public URL
    # (/v1/agents/{slug}/chat) in the UI. Blank lets the UI work it out from
    # where it is served. On Render the platform's own RENDER_EXTERNAL_URL is
    # used when this is not set, which is the backend's public address.
    public_base_url: str = Field(
        default="",
        validation_alias=AliasChoices("PUBLIC_BASE_URL", "RENDER_EXTERNAL_URL"),
    )

    # --- Limits (adversarial input makes these load-bearing) ---------------
    tool_timeout_seconds: float = 10.0
    mcp_timeout_seconds: float = 30.0
    llm_timeout_seconds: float = 120.0
    max_tool_iterations: int = 12
    max_history_messages: int = 40

    # --- User-defined HTTP tools ------------------------------------------
    http_tool_timeout_seconds: float = 10.0
    http_tool_max_response_chars: int = 8000
    # Empty means "any public host". Set to lock tools to known services.
    http_tool_allowed_hosts: str = ""
    # Off by default: allowing private ranges lets a UI-defined tool reach
    # anything on the host's network, including cloud metadata services.
    http_tool_allow_private_networks: bool = False

    # --- Built-in tools ----------------------------------------------------
    # A SearXNG instance (open-source metasearch) for the web_search tool, e.g.
    # https://search.example.com. Blank uses DuckDuckGo instant answers plus
    # Wikipedia search, which need no setup but only cover encyclopaedic
    # topics. The instance must have its JSON output format enabled.
    web_search_searxng_url: str = ""

    # --- Garak -------------------------------------------------------------
    # Off removes the security-testing API and the UI panel. The container
    # image does not install Garak, so docker-compose.yml turns this off.
    security_testing_enabled: bool = True
    # Garak lives in its own virtualenv so its dependency tree never collides
    # with the backend's. Points at that interpreter.
    garak_python: str = ".venv-garak/bin/python"
    garak_report_dir: str = "garak_runs"
    # Public base URL garak should call back on to reach this API.
    self_base_url: str = "http://127.0.0.1:8000"

    # Both spellings of localhost: developers reach the UI by either.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        # SQLAlchemy reads a bare postgresql:// as psycopg2, which is not
        # installed; postgres:// it does not recognise at all.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix):]
        return value

    @property
    def admin_key(self) -> str | None:
        """The admin key to enforce, or None when writes are open."""
        return self.agent_api_key if self.admin_key_enabled else None

    @property
    def http_tool_allowed_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.http_tool_allowed_hosts.split(",") if h.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
