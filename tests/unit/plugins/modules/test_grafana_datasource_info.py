from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils._sanitize import (
    SENSITIVE_VALUE,
)
from ansible_collections.community.grafana.plugins.modules import (
    grafana_datasource_info,
)

from ...common.grafana_mocks import (
    GRAFANA_URL,
    FakeGrafana,
    auth_header,
    grafana_args,
)
from ...common.utils import ModuleTestCase, run_module

LIST_PATH = "/api/datasources"


def list_entry(uid, name, **overrides):
    """A datasource as Grafana's list returns it."""
    ds = {
        "id": len(uid),
        "uid": uid,
        "orgId": 1,
        "name": name,
        "type": "prometheus",
        "typeName": "Prometheus",
        "url": "https://%s.example.com" % uid,
        "jsonData": {},
    }
    ds.update(overrides)
    return ds


def detail(uid, name, **overrides):
    """A datasource as a lookup by uid or name returns it."""
    ds = list_entry(uid, name, version=2, secureJsonFields={}, withCredentials=False)
    ds.pop("typeName")
    ds.update(overrides)
    return ds


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


class TestGrafanaDatasourceInfo(ModuleTestCase):
    def test_all_with_details(self, api):
        api.route("GET", LIST_PATH, [list_entry("a", "A"), list_entry("b", "B")])
        api.route("GET", "/api/datasources/uid/a", detail("a", "A"))
        api.route("GET", "/api/datasources/uid/b", detail("b", "B"))

        result = run_module(grafana_datasource_info.main, grafana_args())

        assert result["changed"] is False
        assert result["datasources"] == {
            "a": detail("a", "A"),
            "b": detail("b", "B"),
        }
        assert api.calls() == [
            ("GET", LIST_PATH),
            ("GET", "/api/datasources/uid/a"),
            ("GET", "/api/datasources/uid/b"),
        ]

    def test_deleted_while_listing_keeps_list_entry(self, api):
        api.route("GET", LIST_PATH, [list_entry("a", "A")])
        api.route("GET", "/api/datasources/uid/a", status=404)

        result = run_module(grafana_datasource_info.main, grafana_args())

        assert result["datasources"] == {"a": list_entry("a", "A")}

    def test_all_without_details(self, api):
        api.route("GET", LIST_PATH, [list_entry("a", "A")])

        result = run_module(
            grafana_datasource_info.main, grafana_args(gather_all_details=False)
        )

        assert result["datasources"] == {"a": list_entry("a", "A")}
        assert api.calls() == [("GET", LIST_PATH)]

    def test_no_datasources(self, api):
        api.route("GET", LIST_PATH, [])

        result = run_module(grafana_datasource_info.main, grafana_args())

        assert result["datasources"] == {}

    def test_by_name(self, api):
        api.route("GET", "/api/datasources/name/my%20ds", detail("a", "my ds"))

        result = run_module(
            grafana_datasource_info.main,
            grafana_args(name="my ds", gather_all_details=False),
        )

        assert result["datasources"] == {"a": detail("a", "my ds")}
        assert api.calls() == [("GET", "/api/datasources/name/my%20ds")]

    def test_by_uid(self, api):
        api.route("GET", "/api/datasources/uid/a", detail("a", "A"))

        result = run_module(grafana_datasource_info.main, grafana_args(uid="a"))

        assert result["datasources"] == {"a": detail("a", "A")}

    @pytest.mark.parametrize(
        "args, path",
        [
            pytest.param({"name": "A"}, "/api/datasources/name/A", id="name"),
            pytest.param({"uid": "a"}, "/api/datasources/uid/a", id="uid"),
        ],
    )
    def test_missing(self, api, args, path):
        api.route("GET", path, status=404)

        result = run_module(grafana_datasource_info.main, grafana_args(**args))

        assert result["changed"] is False
        assert result["datasources"] == {}

    def test_health(self, api):
        api.route("GET", LIST_PATH, [list_entry("a", "A"), list_entry("b", "B")])
        api.route(
            "GET", "/api/datasources/uid/a/health", {"status": "OK", "message": "fine"}
        )
        api.route(
            "GET",
            "/api/datasources/uid/b/health",
            {"status": "ERROR", "message": "down"},
            status=400,
        )

        result = run_module(
            grafana_datasource_info.main,
            grafana_args(gather_all_details=False, gather_health=True),
        )

        assert {uid: ds["health"] for uid, ds in result["datasources"].items()} == {
            "a": {"status": "OK", "message": "fine"},
            "b": {"status": "ERROR", "message": "down"},
        }

    def test_health_of_single_datasource(self, api):
        api.route("GET", "/api/datasources/uid/a", detail("a", "A"))
        api.route("GET", "/api/datasources/uid/a/health", status=404)

        result = run_module(
            grafana_datasource_info.main, grafana_args(uid="a", gather_health=True)
        )

        assert result["datasources"]["a"]["health"]["status"] == "UNKNOWN"

    def test_secrets_are_redacted(self, api):
        api.route(
            "GET",
            "/api/datasources/uid/a",
            detail(
                "a",
                "A",
                url="https://user:hunter2@a.example.com",
                password="plain",
                jsonData={"password": "plain", "tlsAuth": True},
            ),
        )

        result = run_module(grafana_datasource_info.main, grafana_args(uid="a"))

        ds = result["datasources"]["a"]
        assert ds["password"] == SENSITIVE_VALUE
        assert ds["jsonData"] == {"password": SENSITIVE_VALUE, "tlsAuth": True}
        assert "hunter2" not in ds["url"]

    def test_basic_auth_and_org(self, api):
        api.route("GET", LIST_PATH, [])

        run_module(grafana_datasource_info.main, grafana_args(org_id=3))

        headers = api.requests[0].headers
        assert headers["Authorization"] == auth_header()
        assert headers["X-Grafana-Org-Id"] == 3

    def test_org_name(self, api):
        api.route("GET", "/api/user/orgs", [{"orgId": 5, "name": "Team"}])
        api.route("GET", LIST_PATH, [])

        run_module(grafana_datasource_info.main, grafana_args(org_name="Team"))

        assert api.requests[1].headers["X-Grafana-Org-Id"] == 5

    def test_unknown_org_name(self, api):
        api.route("GET", "/api/user/orgs", [])

        result = run_module(
            grafana_datasource_info.main,
            grafana_args(org_name="Team"),
            expect_success=False,
        )

        assert result["msg"] == "Unable to find an organization with the name Team"

    def test_api_key(self, api):
        api.route("GET", LIST_PATH, [])

        run_module(
            grafana_datasource_info.main,
            {"url": GRAFANA_URL, "grafana_api_key": "token"},
        )

        headers = api.requests[0].headers
        assert headers["Authorization"] == "Bearer token"
        assert "X-Grafana-Org-Id" not in headers

    def test_api_error(self, api):
        api.route("GET", LIST_PATH, {"message": "Permission denied"}, status=403)

        result = run_module(
            grafana_datasource_info.main, grafana_args(), expect_success=False
        )

        assert result["msg"] == (
            "Permission denied to perform action 'GET' on '%s%s': Permission denied"
            % (GRAFANA_URL, LIST_PATH)
        )
        assert result["status"] == 403

    def test_timeout_below_one_fails(self, api):
        result = run_module(
            grafana_datasource_info.main, grafana_args(timeout=0), expect_success=False
        )

        assert result["msg"] == "timeout must be at least 1 second, not 0"

    def test_name_and_uid_are_exclusive(self):
        result = run_module(
            grafana_datasource_info.main,
            grafana_args(name="A", uid="a"),
            expect_success=False,
        )

        assert "mutually exclusive" in result["msg"]

    def test_has_no_state_option(self):
        result = run_module(
            grafana_datasource_info.main,
            grafana_args(state="present"),
            expect_success=False,
        )

        assert "state" in result["msg"]
