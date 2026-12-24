from app.core.config import Settings


def test_postgres_provider_urls_use_asyncpg():
    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgres://user:pass@db.example.com/rjw_global_fx",
    )

    assert settings.DATABASE_URL == (
        "postgresql+asyncpg://user:pass@db.example.com/rjw_global_fx"
    )


def test_local_sqlite_database_url_is_unchanged():
    settings = Settings(
        _env_file=None,
        DATABASE_URL="sqlite+aiosqlite:///./test.db",
    )

    assert settings.DATABASE_URL == "sqlite+aiosqlite:///./test.db"
