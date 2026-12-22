from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.modules import (
    grafana_dashboard_info,
)

from ...common.grafana_mocks import (
    GRAFANA_URL,
    FakeGrafana,
    auth_header,
    grafana_args,
)
from ...common.utils import ModuleTestCase, run_module


def search_path(query=""):
    return "/api/search?type=dash-db%s&limit=5000&page=1" % query


def hit(uid, title, **overrides):
    """A dashboard as Grafana's search returns it."""
    dashboard = {
        "id": 1,
        "uid": uid,
        "title": title,
        "url": "/d/%s" % uid,
        "type": "dash-db",
        "tags": ["linux"],
    }
    dashboard.update(overrides)
    return dashboard


def lookup(uid, title):
    """A dashboard as a lookup by uid returns it."""
    return {
        "dashboard": {"id": 1, "uid": uid, "title": title, "version": 2, "panels": []},
        "meta": {"url": "/d/%s" % uid, "folderUid": "", "provisioned": False},
    }


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


class TestGrafanaDashboardInfo(ModuleTestCase):
    def test_by_uid(self, api):
        api.route("GET", "/api/dashboards/uid/a", lookup("a", "A"))

        result = run_module(grafana_dashboard_info.main, grafana_args(uid="a"))

        assert result["changed"] is False
        assert result["dashboards"] == {
            "a": {
                "uid": "a",
                "id": 1,
                "title": "A",
                "url": "/d/a",
                "version": 2,
                "tags": [],
                "folderUid": None,
                "folderTitle": "General",
                "provisioned": False,
                "model": lookup("a", "A")["dashboard"],
            }
        }
        assert api.calls() == [("GET", "/api/dashboards/uid/a")]

    def test_uid_missing(self, api):
        api.route("GET", "/api/dashboards/uid/a", status=404)

        result = run_module(grafana_dashboard_info.main, grafana_args(uid="a"))

        assert result["dashboards"] == {}

    def test_all(self, api):
        api.route(
            "GET",
            search_path(),
            [hit("a", "A"), hit("b", "B", folderUid="ops", folderTitle="Ops")],
        )

        result = run_module(grafana_dashboard_info.main, grafana_args())

        assert set(result["dashboards"]) == {"a", "b"}
        assert result["dashboards"]["b"] == {
            "uid": "b",
            "id": 1,
            "title": "B",
            "url": "/d/b",
            "version": None,
            "tags": ["linux"],
            "folderUid": "ops",
            "folderTitle": "Ops",
            "provisioned": None,
            "model": None,
        }
        assert api.calls() == [("GET", search_path())]

    def test_none_found(self, api):
        api.route("GET", search_path(), [])

        result = run_module(grafana_dashboard_info.main, grafana_args())

        assert result["dashboards"] == {}

    def test_title_is_exact(self, api):
        api.route(
            "GET",
            search_path("&query=Nodes"),
            [hit("a", "Nodes"), hit("b", "nodes"), hit("c", "Nodes 2")],
        )

        result = run_module(grafana_dashboard_info.main, grafana_args(title="Nodes"))

        assert list(result["dashboards"]) == ["a"]

    def test_tags(self, api):
        api.route("GET", search_path("&tag=x&tag=y"), [hit("a", "A")])

        result = run_module(grafana_dashboard_info.main, grafana_args(tags=["x", "y"]))

        assert list(result["dashboards"]) == ["a"]

    def test_folder(self, api):
        api.route("GET", "/api/folders/ops", {"uid": "ops", "title": "Ops"})
        api.route("GET", search_path("&folderUIDs=ops"), [hit("a", "A")])

        result = run_module(grafana_dashboard_info.main, grafana_args(folder="ops"))

        assert list(result["dashboards"]) == ["a"]

    def test_root_folder(self, api):
        api.route("GET", search_path("&folderUIDs=general"), [hit("a", "A")])

        result = run_module(grafana_dashboard_info.main, grafana_args(folder="General"))

        assert list(result["dashboards"]) == ["a"]

    def test_subfolder(self, api):
        api.route("GET", "/api/folders/Ops", status=404)
        api.route(
            "GET",
            "/api/folders?parentUid=parent&limit=1000&page=1",
            [{"uid": "sub", "title": "Ops"}],
        )
        api.route("GET", search_path("&folderUIDs=sub"), [hit("a", "A")])

        result = run_module(
            grafana_dashboard_info.main,
            grafana_args(folder="Ops", parent_folder="parent"),
        )

        assert list(result["dashboards"]) == ["a"]

    def test_folder_missing_fails(self, api):
        api.route("GET", "/api/folders/Ops", status=404)
        api.route("GET", "/api/folders?limit=1000&page=1", [])

        result = run_module(
            grafana_dashboard_info.main,
            grafana_args(folder="Ops"),
            expect_success=False,
        )

        assert result["msg"] == "Dashboard folder 'Ops' does not exist"

    def test_gather_model(self, api):
        api.route("GET", search_path(), [hit("a", "A"), hit("b", "B")])
        api.route("GET", "/api/dashboards/uid/a", lookup("a", "A"))
        # Deleted after the search, so the search result is kept.
        api.route("GET", "/api/dashboards/uid/b", status=404)

        result = run_module(
            grafana_dashboard_info.main, grafana_args(gather_model=True)
        )

        assert result["dashboards"]["a"]["version"] == 2
        assert result["dashboards"]["a"]["model"] == lookup("a", "A")["dashboard"]
        assert result["dashboards"]["b"]["title"] == "B"
        assert result["dashboards"]["b"]["model"] is None

    @pytest.mark.parametrize(
        "args, message",
        [
            ({"uid": "a", "title": "A"}, "mutually exclusive: uid|title"),
            ({"uid": "a", "folder": "A"}, "mutually exclusive: uid|folder"),
            ({"uid": "a", "tags": ["A"]}, "mutually exclusive: uid|tags"),
            ({"parent_folder": "p"}, "required by 'parent_folder': folder"),
            ({"org_id": 2, "org_name": "A"}, "mutually exclusive: org_id|org_name"),
        ],
    )
    def test_invalid_options(self, args, message):
        result = run_module(
            grafana_dashboard_info.main, grafana_args(**args), expect_success=False
        )

        assert message in result["msg"]

    def test_basic_auth_and_org(self, api):
        api.route("GET", search_path(), [])

        run_module(grafana_dashboard_info.main, grafana_args(org_id=3))

        assert api.requests[0].headers["Authorization"] == auth_header()
        assert api.requests[0].headers["X-Grafana-Org-Id"] == 3

    def test_api_key(self, api):
        api.route("GET", search_path(), [])

        run_module(
            grafana_dashboard_info.main,
            {"url": GRAFANA_URL, "grafana_api_key": "token"},
        )

        assert api.requests[0].headers["Authorization"] == "Bearer token"
        assert "X-Grafana-Org-Id" not in api.requests[0].headers

    def test_api_error(self, api):
        api.route("GET", search_path(), {"message": "nope"}, status=500)

        result = run_module(
            grafana_dashboard_info.main, grafana_args(), expect_success=False
        )

        assert result["status"] == 500
        assert result["msg"].endswith(": nope")
