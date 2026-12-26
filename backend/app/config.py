import re
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_env: Literal["development", "production"] = "development"
    port: int = Field(default=8000, ge=1, le=65535)
    public_host: str | None = None
    render_external_hostname: str | None = None
    web_dist: Path | None = None
    database_dsn: SecretStr | None = Field(
        default=None, validation_alias="DATABASE_URL"
    )
    pool_size: int = Field(default=5, ge=1, le=50)
    pool_overflow: int = Field(default=2, ge=0, le=20)
    db_connect_timeout: int = Field(default=10, ge=1, le=60)
    eval_requests_per_minute: int = Field(default=120, ge=1, le=1000)
    postgres_user: str | None = Field(default=None, min_length=1)
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=30, ge=1, le=1440)
    confirmation_seconds: int = Field(default=300, ge=1, le=1800)
    delivery_paise: int = Field(default=0, ge=0, le=1000000)
    transition_seconds: int = Field(default=60, ge=1, le=86400)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = Field(
        default="gemini-3.5-flash-lite", pattern=r"^[A-Za-z0-9._-]+$"
    )
    genie_mcp_url: str = ""
    genie_timeout: int = Field(default=60, ge=5, le=180)
    genie_max_calls: int = Field(default=12, ge=5, le=24)
    simulator_enabled: bool = False

    @field_validator("jwt_secret")
    @classmethod
    def validate_key(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().strip()) < 32:
            raise ValueError("Use a random signing key of at least 32 characters")
        return value

    postgres_password: SecretStr | None = Field(default=None, min_length=1)
    postgres_db: str | None = Field(default=None, min_length=1)
    postgres_host: str = Field(default="127.0.0.1", min_length=1)
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    cors_origins: list[AnyHttpUrl] = []
    mcp_allowed_hosts: list[str] = [
        "localhost:*",
        "127.0.0.1:*",
        "[::1]:*",
        "localhost",
        "127.0.0.1",
    ]
    mcp_allowed_origins: list[str] = ["http://localhost:6274", "http://127.0.0.1:6274"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("cors_origins")
    @classmethod
    def validate_origins(cls, values: list[AnyHttpUrl]) -> list[AnyHttpUrl]:
        for url in values:
            if (
                url.path != "/"
                or url.query
                or url.fragment
                or url.username
                or url.password
            ):
                raise ValueError("Expected a bare HTTP origin")
        return values

    @model_validator(mode="after")
    def validate_deployment(self):
        local = f"http://127.0.0.1:{self.port}/mcp"
        self.genie_mcp_url = self.genie_mcp_url or local
        if self.app_env == "production":
            host = self.public_host or self.render_external_hostname or ""
            if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}", host):
                raise ValueError(
                    "Expected a bare PUBLIC_HOST or RENDER_EXTERNAL_HOSTNAME"
                )
            if (
                not self.database_dsn
                or not self.gemini_api_key
                or not self.gemini_api_key.get_secret_value().strip()
            ):
                raise ValueError("Production requires DATABASE_URL and GEMINI_API_KEY")
            if self.log_level == "DEBUG":
                raise ValueError("Disable debug logs in production")
            if any(url.scheme != "https" for url in self.cors_origins):
                raise ValueError("Production browser origins require HTTPS")
            self.mcp_allowed_hosts = [host, host + ":443", f"127.0.0.1:{self.port}"]
            self.mcp_allowed_origins = ["https://" + host]
            if self.genie_mcp_url not in {local, f"https://{host}/mcp"}:
                raise ValueError("GENIE_MCP_URL must target this service's exact /mcp")
        elif not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/mcp", self.genie_mcp_url):
            raise ValueError("Use a local development MCP endpoint")
        if not self.database_dsn and not (
            self.postgres_db and self.postgres_password and self.postgres_user
        ):
            raise ValueError("Set DATABASE_URL or the POSTGRES connection fields")
        if self.database_dsn:
            _ = self.database_url
        return self

    @property
    def database_url(self) -> URL:
        if self.database_dsn:
            try:
                url = make_url(self.database_dsn.get_secret_value())
            except (ArgumentError, ValueError):
                raise ValueError("Invalid DATABASE_URL") from None
            if (
                url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}
                or not url.host
                or not url.database
                or not url.username
            ):
                raise ValueError("Expected a PostgreSQL connection URL")
            if self.app_env == "production":
                # Render's private dpg-* host uses a self-signed certificate.
                # Never guess a region, rewrite credentials or relax verification.
                if re.fullmatch(r"dpg-[a-z0-9-]+", url.host, re.IGNORECASE):
                    raise PydanticCustomError(
                        "render_internal_tls",
                        "Render internal PostgreSQL cannot use verify-full. Set DATABASE_URL to the External Database URL.",
                    )
                if "host" in url.query or "hostaddr" in url.query:
                    raise ValueError("Use one PostgreSQL host in the URL authority")
                if url.query.get("sslmode", "verify-full") not in {
                    "require",
                    "verify-full",
                }:
                    raise ValueError("PostgreSQL TLS is required")
                url = url.update_query_dict(
                    {
                        "sslmode": "verify-full",
                        "sslrootcert": url.query.get(
                            "sslrootcert", "/etc/ssl/certs/ca-certificates.crt"
                        ),
                    }
                )
            return url.set(drivername="postgresql+psycopg")
        assert self.postgres_password is not None
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
