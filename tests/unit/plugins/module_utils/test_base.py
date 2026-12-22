from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils import base


@pytest.mark.parametrize(
    "info, expected",
    [
        pytest.param(
            {"body": b'{"message": "taken"}'}, {"message": "taken"}, id="json"
        ),
        pytest.param({"body": b"Bad Gateway"}, "Bad Gateway", id="text"),
        pytest.param(
            {"body": b"", "msg": "HTTP Error 500"}, "HTTP Error 500", id="empty"
        ),
        pytest.param(
            {"msg": "Connection refused"}, "Connection refused", id="no_answer"
        ),
    ],
)
def test_error_body(info, expected):
    assert base.error_body(info) == expected


class TestGrafanaArgumentSpec:
    def test_removes_unsupported_url_options(self):
        spec = base.grafana_argument_spec()
        for option in ("force", "force_basic_auth", "http_agent", "use_gssapi"):
            assert option not in spec

    @pytest.mark.parametrize("has_gssapi", [True, False])
    def test_use_gssapi_is_optional(self, mocker, has_gssapi):
        url_spec = {
            "url": {},
            "force": {},
            "force_basic_auth": {},
            "http_agent": {},
        }
        if has_gssapi:
            url_spec["use_gssapi"] = {}
        mocker.patch.object(base, "url_argument_spec", return_value=url_spec)

        spec = base.grafana_argument_spec()

        assert "use_gssapi" not in spec

    def test_connection_options(self):
        spec = base.grafana_argument_spec()
        assert spec["url"]["required"] is True
        assert spec["url"]["aliases"] == ["grafana_url"]
        assert spec["url_username"]["default"] == "admin"
        assert spec["url_password"]["no_log"] is True
        assert spec["grafana_api_key"]["no_log"] is True
        assert spec["state"]["default"] == "present"

    def test_required_together(self):
        assert base.grafana_required_together() == [["url_username", "url_password"]]

    def test_mutually_exclusive(self):
        assert base.grafana_mutually_exclusive() == [
            ["url_username", "grafana_api_key"]
        ]


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://grafana.example.com", "https://grafana.example.com"),
        ("https://grafana.example.com/", "https://grafana.example.com"),
        ("https://grafana.example.com/sub//", "https://grafana.example.com/sub"),
    ],
)
def test_clean_url(url, expected):
    assert base.clean_url(url) == expected


@pytest.mark.parametrize(
    "version, expected",
    [
        pytest.param(
            "11.2.0",
            {"major": 11, "minor": 2, "rev": 0, "pre_release": "", "build_meta": ""},
            id="release",
        ),
        pytest.param(
            "10.0.0-beta1",
            {
                "major": 10,
                "minor": 0,
                "rev": 0,
                "pre_release": "beta1",
                "build_meta": "",
            },
            id="pre_release",
        ),
        pytest.param(
            "9.5.3+security-01",
            {
                "major": 9,
                "minor": 5,
                "rev": 3,
                "pre_release": "",
                "build_meta": "security-01",
            },
            id="build_meta",
        ),
        pytest.param(
            "12.0.0-pre+abc123",
            {
                "major": 12,
                "minor": 0,
                "rev": 0,
                "pre_release": "pre",
                "build_meta": "abc123",
            },
            id="pre_release_and_build_meta",
        ),
    ],
)
def test_parse_grafana_version(version, expected):
    assert base.parse_grafana_version(version) == expected


def test_grafana_module_base():
    class Module:
        params = {"url": "https://grafana.example.com"}

    module = Module()
    base_module = base.GrafanaModuleBase(module)

    assert base_module.module is module
    assert base_module.params is module.params


@pytest.mark.parametrize(
    "current, desired, expected",
    [
        (None, None, False),
        (None, {"name": "a"}, True),
        ({"name": "a"}, None, True),
        ({"name": "a"}, {"name": "a"}, False),
        ({"name": "a"}, {"name": "b"}, True),
    ],
)
def test_compare_states(current, desired, expected):
    changed, diff = base.GrafanaModuleBase.compare_states(current, desired)
    assert changed is expected
    assert diff == {"before": current, "after": desired}
