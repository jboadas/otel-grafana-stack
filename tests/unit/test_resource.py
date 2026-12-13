from __future__ import annotations

import pytest
from pydantic import ValidationError

from otel_demo.config import Settings
from otel_demo.telemetry import build_resource


def test_resource_contains_service_metadata() -> None:
    resource = build_resource(Settings(service_name="checkout", environment="staging"))
    assert resource.attributes["service.name"] == "checkout"
    assert resource.attributes["service.version"] == "0.1.0"
    assert resource.attributes["deployment.environment.name"] == "staging"


def test_settings_reject_invalid_failure_rate() -> None:
    with pytest.raises(ValidationError):
        Settings(failure_rate=1.5)


def test_settings_reject_negative_sleep() -> None:
    with pytest.raises(ValidationError):
        Settings(max_sleep_ms=-1)


def test_settings_defaults_are_safe_for_lab() -> None:
    settings = Settings()
    assert settings.telemetry_enabled is True
    assert 0.0 <= settings.failure_rate <= 1.0
    assert settings.metric_export_interval_ms >= 100
