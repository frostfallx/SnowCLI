"""Tests for project configuration."""

from snowcli.config import get, get_int, get_str_list


class TestConfig:
    def test_get_env_override(self, monkeypatch):
        monkeypatch.setenv("SNOWCLI_LOG_LEVEL", "debug")
        assert get("snowcli_log_level") == "debug"

    def test_get_default(self, monkeypatch):
        monkeypatch.delenv("SNOWCLI_LOG_LEVEL", raising=False)
        result = get("snowcli_log_level")
        assert result == "info"

    def test_get_int_default(self, monkeypatch):
        monkeypatch.delenv("SNOWCLI_PROCESS_TIMEOUT_SEC", raising=False)
        assert get_int("snowcli_process_timeout_sec", 300) == 600  # default from code

    def test_get_int_from_env(self, monkeypatch):
        monkeypatch.setenv("SNOWCLI_PROCESS_TIMEOUT_SEC", "1200")
        assert get_int("snowcli_process_timeout_sec") == 1200

    def test_get_str_list(self, monkeypatch):
        monkeypatch.setenv("TEST_LIST", "a, b, c")
        result = get_str_list("test_list")
        assert result == ["a", "b", "c"]

    def test_get_str_list_empty(self, monkeypatch):
        monkeypatch.delenv("TEST_LIST", raising=False)
        assert get_str_list("test_list") == []
