"""Tests for launchpad.settings — settings load, defaults, validation."""

from launchpad.settings import Settings, get_settings


class TestSettings:
    def test_defaults(self):
        settings = Settings()
        assert settings.postgres_host == "localhost"
        assert settings.postgres_port == 5432
        assert settings.postgres_user == "launchpad"
        assert settings.postgres_password == "launchpad"
        assert settings.postgres_db == "launchpad_db"
        assert settings.environment == "development"
        assert settings.debug is False

    def test_database_url_property(self):
        settings = Settings()
        url = settings.database_url
        assert url.startswith("postgresql+asyncpg://")
        assert "launchpad" in url
        assert "localhost" in url

    def test_database_url_sync_property(self):
        settings = Settings()
        url = settings.database_url_sync
        assert url.startswith("postgresql://")
        assert "asyncpg" not in url

    def test_env_override(self, monkeypatch):
        monkeypatch.setenv("LAUNCHPAD_POSTGRES_HOST", "db.example.com")
        monkeypatch.setenv("LAUNCHPAD_POSTGRES_PORT", "5433")
        settings = Settings()
        assert settings.postgres_host == "db.example.com"
        assert settings.postgres_port == 5433

    def test_litellm_defaults(self):
        settings = Settings()
        assert settings.litellm_url == "http://localhost:4000"
        assert settings.litellm_master_key == "sk-litellm-dev-key"

    def test_get_settings_returns_singleton(self):
        # Clear the cache for this test
        get_settings.cache_clear()
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2
        get_settings.cache_clear()
