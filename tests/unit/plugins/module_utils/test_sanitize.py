from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils import _sanitize
from ansible_collections.community.grafana.plugins.module_utils._sanitize import (
    SENSITIVE_VALUE,
    is_sensitive_key,
    redact_sensitive_keys,
    redact_url,
    sanitize_datasource,
)


@pytest.mark.parametrize(
    "key",
    [
        "password",
        "basicAuthPassword",
        "zabbix_passwd",
        "clientSecret",
        "authToken",
        "api-key",
        "API_KEY",
        "privateKey",
        "accessKey",
        "tlsClientKey",
        "client_key",
    ],
)
def test_is_sensitive_key(key):
    assert is_sensitive_key(key) is True


@pytest.mark.parametrize(
    "key", ["user", "url", "tlsAuth", "serverName", "keyId", "defaultRegion", 3]
)
def test_is_not_sensitive_key(key):
    assert is_sensitive_key(key) is False


class TestRedactSensitiveKeys:
    def test_nested(self):
        value = {
            "username": "admin",
            "password": "hunter2",
            "nested": {"secretKey": "abc", "region": "eu"},
            "list": [{"token": "t"}, "plain", {"name": "x"}],
        }

        assert redact_sensitive_keys(value) == {
            "username": "admin",
            "password": SENSITIVE_VALUE,
            "nested": {"secretKey": SENSITIVE_VALUE, "region": "eu"},
            "list": [{"token": SENSITIVE_VALUE}, "plain", {"name": "x"}],
        }

    def test_keeps_flags_and_none(self):
        value = {"usePassword": True, "password": None, "hasToken": False}

        assert redact_sensitive_keys(value) == value

    def test_redacts_containers_under_secret_keys(self):
        assert redact_sensitive_keys({"secrets": {"a": "b"}}) == {
            "secrets": SENSITIVE_VALUE
        }

    def test_does_not_modify_input(self):
        value = {"password": "x", "nested": {"token": "y"}}

        redact_sensitive_keys(value)

        assert value == {"password": "x", "nested": {"token": "y"}}

    @pytest.mark.parametrize("value", ["text", 3, None, True])
    def test_scalars(self, value):
        assert redact_sensitive_keys(value) == value


class TestRedactUrl:
    @pytest.mark.parametrize(
        "url",
        [
            "https://grafana.example.com/api",
            "",
            None,
            42,
        ],
    )
    def test_unchanged(self, url):
        assert redact_url(url) == url

    def test_masks_userinfo(self):
        redacted = redact_url("https://user:hunter2@db.example.com:5432/x")

        assert "hunter2" not in redacted
        assert redacted.endswith("@db.example.com:5432/x")

    def test_unparsable_url_is_replaced(self, mocker):
        mocker.patch.object(_sanitize, "mask_url", side_effect=ValueError("bad"))

        assert redact_url("http://a:b@[invalid") == SENSITIVE_VALUE


class TestMaskUrlFallback:
    """The local mask_url used on ansible-core before 2.19."""

    @pytest.mark.parametrize(
        "url, expected",
        [
            ("https://grafana.example.com/api", "https://grafana.example.com/api"),
            (
                "https://user:hunter2@db.example.com:5432/x",
                "https://****:****@db.example.com:5432/x",
            ),
            ("https://user@db.example.com/x", "https://****@db.example.com/x"),
            ("https://u:p@ss@db.example.com/x", "https://****:****@db.example.com/x"),
        ],
    )
    def test_mask(self, url, expected):
        assert _sanitize._mask_url(url) == expected

    def test_unparsable_url_raises(self):
        with pytest.raises(ValueError):
            _sanitize._mask_url("http://a:b@[invalid")


class TestSanitizeDatasource:
    def test_none(self):
        assert sanitize_datasource(None) is None

    def test_redacts_secrets(self):
        datasource = {
            "name": "pg",
            "url": "postgres://user:hunter2@db:5432",
            "password": "plain",
            "basicAuthPassword": "plain2",
            "secureJsonData": {"password": "s1", "tlsClientKey": "s2"},
            "secureJsonFields": {"password": True},
            "jsonData": {"sslmode": "disable", "token": "abc"},
        }

        result = sanitize_datasource(datasource)

        assert result["name"] == "pg"
        assert "hunter2" not in result["url"]
        assert result["password"] == SENSITIVE_VALUE
        assert result["basicAuthPassword"] == SENSITIVE_VALUE
        assert result["secureJsonData"] == {
            "password": SENSITIVE_VALUE,
            "tlsClientKey": SENSITIVE_VALUE,
        }
        assert result["secureJsonFields"] == {"password": True}
        assert result["jsonData"] == {"sslmode": "disable", "token": SENSITIVE_VALUE}
        # The input is not modified.
        assert datasource["password"] == "plain"
        assert datasource["secureJsonData"]["password"] == "s1"

    def test_keeps_empty_fields(self):
        datasource = {"name": "prom", "password": "", "basicAuthPassword": None}

        assert sanitize_datasource(datasource) == datasource

    def test_ignores_missing_fields(self):
        assert sanitize_datasource({"name": "prom"}) == {"name": "prom"}

    def test_secure_json_data_not_a_dict(self):
        assert sanitize_datasource({"secureJsonData": None}) == {"secureJsonData": None}
