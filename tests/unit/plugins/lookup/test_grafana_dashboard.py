from __future__ import absolute_import, division, print_function

__metaclass__ = type

import importlib
import json
from unittest import mock
from urllib.error import HTTPError

import pytest

from ansible.errors import AnsibleError
from ansible.module_utils.urls import SSLValidationError
from ansible.plugins.loader import lookup_loader

from ansible_collections.community.grafana.plugins.lookup import grafana_dashboard

from ...common.grafana_mocks import auth_header

DASHBOARDS = [
    {"id": 1, "uid": "a", "title": "Cluster", "type": "dash-db"},
    {"id": 2, "uid": "b", "title": "Nodes", "type": "dash-db"},
]


def http_response(body=None, status=200):
    response = mock.Mock()
    response.getcode.return_value = status
    response.read.return_value = json.dumps(body) if body is not None else ""
    return response


def http_error(url, status=401):
    return HTTPError(url, status, "Unauthorized", {}, None)


@pytest.fixture
def lookup():
    return lookup_loader.get("community.grafana.grafana_dashboard")


@pytest.fixture
def open_url(mocker):
    return mocker.patch.object(
        grafana_dashboard,
        "open_url",
        side_effect=lambda url, **kwargs: http_response(
            {} if url.endswith("/api/user/using/1") else DASHBOARDS
        ),
    )


class TestLookupModule:
    def test_list_dashboards(self, lookup, open_url):
        terms = ["grafana_url=https://grafana.example.com"]

        result = lookup.run(terms, variables={})

        assert result == DASHBOARDS
        assert [c.args[0] for c in open_url.call_args_list] == [
            "https://grafana.example.com/api/user/using/1",
            "https://grafana.example.com/api/search/",
        ]
        search = open_url.call_args_list[1].kwargs
        assert search["method"] == "GET"
        assert search["validate_certs"] is True
        assert search["ca_path"] is None
        assert search["headers"] == {
            "content-type": "application/json; charset=utf8",
            "Authorization": auth_header("admin", "admin"),
        }

    def test_search_dashboards(self, lookup, open_url):
        terms = [
            "grafana_url=https://grafana.example.com grafana_user=alice "
            "grafana_password=pa=ss grafana_org_id=3 search=Cluster"
        ]

        lookup.run(terms, variables={}, validate_certs=False, ca_path="/etc/ca.pem")

        assert [c.args[0] for c in open_url.call_args_list] == [
            "https://grafana.example.com/api/user/using/3",
            "https://grafana.example.com/api/search?query=Cluster",
        ]
        search = open_url.call_args_list[1].kwargs
        assert search["validate_certs"] is False
        assert search["ca_path"] == "/etc/ca.pem"
        # Only the first '=' separates the key from the value.
        assert search["headers"]["Authorization"] == auth_header("alice", "pa=ss")

    def test_api_key(self, lookup, open_url):
        terms = ["grafana_url=https://grafana.example.com grafana_api_key=secret"]

        lookup.run(terms, variables={})

        open_url.assert_called_once()
        assert open_url.call_args.args[0] == "https://grafana.example.com/api/search/"
        assert open_url.call_args.kwargs["headers"]["Authorization"] == "Bearer secret"

    def test_needs_key_value_pairs(self, lookup):
        with pytest.raises(AnsibleError, match="needs key=value pairs"):
            lookup.run(["grafana_url"], variables={})


class TestGrafanaAPI:
    def api(self, **kwargs):
        kwargs.setdefault("grafana_url", "https://grafana.example.com")
        return grafana_dashboard.GrafanaAPI(
            validate_certs=True, ca_path="/etc/ca.pem", **kwargs
        )

    @pytest.mark.parametrize(
        "error, msg",
        [
            pytest.param(
                http_error("https://grafana.example.com/api/user/using/1"),
                "Unable to switch to organization 1 : HTTP Error 401: Unauthorized",
                id="http_error",
            ),
            pytest.param(
                SSLValidationError("bad cert"),
                "Unable to validate server's certificate with /etc/ca.pem: bad cert",
                id="ssl_error",
            ),
        ],
    )
    def test_switch_organisation_error(self, mocker, error, msg):
        mocker.patch.object(grafana_dashboard, "open_url", side_effect=error)

        with pytest.raises(grafana_dashboard.GrafanaAPIException) as exc:
            self.api().grafana_list_dashboards()

        assert str(exc.value) == msg

    def test_switch_organisation_bad_status(self, mocker):
        mocker.patch.object(
            grafana_dashboard, "open_url", return_value=http_response(status=204)
        )

        with pytest.raises(
            grafana_dashboard.GrafanaAPIException,
            match="Unable to switch to organization 1 : 204",
        ):
            self.api().grafana_list_dashboards()

    @pytest.mark.parametrize(
        "error, msg",
        [
            pytest.param(
                http_error("https://grafana.example.com/api/search/", 500),
                "Unable to search dashboards : HTTP Error 500: Unauthorized",
                id="http_error",
            ),
            pytest.param(
                SSLValidationError("bad cert"),
                "Unable to validate server's certificate with /etc/ca.pem: bad cert",
                id="ssl_error",
            ),
        ],
    )
    def test_search_error(self, mocker, error, msg):
        mocker.patch.object(grafana_dashboard, "open_url", side_effect=error)

        with pytest.raises(grafana_dashboard.GrafanaAPIException) as exc:
            self.api(grafana_api_key="secret").grafana_list_dashboards()

        assert str(exc.value) == msg

    def test_search_bad_status(self, mocker):
        mocker.patch.object(
            grafana_dashboard, "open_url", return_value=http_response(status=204)
        )

        with pytest.raises(
            grafana_dashboard.GrafanaAPIException,
            match="Unable to list grafana dashboards : 204",
        ):
            self.api(grafana_api_key="secret").grafana_list_dashboards()

    def test_search_invalid_json(self, mocker):
        response = http_response()
        response.read.return_value = "not json"
        mocker.patch.object(grafana_dashboard, "open_url", return_value=response)

        with pytest.raises(
            grafana_dashboard.GrafanaAPIException, match="Unable to parse json list"
        ):
            self.api(grafana_api_key="secret").grafana_list_dashboards()


def test_defaults_from_environment(monkeypatch):
    env = {
        "GRAFANA_URL": "https://env.example.com",
        "GRAFANA_API_KEY": "env-key",
        "GRAFANA_USER": "env-user",
        "GRAFANA_PASSWORD": "env-password",
        "GRAFANA_ORG_ID": "7",
        "GRAFANA_DASHBOARD_SEARCH": "env-search",
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    try:
        module = importlib.reload(grafana_dashboard)
        api = module.GrafanaAPI(validate_certs=True, ca_path=None)

        assert api.grafana_url == "https://env.example.com"
        assert api.grafana_api_key == "env-key"
        assert api.grafana_user == "env-user"
        assert api.grafana_password == "env-password"
        assert api.grafana_org_id == "7"
        assert api.search == "env-search"
    finally:
        for name in env:
            monkeypatch.delenv(name)
        importlib.reload(grafana_dashboard)
