"""Regression guard proving pytest cannot target the persistent raguard_db database."""

import pytest

from backend.core.config import get_settings
from backend.tests.conftest import validate_non_persistent_test_db_url


def test_pytest_never_selects_persistent_raguard_db():
    settings = get_settings()
    db_name = settings.database.url.rsplit("/", 1)[-1].split("?", 1)[0]
    assert db_name != "raguard_db"
    assert db_name.startswith("raguard_test_pytest_")
    assert settings.is_testing is True


def test_validate_non_persistent_test_db_url_fails_closed():
    with pytest.raises(RuntimeError, match="persistent database 'raguard_db'"):
        validate_non_persistent_test_db_url(
            "postgresql+asyncpg://raguard:secret@127.0.0.1:5432/raguard_db"
        )
    with pytest.raises(RuntimeError, match="persistent database 'raguard_db'"):
        validate_non_persistent_test_db_url(
            "postgresql+asyncpg://raguard:secret@127.0.0.1:5432/raguard_db?sslmode=disable"
        )
