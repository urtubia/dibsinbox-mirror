import pytest
from pydantic import ValidationError

from app.config import Settings

GOOD = {"secret_key": "x" * 40, "email_provider": "resend", "resend_api_key": "re_123"}


def make(**kw):
    return Settings(_env_file=None, app_env="prod", **{**GOOD, **kw})


def test_production_settings_accept_real_values():
    assert make().app_env == "prod"


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"secret_key": "change-me"}, "SECRET_KEY"),
        ({"secret_key": "short"}, "SECRET_KEY"),
        ({"resend_api_key": ""}, "RESEND_API_KEY"),
    ],
)
def test_production_settings_reject_unsafe_values(override, message):
    with pytest.raises(ValidationError, match=message):
        make(**override)


def test_dev_settings_keep_defaults():
    assert Settings(_env_file=None, app_env="dev").secret_key == "change-me"
