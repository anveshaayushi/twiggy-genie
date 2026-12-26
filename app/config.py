"""All settings come from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://twiggy:twiggy@localhost:5432/twiggy"
    # Comma-separated public hostnames. Empty = no Host/Origin check (the bearer token is the protection).
    allowed_hosts: str = ""
    port: int = 8000

    # Business rules
    enforce_hours: bool = True  # opening hours apply to signed-up users, never to eval tokens
    travel_kmph: float = 20
    road_distance: bool = False  # ETA travel: straight line; true = by road, from data/road_km.json
    confirmation_ttl_minutes: int = 10
    sim_speed: float = 4  # order simulator: minutes of delivery that pass per real minute (1 = real time)
    high_value_limit: int = 2000
    token_ttl_days: int = 60
    eval_tokens_per_minute: int = 120
    login_tries_per_10_min: int = 10  # wrong passwords for one email

    # Genie's model: any OpenAI-compatible endpoint
    llm_api_key: str = ""
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_model: str = ""
    llm_fallback_model: str = "gemini-3.1-flash-lite"  # answers while llm_model is rate limited; "" turns it off
    llm_input_usd_per_m: float = 0.0
    llm_output_usd_per_m: float = 0.0
    chat_per_user_per_hour: int = 40  # caps on messages that reach the model
    chat_per_day: int = 500  # all accounts together
    mcp_url: str = ""  # where Genie finds the MCP server; default is this same process

    keep_awake: bool = True  # with render_external_url: request our own /healthz so a free service stays up
    render_external_url: str = ""  # set by Render itself; empty everywhere else

    # Suggestions use the weather when they can get it (Open-Meteo, no key)
    weather_enabled: bool = True
    weather_url: str = "https://api.open-meteo.com/v1/forecast"

    @field_validator("database_url")
    @classmethod
    def use_psycopg(cls, url: str) -> str:
        # Neon, Supabase and Render hand out "postgres://" URLs; SQLAlchemy needs the driver named.
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
