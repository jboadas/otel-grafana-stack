from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Demo configuration.

    Environment variables use the ``DEMO_`` prefix, for example
    ``DEMO_OTLP_ENDPOINT`` and ``DEMO_FAILURE_RATE``. OpenTelemetry's own
    standard variables (``OTEL_SERVICE_NAME``, ...) are intentionally not used
    here: the resource is built from this explicit configuration instead.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="DEMO_",
        extra="ignore",
    )

    service_name: str = "otel-demo"
    environment: str = "lab"
    otlp_endpoint: str = "http://otel-collector:4317"
    telemetry_enabled: bool = True
    failure_rate: float = Field(default=0.15, ge=0.0, le=1.0)
    max_sleep_ms: int = Field(default=250, ge=0, le=10_000)
    metric_export_interval_ms: int = Field(default=5000, ge=100)
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
