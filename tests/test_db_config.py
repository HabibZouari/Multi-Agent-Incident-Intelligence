import pytest

from backend.models import db
from backend.models.db import normalise_database_url


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgresql://u:p@host:5432/db", "postgresql+psycopg://u:p@host:5432/db"),
        ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("sqlite:///./local.db", "sqlite:///./local.db"),
    ],
)
def test_postgres_urls_use_the_installed_psycopg3_driver(raw, expected):
    assert normalise_database_url(raw) == expected


def test_unreachable_postgres_fails_fast_without_leaking_the_password(monkeypatch):
    monkeypatch.setattr(db.settings, "database_url", "postgresql://user:SuperSecret123@127.0.0.1:1/nothing")
    with pytest.raises(RuntimeError) as err:
        db.get_engine(retries=1, delay=0)
    message = str(err.value)
    assert "Cannot connect to the database" in message
    assert "SuperSecret123" not in message


def test_sqlite_url_needs_no_server(monkeypatch, tmp_path):
    monkeypatch.setattr(db.settings, "database_url", f"sqlite:///{tmp_path.as_posix()}/x.db")
    assert db.get_engine().dialect.name == "sqlite"
