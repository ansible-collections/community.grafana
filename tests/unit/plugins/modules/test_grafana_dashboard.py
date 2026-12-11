from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json

import pytest

from ansible_collections.community.grafana.plugins.modules import grafana_dashboard

from ...common.grafana_mocks import FakeGrafana, GRAFANA_URL, grafana_args
from ...common.utils import ModuleTestCase, run_module

DASHBOARD = {"uid": "dash1", "title": "My Dashboard", "panels": [], "version": 0}
EXISTING = {
    "meta": {"folderId": 0, "slug": "my-dashboard"},
    "dashboard": dict(DASHBOARD, id=12, version=3),
}
SAVE_PATH = "/api/dashboards/db"
DASH_PATH = "/api/dashboards/uid/dash1"


def fake_grafana(version="11.0.0", org_id=1):
    """Grafana with the organization switch and version lookup routed."""
    api = FakeGrafana()
    api.route("POST", "/api/user/using/%s" % org_id)
    api.route("GET", "/api/frontend/settings", {"buildInfo": {"version": version}})
    return api


@pytest.fixture
def dashboard_file(tmp_path):
    """Write a dashboard JSON file and return its path."""

    def _write(content=None):
        path = tmp_path / "dashboard.json"
        path.write_text(json.dumps(DASHBOARD if content is None else content))
        return str(path)

    return _write


@pytest.fixture
def patch_fetch_url(mocker):
    def _patch(api):
        return mocker.patch.object(grafana_dashboard, "fetch_url", side_effect=api)

    return _patch


class TestGrafanaDashboardArguments(ModuleTestCase):
    def test_export_requires_path(self):
        result = run_module(
            grafana_dashboard.main,
            grafana_args(state="export", uid="dash1"),
            expect_success=False,
        )
        assert (
            result["msg"]
            == "state is export but all of the following are missing: path"
        )

    @pytest.mark.parametrize(
        "module_params, exclusive",
        [
            pytest.param({"uid": "a", "slug": "a"}, "uid|slug", id="uid_slug"),
            pytest.param(
                {"path": "/tmp/d.json", "dashboard_id": "1"},
                "path|dashboard_id",
                id="path_dashboard_id",
            ),
            pytest.param(
                {"org_id": 2, "org_name": "Main Org."},
                "org_id|org_name",
                id="org_id_org_name",
            ),
        ],
    )
    def test_mutually_exclusive(self, module_params, exclusive):
        result = run_module(
            grafana_dashboard.main,
            grafana_args(**module_params),
            expect_success=False,
        )
        assert result["msg"] == "parameters are mutually exclusive: " + exclusive


class TestGrafanaDashboardPresent(ModuleTestCase):
    def test_create_dashboard(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, status=404)
        api.route("POST", SAVE_PATH, {"uid": "dash1", "status": "success"})
        patch_fetch_url(api)

        result = run_module(grafana_dashboard.main, grafana_args(path=dashboard_file()))

        assert result == {
            "changed": True,
            "failed": False,
            "msg": "Dashboard My Dashboard created",
            "uid": "dash1",
        }
        save = api.sent("POST", SAVE_PATH)[0]
        assert save.body == {"dashboard": DASHBOARD, "folderId": 0}
        # Basic auth: fetch_url adds the Authorization header (force_basic_auth).
        assert save.headers == {"content-type": "application/json; charset=utf8"}

    def test_create_removes_dashboard_id(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, status=404)
        api.route("POST", SAVE_PATH, {"uid": "dash1"})
        patch_fetch_url(api)
        path = dashboard_file({"dashboard": dict(DASHBOARD, id=12), "overwrite": True})

        run_module(grafana_dashboard.main, grafana_args(path=path))

        save = api.sent("POST", SAVE_PATH)[0]
        assert "id" not in save.body["dashboard"]
        assert save.body["overwrite"] is True

    def test_create_with_uid_parameter(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", "/api/dashboards/uid/custom", status=404)
        api.route("POST", SAVE_PATH, {"uid": "custom"})
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main, grafana_args(path=dashboard_file(), uid="custom")
        )

        assert result["uid"] == "custom"
        assert api.sent("POST", SAVE_PATH)[0].body["dashboard"]["uid"] == "custom"

    def test_create_in_folder(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route(
            "GET",
            "/api/folders",
            [
                {"id": 3, "uid": "f1", "title": "Other"},
                {"id": 7, "uid": "f2", "title": "Ops"},
            ],
        )
        api.route("GET", DASH_PATH, status=404)
        api.route("POST", SAVE_PATH, {"uid": "dash1"})
        patch_fetch_url(api)

        run_module(
            grafana_dashboard.main, grafana_args(path=dashboard_file(), folder="Ops")
        )

        assert api.sent("POST", SAVE_PATH)[0].body["folderId"] == 7

    def test_create_in_subfolder(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route(
            "GET",
            "/api/folders?parentUid=parent",
            [{"id": 9, "uid": "sub", "title": "Sub"}],
        )
        api.route("GET", DASH_PATH, status=404)
        api.route("POST", SAVE_PATH, {"uid": "dash1"})
        patch_fetch_url(api)

        run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(), folder="sub", parent_folder="parent"),
        )

        assert api.sent("POST", SAVE_PATH)[0].body["folderId"] == 9

    def test_create_found_by_title(self, patch_fetch_url, dashboard_file):
        """Without a uid, the dashboard is looked up by title."""
        api = fake_grafana()
        api.route(
            "GET",
            "/api/search?folderIds=0&query=My+Dashboard&type=dash-db",
            [{"uid": "other", "title": "Other"}],
        )
        api.route("POST", SAVE_PATH, {"uid": "generated"})
        patch_fetch_url(api)
        path = dashboard_file({"title": "My Dashboard", "panels": []})

        result = run_module(grafana_dashboard.main, grafana_args(path=path))

        assert result["changed"] is True
        assert result["uid"] == "generated"

    def test_update_found_by_title(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route(
            "GET",
            "/api/search?folderIds=0&query=My+Dashboard&type=dash-db",
            [{"uid": "dash1", "title": "My Dashboard"}],
        )
        api.route("GET", DASH_PATH, EXISTING)
        api.route("POST", SAVE_PATH, {"uid": "dash1"})
        patch_fetch_url(api)
        path = dashboard_file({"title": "My Dashboard", "panels": []})

        result = run_module(grafana_dashboard.main, grafana_args(path=path))

        assert result["changed"] is True
        assert result["msg"] == "Dashboard My Dashboard updated"

    def test_search_fails(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route(
            "GET",
            "/api/search?folderIds=0&query=My+Dashboard&type=dash-db",
            status=500,
        )
        patch_fetch_url(api)
        path = dashboard_file({"title": "My Dashboard"})

        result = run_module(
            grafana_dashboard.main, grafana_args(path=path), expect_success=False
        )

        assert result["msg"].startswith(
            "error : Unable to search dashboard My Dashboard"
        )

    def test_dashboard_unchanged(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        patch_fetch_url(api)

        result = run_module(grafana_dashboard.main, grafana_args(path=dashboard_file()))

        assert result == {
            "changed": False,
            "failed": False,
            "msg": "Dashboard My Dashboard unchanged.",
            "uid": "dash1",
        }
        assert not api.sent("POST", SAVE_PATH)

    def test_update_dashboard(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        api.route("POST", SAVE_PATH, {"uid": "dash1", "status": "success"})
        patch_fetch_url(api)
        changed = dict(DASHBOARD, panels=[{"id": 1}])

        result = run_module(
            grafana_dashboard.main,
            grafana_args(
                path=dashboard_file(changed),
                overwrite=True,
                commit_message="Add a panel",
            ),
        )

        assert result == {
            "changed": True,
            "failed": False,
            "msg": "Dashboard My Dashboard updated",
            "uid": "dash1",
        }
        save = api.sent("POST", SAVE_PATH)[0].body
        assert save["overwrite"] is True
        assert save["message"] == "Add a panel"
        assert save["dashboard"]["panels"] == [{"id": 1}]

    def test_update_fails(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        api.route(
            "POST",
            SAVE_PATH,
            status=412,
            info={"body": json.dumps({"message": "version-mismatch"})},
        )
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(dict(DASHBOARD, panels=[{"id": 1}]))),
            expect_success=False,
        )

        assert result["msg"] == (
            "error : Unable to update the dashboard dash1 : version-mismatch (HTTP: 412)"
        )

    def test_create_fails(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, status=404)
        api.route("POST", SAVE_PATH, status=400)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file()),
            expect_success=False,
        )

        assert result["msg"].startswith(
            "error : Unable to create the new dashboard My Dashboard : 400"
        )

    def test_check_mode_create(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, status=404)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(), _ansible_check_mode=True),
        )

        assert result == {
            "changed": True,
            "failed": False,
            "msg": "Dashboard My Dashboard will be created",
        }
        assert not api.sent("POST", SAVE_PATH)

    def test_check_mode_update(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(
                path=dashboard_file(dict(DASHBOARD, title="New title")),
                _ansible_check_mode=True,
            ),
        )

        assert result == {
            "changed": True,
            "failed": False,
            "uid": "dash1",
            "msg": "Dashboard New title will be updated",
        }
        assert not api.sent("POST", SAVE_PATH)

    def test_download_from_url(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", "/public/dashboard.json", DASHBOARD)
        api.route("GET", DASH_PATH, status=404)
        api.route("POST", SAVE_PATH, {"uid": "dash1"})
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=GRAFANA_URL + "/public/dashboard.json"),
        )

        assert result["changed"] is True

    def test_download_from_grafana_com(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", DASH_PATH, status=404)
        api.route("POST", SAVE_PATH, {"uid": "dash1"})
        grafana_com = FakeGrafana(base_url="https://grafana.com")
        grafana_com.route("GET", "/api/dashboards/1860/revisions/2/download", DASHBOARD)

        def fetch_url(module, url, **kwargs):
            if url.startswith("https://grafana.com"):
                return grafana_com(module, url, **kwargs)
            return api(module, url, **kwargs)

        patch_fetch_url(fetch_url)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(dashboard_id="1860", dashboard_revision="2"),
        )

        assert result["changed"] is True
        assert grafana_com.calls() == [
            ("GET", "/api/dashboards/1860/revisions/2/download")
        ]

    def test_download_fails(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", "/public/dashboard.json", status=404)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=GRAFANA_URL + "/public/dashboard.json"),
            expect_success=False,
        )

        assert result["msg"].startswith(
            "error : Unable to download grafana dashboard from url "
            "https://grafana.example.com/public/dashboard.json"
        )

    def test_missing_file(self, tmp_path):
        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=str(tmp_path / "missing.json")),
            expect_success=False,
        )

        assert result["msg"].startswith("error : Can't load json file")

    def test_folder_not_found(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", "/api/folders", [{"id": 3, "uid": "f1", "title": "Other"}])
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(), folder="Ops"),
            expect_success=False,
        )

        assert result["msg"] == "error : Dashboard folder 'Ops' does not exist."

    def test_folder_lookup_fails(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", "/api/folders", status=500)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(), folder="Ops"),
            expect_success=False,
        )

        assert result["msg"] == (
            "error : Unable to query Grafana API for folders (name: Ops): 500"
        )

    def test_subfolder_needs_grafana_11(self, patch_fetch_url, dashboard_file):
        patch_fetch_url(fake_grafana(version="10.4.0"))

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(), folder="sub", parent_folder="parent"),
            expect_success=False,
        )

        assert result["msg"] == "Subfolder API is available starting Grafana v11"

    def test_dashboard_lookup_fails(self, patch_fetch_url, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, status=500)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file()),
            expect_success=False,
        )

        assert result["msg"].startswith("error : Unable to get dashboard dash1 :")

    def test_grafana_4_create_with_slug(self, patch_fetch_url, dashboard_file):
        api = fake_grafana(version="4.6.3")
        api.route("GET", "/api/dashboards/db/my-dashboard", status=404)
        api.route("POST", SAVE_PATH, {"slug": "my-dashboard"})
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(), slug="my-dashboard"),
        )

        assert result["changed"] is True
        assert result["uid"] == "my-dashboard"
        assert "folderId" not in api.sent("POST", SAVE_PATH)[0].body

    def test_grafana_4_update_with_slug_from_meta(
        self, patch_fetch_url, dashboard_file
    ):
        api = fake_grafana(version="4.6.3")
        api.route("GET", "/api/dashboards/db/my-dashboard", EXISTING)
        api.route("POST", SAVE_PATH, {"slug": "my-dashboard"})
        patch_fetch_url(api)
        path = dashboard_file(
            {
                "meta": {"slug": "my-dashboard"},
                "dashboard": dict(DASHBOARD, title="New"),
            }
        )

        result = run_module(grafana_dashboard.main, grafana_args(path=path))

        assert result["changed"] is True
        assert result["uid"] == "my-dashboard"

    def test_grafana_4_needs_slug(self, patch_fetch_url, dashboard_file):
        patch_fetch_url(fake_grafana(version="4.6.3"))

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file()),
            expect_success=False,
        )

        assert result["msg"] == "error : No slug found in JSON. Needed with Grafana < 5"


class TestGrafanaDashboardConnection(ModuleTestCase):
    def test_api_key(self, patch_fetch_url, dashboard_file):
        api = FakeGrafana()
        api.route("GET", "/api/frontend/settings", {"buildInfo": {"version": "11.0.0"}})
        api.route("GET", DASH_PATH, EXISTING)
        patch_fetch_url(api)
        module_args = {
            "url": GRAFANA_URL + "/",
            "grafana_api_key": "secret",
            "path": dashboard_file(),
        }

        result = run_module(grafana_dashboard.main, module_args)

        assert result["changed"] is False
        assert ("POST", "/api/user/using/1") not in api.calls()
        assert api.requests[0].headers["Authorization"] == "Bearer secret"

    def test_basic_auth_is_forced(self, mocker, dashboard_file):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        fetch_url = mocker.patch.object(grafana_dashboard, "fetch_url", side_effect=api)

        run_module(grafana_dashboard.main, grafana_args(path=dashboard_file()))

        module = fetch_url.call_args[0][0]
        assert module.params["force_basic_auth"] is True
        assert module.params["url_username"] == "admin"
        assert module.params["url_password"] == "admin"

    def test_organization_by_name(self, patch_fetch_url, dashboard_file):
        api = fake_grafana(org_id=4)
        api.route(
            "GET",
            "/api/user/orgs",
            [{"orgId": 1, "name": "Main Org."}, {"orgId": 4, "name": "Team Org"}],
        )
        api.route("GET", DASH_PATH, EXISTING)
        patch_fetch_url(api)

        run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(), org_name="Team Org"),
        )

        assert api.calls()[:2] == [
            ("GET", "/api/user/orgs"),
            ("POST", "/api/user/using/4"),
        ]

    def test_not_member_of_organization(self, patch_fetch_url, dashboard_file):
        api = FakeGrafana()
        api.route("GET", "/api/user/orgs", [{"orgId": 1, "name": "Main Org."}])
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(), org_name="Team Org"),
            expect_success=False,
        )

        assert result["msg"] == (
            "error : Current user isn't member of organization: Team Org"
        )

    def test_list_organizations_fails(self, patch_fetch_url, dashboard_file):
        api = FakeGrafana()
        api.route("GET", "/api/user/orgs", status=401)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file(), org_name="Team Org"),
            expect_success=False,
        )

        assert result["msg"].startswith(
            "error : Unable to retrieve users organizations"
        )

    def test_switch_organization_fails(self, patch_fetch_url, dashboard_file):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1", status=401)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file()),
            expect_success=False,
        )

        assert result["msg"].startswith("error : Unable to switch to organization 1")

    def test_version_lookup_fails(self, patch_fetch_url, dashboard_file):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1")
        api.route("GET", "/api/frontend/settings", status=500)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file()),
            expect_success=False,
        )

        assert result["msg"].startswith("error : Unable to get grafana version")

    def test_version_missing_from_settings(self, patch_fetch_url, dashboard_file):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1")
        api.route("GET", "/api/frontend/settings", {"buildInfo": {}})
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(path=dashboard_file()),
            expect_success=False,
        )

        assert result["msg"] == "error : 'version'"


class TestGrafanaDashboardAbsent(ModuleTestCase):
    def test_delete_dashboard(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        api.route("DELETE", DASH_PATH, {"title": "My Dashboard"})
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main, grafana_args(state="absent", uid="dash1")
        )

        assert result == {
            "changed": True,
            "failed": False,
            "msg": "Dashboard dash1 deleted",
            "uid": "dash1",
        }

    def test_delete_missing_dashboard(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", DASH_PATH, status=404)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main, grafana_args(state="absent", uid="dash1")
        )

        assert result == {
            "changed": False,
            "failed": False,
            "msg": "Dashboard dash1 does not exist.",
            "uid": "dash1",
        }
        assert not api.sent("DELETE", DASH_PATH)

    def test_delete_check_mode(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(state="absent", uid="dash1", _ansible_check_mode=True),
        )

        assert result["changed"] is True
        assert result["msg"] == "Dashboard dash1 will be deleted"
        assert not api.sent("DELETE", DASH_PATH)

    def test_delete_fails(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        api.route("DELETE", DASH_PATH, status=403)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(state="absent", uid="dash1"),
            expect_success=False,
        )

        assert result["msg"].startswith("error : Unable to update the dashboard dash1")

    def test_delete_needs_uid(self, patch_fetch_url):
        patch_fetch_url(fake_grafana())

        result = run_module(
            grafana_dashboard.main, grafana_args(state="absent"), expect_success=False
        )

        assert result["msg"] == "error : Can't delete dashboard : No uid specified %s"

    def test_grafana_4_delete_with_slug(self, patch_fetch_url):
        api = fake_grafana(version="4.6.3")
        api.route("GET", "/api/dashboards/db/my-dashboard", EXISTING)
        api.route("DELETE", "/api/dashboards/db/my-dashboard")
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main, grafana_args(state="absent", slug="my-dashboard")
        )

        assert result["changed"] is True
        assert result["uid"] == "my-dashboard"

    def test_grafana_4_delete_needs_slug(self, patch_fetch_url):
        patch_fetch_url(fake_grafana(version="4.6.3"))

        result = run_module(
            grafana_dashboard.main, grafana_args(state="absent"), expect_success=False
        )

        assert result["msg"] == "error : No slug parameter. Needed with grafana < 5"


class TestGrafanaDashboardExport(ModuleTestCase):
    def test_export_dashboard(self, patch_fetch_url, tmp_path):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        patch_fetch_url(api)
        path = str(tmp_path / "export.json")

        result = run_module(
            grafana_dashboard.main,
            grafana_args(state="export", uid="dash1", path=path),
        )

        assert result == {
            "changed": True,
            "failed": False,
            "msg": "Dashboard dash1 exported to %s" % path,
            "uid": "dash1",
        }
        with open(path) as f:
            assert json.load(f) == EXISTING

    def test_export_missing_dashboard(self, patch_fetch_url, tmp_path):
        api = fake_grafana()
        api.route("GET", DASH_PATH, status=404)
        patch_fetch_url(api)
        path = tmp_path / "export.json"

        result = run_module(
            grafana_dashboard.main,
            grafana_args(state="export", uid="dash1", path=str(path)),
        )

        assert result["changed"] is False
        assert result["msg"] == "Dashboard dash1 does not exist."
        assert not path.exists()

    def test_export_check_mode(self, patch_fetch_url, tmp_path):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        patch_fetch_url(api)
        path = tmp_path / "export.json"

        result = run_module(
            grafana_dashboard.main,
            grafana_args(
                state="export", uid="dash1", path=str(path), _ansible_check_mode=True
            ),
        )

        assert result["changed"] is True
        assert result["msg"] == "Dashboard dash1 will be exported to %s" % path
        assert not path.exists()

    def test_export_write_fails(self, patch_fetch_url, tmp_path):
        api = fake_grafana()
        api.route("GET", DASH_PATH, EXISTING)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(
                state="export", uid="dash1", path=str(tmp_path / "missing" / "d.json")
            ),
            expect_success=False,
        )

        assert result["msg"].startswith(
            "error : Can't export dashboard : Can't write json file"
        )

    def test_export_needs_uid(self, patch_fetch_url, tmp_path):
        patch_fetch_url(fake_grafana())

        result = run_module(
            grafana_dashboard.main,
            grafana_args(state="export", path=str(tmp_path / "d.json")),
            expect_success=False,
        )

        assert result["msg"] == "error : Can't export dashboard : No uid specified"

    def test_grafana_4_export_with_slug(self, patch_fetch_url, tmp_path):
        api = fake_grafana(version="4.6.3")
        api.route("GET", "/api/dashboards/db/my-dashboard", EXISTING)
        patch_fetch_url(api)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(
                state="export", slug="my-dashboard", path=str(tmp_path / "d.json")
            ),
        )

        assert result["uid"] == "my-dashboard"

    def test_grafana_4_export_needs_slug(self, patch_fetch_url, tmp_path):
        patch_fetch_url(fake_grafana(version="4.6.3"))

        result = run_module(
            grafana_dashboard.main,
            grafana_args(state="export", path=str(tmp_path / "d.json")),
            expect_success=False,
        )

        assert result["msg"] == "error : No slug parameter. Needed with grafana < 5"


@pytest.mark.parametrize(
    "payload, dashboard, changed",
    [
        pytest.param(
            {"dashboard": {"title": "A", "version": 1, "id": 1}, "folderId": 0},
            {"dashboard": {"title": "A", "version": 9, "id": 5}, "meta": {}},
            False,
            id="version_and_id_ignored",
        ),
        pytest.param(
            {"dashboard": {"title": "A"}, "folderId": 3, "meta": {"x": 1}},
            {"dashboard": {"title": "A"}, "meta": {"folderId": 3}},
            False,
            id="folder_from_meta",
        ),
        pytest.param(
            {"dashboard": {"title": "A"}, "folderId": 3},
            {"dashboard": {"title": "A"}, "folderId": 0, "meta": {}},
            True,
            id="moved_folder",
        ),
        pytest.param(
            {"dashboard": {"title": "B"}, "folderId": 0},
            {"dashboard": {"title": "A"}, "meta": {}},
            True,
            id="changed_title",
        ),
    ],
)
def test_is_grafana_dashboard_changed(payload, dashboard, changed):
    assert grafana_dashboard.is_grafana_dashboard_changed(payload, dashboard) is changed
