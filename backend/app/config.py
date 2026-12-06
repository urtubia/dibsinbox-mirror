"""Application configuration — everything comes from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"
    public_url: str = "http://localhost:8000"
    web_url: str = "http://localhost:5173"
    secret_key: str = "change-me"
    run_background_jobs: bool = True
    realtime_bus: Literal["postgres", "local"] = "postgres"

    database_url: str = "postgresql+asyncpg://dibs:dibs@localhost:5432/dibsinbox"
    database_echo: bool = False

    email_provider: Literal["local", "resend"] = "local"
    inbound_domain: str = "in.dibsinbox.localhost"
    # Sender for system mail (invites, magic links)
    system_from_email: str = "no-reply@dibsinbox.localhost"
    system_from_name: str = "DibsInbox"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    resend_api_key: str = ""
    resend_webhook_secret: str = ""

    s3_endpoint_url: str | None = "http://localhost:8333"
    s3_bucket: str = "dibsinbox"
    s3_access_key: str = "dibsdev"
    s3_secret_key: str = "dibsdevsecret"
    s3_region: str = "us-east-1"
    max_attachment_bytes: int = 25 * 1024 * 1024

    google_client_id: str = ""
    google_client_secret: str = ""

    # Who may sign up and create workspaces (docs/deploy/README.md#who-can-sign-up).
    # None = default for the environment: open in dev, restricted in production.
    signup_mode: Literal["open", "invite_only", "closed"] | None = None
    workspace_creation: Literal["anyone", "allowlisted", "admins"] | None = None
    instance_admin_emails: str = ""  # comma-separated
    signup_allowed_emails: str = ""  # comma-separated
    signup_allowed_domains: str = ""  # comma-separated, e.g. "example.com,partner.org"
    signin_limit_per_ip: int | None = None  # sign-in links per IP per 15 minutes; 0 = off
    signin_daily_email_cap: int | None = None  # sign-in + invitation emails per day; 0 = off
    turnstile_site_key: str = ""
    turnstile_secret_key: str = ""

    @model_validator(mode="after")
    def _check_production(self) -> "Settings":
        prod = self.app_env == "prod"
        if self.signup_mode is None:
            self.signup_mode = "invite_only" if prod else "open"
        if self.workspace_creation is None:
            self.workspace_creation = "admins" if prod else "anyone"
        if self.signin_limit_per_ip is None:
            self.signin_limit_per_ip = 10 if prod else 0
        if self.signin_daily_email_cap is None:
            self.signin_daily_email_cap = 50 if prod else 0
        if not prod:
            return self
        problems = []
        if self.secret_key in ("change-me", "dev-secret-change-me") or len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be a random string of at least 32 characters")
        if self.email_provider == "resend" and not self.resend_api_key:
            problems.append("RESEND_API_KEY is required when EMAIL_PROVIDER=resend")
        if problems:
            raise ValueError("Invalid production settings: " + "; ".join(problems))
        return self

    @property
    def is_dev(self) -> bool:
        return self.app_env in ("dev", "test")


@lru_cache
def get_settings() -> Settings:
    return Settings()
