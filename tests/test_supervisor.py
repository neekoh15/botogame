import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from ogame_bot.config import ConfigError
from ogame_bot.gameforge import AccountNotFoundError, NotAuthenticatedError, WrongUniverseError
from ogame_bot.session import GameforgeApiError
from ogame_bot.supervisor import is_recoverable


@pytest.mark.parametrize(
    "error", [PlaywrightError("x"), PlaywrightTimeoutError("x"), GameforgeApiError("x")]
)
def test_transient_errors_are_retried(error):
    assert is_recoverable(error)


@pytest.mark.parametrize(
    "error",
    [
        NotAuthenticatedError("x"),
        AccountNotFoundError("x"),
        WrongUniverseError("x"),
        ConfigError("x"),
        KeyError("x"),
    ],
)
def test_auth_account_and_unknown_errors_stop_the_run(error):
    assert not is_recoverable(error)
