from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils.api_clients._client import (
    GrafanaAPIError,
    GrafanaClient,
)
from ansible_collections.community.grafana.plugins.module_utils.api_clients._datasource import (
    DatasourceAPI,
)

from ....common.grafana_mocks import (
    GRAFANA_PASSWORD,
    GRAFANA_URL,
    GRAFANA_USER,
    FakeGrafana,
)

UID_PATH = "/api/datasources/uid/abc"
DATASOURCE = {"id": 1, "uid": "abc", "name": "prom", "type": "prometheus"}


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


@pytest.fixture
def datasources():
    client = GrafanaClient(
        GRAFANA_URL, username=GRAFANA_USER, password=GRAFANA_PASSWORD
    )
    return DatasourceAPI(client)


class TestLookups:
    def test_get_by_uid(self, api, datasources):
        api.route("GET", UID_PATH, DATASOURCE)

        assert datasources.get_by_uid("abc") == DATASOURCE

    def test_get_by_uid_missing(self, api, datasources):
        api.route("GET", UID_PATH, status=404)

        assert datasources.get_by_uid("abc") is None

    def test_get_by_uid_quotes_uid(self, api, datasources):
        api.route("GET", "/api/datasources/uid/a%2Fb%20c", DATASOURCE)

        assert datasources.get_by_uid("a/b c") == DATASOURCE

    def test_get_by_name(self, api, datasources):
        api.route("GET", "/api/datasources/name/my%20ds%2F1", DATASOURCE)

        assert datasources.get_by_name("my ds/1") == DATASOURCE

    def test_get_by_name_missing(self, api, datasources):
        api.route("GET", "/api/datasources/name/prom", status=404)

        assert datasources.get_by_name("prom") is None

    def test_lookup_errors_are_raised(self, api, datasources):
        api.route("GET", "/api/datasources/name/prom", status=500)

        with pytest.raises(GrafanaAPIError):
            datasources.get_by_name("prom")

    def test_list(self, api, datasources):
        api.route("GET", "/api/datasources", [DATASOURCE])

        assert datasources.list() == [DATASOURCE]

    def test_list_empty_body(self, api, datasources):
        api.route("GET", "/api/datasources", "")

        assert datasources.list() == []


class TestWrites:
    def test_create(self, api, datasources):
        response = {"datasource": DATASOURCE, "id": 1}
        api.route("POST", "/api/datasources", response)

        assert datasources.create({"name": "prom"}) == response
        assert api.sent("POST", "/api/datasources")[0].body == {"name": "prom"}

    def test_update(self, api, datasources):
        api.route("PUT", UID_PATH, {"message": "Datasource updated"})

        assert datasources.update("abc", {"name": "prom"}) == {
            "message": "Datasource updated"
        }
        assert api.sent("PUT", UID_PATH)[0].body == {"name": "prom"}

    def test_delete(self, api, datasources):
        api.route("DELETE", UID_PATH, {"message": "Data source deleted"})

        assert datasources.delete("abc") == {"message": "Data source deleted"}

    def test_delete_missing(self, api, datasources):
        api.route("DELETE", UID_PATH, status=404)

        assert datasources.delete("abc") is None

    def test_write_errors_are_raised(self, api, datasources):
        api.route("PUT", UID_PATH, status=404)

        with pytest.raises(GrafanaAPIError):
            datasources.update("abc", {})


class TestHealth:
    def test_ok(self, api, datasources):
        api.route(
            "GET",
            UID_PATH + "/health",
            {"status": "OK", "message": "Data source is working", "details": {"x": 1}},
        )

        assert datasources.get_health("abc") == {
            "status": "OK",
            "message": "Data source is working",
        }

    def test_failed_check_is_a_result(self, api, datasources):
        api.route(
            "GET",
            UID_PATH + "/health",
            {"status": "ERROR", "message": "connection refused"},
            status=400,
        )

        assert datasources.get_health("abc") == {
            "status": "ERROR",
            "message": "connection refused",
        }

    def test_missing_fields(self, api, datasources):
        api.route("GET", UID_PATH + "/health", {"details": {}})

        assert datasources.get_health("abc") == {"status": "UNKNOWN", "message": ""}

    @pytest.mark.parametrize(
        "status, body",
        [
            pytest.param(
                404, {"message": "Plugin health check not implemented"}, id="404"
            ),
            pytest.param(200, "", id="empty-body"),
        ],
    )
    def test_no_result(self, api, datasources, status, body):
        api.route("GET", UID_PATH + "/health", body, status=status)

        result = datasources.get_health("abc")

        assert result["status"] == "UNKNOWN"
        assert "may not support health checks" in result["message"]

    @pytest.mark.parametrize(
        "status, body, message",
        [
            pytest.param(
                403,
                {"message": "no access"},
                "Permission denied to perform action 'GET' on '%s': no access",
                id="forbidden",
            ),
            pytest.param(
                500,
                "plugin unavailable",
                "Grafana API answered with HTTP 500 for GET %s",
                id="not-json",
            ),
            pytest.param(
                400,
                ["status"],
                "Grafana API answered with HTTP 400 for GET %s",
                id="not-a-dict",
            ),
        ],
    )
    def test_other_errors_are_reported(self, api, datasources, status, body, message):
        api.route("GET", UID_PATH + "/health", body, status=status)

        assert datasources.get_health("abc") == {
            "status": "UNKNOWN",
            "message": message % (GRAFANA_URL + UID_PATH + "/health"),
        }
