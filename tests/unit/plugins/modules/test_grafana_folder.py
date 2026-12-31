from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.modules import grafana_folder

from ...common.grafana_mocks import (
    FakeGrafana,
    grafana_args,
    json_headers,
    mock_response,
)
from ...common.utils import ModuleTestCase, run_module

FOLDER = {"id": 1, "uid": "abc123", "title": "Team A"}
OTHER_FOLDER = {"id": 2, "uid": "def456", "title": "Team B"}


def folder_args(**params):
    params.setdefault("name", "Team A")
    return grafana_args(**params)


def fake_grafana(version="11.0.0", folders=None):
    """Grafana with the organization switch and version check routed."""
    api = FakeGrafana()
    api.route("POST", "/api/user/using/1")
    api.route("GET", "/api/health", {"version": version})
    if folders is not None:
        api.route("GET", "/api/folders", folders)
    return api


@pytest.fixture
def patch_fetch_url(mocker):
    def _patch(api):
        return mocker.patch.object(grafana_folder, "fetch_url", side_effect=api)

    return _patch


class TestGrafanaFolderModule(ModuleTestCase):
    def test_fails_without_name(self):
        result = run_module(grafana_folder.main, grafana_args(), expect_success=False)
        assert result["msg"] == "missing required arguments: name"

    def test_org_id_and_org_name_are_mutually_exclusive(self):
        result = run_module(
            grafana_folder.main,
            folder_args(org_id=2, org_name="Main Org."),
            expect_success=False,
        )
        assert result["msg"] == "parameters are mutually exclusive: org_id|org_name"

    def test_create_folder(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", "/api/folders", [])
        api.route("GET", "/api/folders", [FOLDER])
        api.route("POST", "/api/folders", FOLDER)
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args())

        assert result["changed"] is True
        assert result["folder"] == FOLDER
        create = api.sent("POST", "/api/folders")[0]
        assert create.body == {"title": "Team A", "uid": None, "parentUid": None}
        assert create.headers == json_headers()

    def test_create_subfolder(self, patch_fetch_url):
        subfolder = dict(FOLDER, parentUid="parent")
        api = fake_grafana()
        api.route("GET", "/api/folders?parentUid=parent", [])
        api.route("GET", "/api/folders?parentUid=parent", [subfolder])
        api.route("POST", "/api/folders", subfolder)
        patch_fetch_url(api)

        result = run_module(
            grafana_folder.main, folder_args(parent_uid="parent", uid="abc123")
        )

        assert result["changed"] is True
        assert result["folder"] == subfolder
        assert api.sent("POST", "/api/folders")[0].body == {
            "title": "Team A",
            "uid": "abc123",
            "parentUid": "parent",
        }

    def test_folder_already_exists(self, patch_fetch_url):
        api = fake_grafana(folders=[OTHER_FOLDER, FOLDER])
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args())

        assert result["changed"] is False
        assert result["folder"] == FOLDER
        assert not api.sent("POST", "/api/folders")

    def test_folder_matched_by_uid(self, patch_fetch_url):
        renamed = dict(FOLDER, title="Old title")
        api = fake_grafana(folders=[OTHER_FOLDER, renamed])
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args(uid="abc123"))

        assert result["changed"] is False
        assert result["folder"] == renamed

    def test_delete_folder(self, patch_fetch_url):
        api = fake_grafana(folders=[FOLDER])
        api.route("DELETE", "/api/folders/abc123", {"message": "Folder deleted"})
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args(state="absent"))

        assert result["changed"] is True
        assert result["message"] == {"message": "Folder deleted"}

    def test_delete_missing_folder(self, patch_fetch_url):
        api = fake_grafana(folders=[OTHER_FOLDER])
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args(state="absent"))

        assert result == {"changed": False, "message": "No folder found"}
        assert ("DELETE", "/api/folders/def456") not in api.calls()

    def test_no_folders_returned(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", "/api/folders", status=404)
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args(state="absent"))

        assert result["changed"] is False

    def test_api_key_skips_organization_switch(self, patch_fetch_url):
        api = FakeGrafana()
        api.route("GET", "/api/folders", [FOLDER])
        patch_fetch_url(api)
        module_args = {
            "url": "https://grafana.example.com/",
            "grafana_api_key": "secret",
            "name": "Team A",
            "skip_version_check": True,
        }

        result = run_module(grafana_folder.main, module_args)

        assert result["changed"] is False
        assert api.calls() == [("GET", "/api/folders")]
        assert api.requests[0].headers == {
            "Content-Type": "application/json",
            "Authorization": "Bearer secret",
        }

    def test_switches_to_organization_by_name(self, patch_fetch_url):
        api = FakeGrafana()
        api.route(
            "GET",
            "/api/user/orgs",
            [{"orgId": 1, "name": "Main Org."}, {"orgId": 4, "name": "Team Org"}],
        )
        api.route("POST", "/api/user/using/4")
        api.route("GET", "/api/folders", [FOLDER])
        patch_fetch_url(api)

        result = run_module(
            grafana_folder.main,
            folder_args(org_name="Team Org", skip_version_check=True),
        )

        assert result["changed"] is False
        assert api.calls()[:2] == [
            ("GET", "/api/user/orgs"),
            ("POST", "/api/user/using/4"),
        ]

    @pytest.mark.parametrize(
        "version, module_params, msg",
        [
            pytest.param(
                "4.6.0", {}, "folders API is available starting Grafana v5", id="v4"
            ),
            pytest.param(
                "10.4.0",
                {"parent_uid": "parent"},
                "Subfolder API is available starting Grafana v11",
                id="subfolder_v10",
            ),
        ],
    )
    def test_fails_with_old_grafana(self, patch_fetch_url, version, module_params, msg):
        patch_fetch_url(fake_grafana(version=version))

        result = run_module(
            grafana_folder.main, folder_args(**module_params), expect_success=False
        )

        assert result["msg"] == msg

    def test_fails_without_version(self, patch_fetch_url):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1")
        api.route("GET", "/api/health", {"database": "ok"})
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args(), expect_success=False)

        assert result["msg"] == "Failed to retrieve version from '/api/health'"

    @pytest.mark.parametrize(
        "status, msg",
        [
            pytest.param(
                401,
                "Unauthorized to perform action 'GET' on "
                "'https://grafana.example.com/api/folders'",
                id="401",
            ),
            pytest.param(403, "Permission Denied", id="403"),
            pytest.param(500, "Grafana folders API answered with HTTP 500", id="500"),
        ],
    )
    def test_fails_on_http_error(self, patch_fetch_url, status, msg):
        api = fake_grafana()
        api.route("GET", "/api/folders", status=status)
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args(), expect_success=False)

        assert result["msg"] == msg

    def test_fails_on_precondition_failed(self, mocker):
        def fetch_url(module, url, data=None, headers=None, method="GET"):
            if url.endswith("/api/folders") and method == "GET":
                return mock_response({"message": "version mismatch"}, status=412)
            if url.endswith("/api/health"):
                return mock_response({"version": "11.0.0"})
            return mock_response({})

        mocker.patch.object(grafana_folder, "fetch_url", side_effect=fetch_url)

        result = run_module(grafana_folder.main, folder_args(), expect_success=False)

        assert result["msg"] == "Grafana folders API answered with HTTP 412"
        assert result["body"] == {"message": "version mismatch"}

    def test_fails_with_error_body_on_server_error(self, patch_fetch_url):
        api = fake_grafana()
        api.route("GET", "/api/folders", {"message": "internal error"}, status=500)
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args(), expect_success=False)

        assert result["msg"] == "Grafana folders API answered with HTTP 500"
        assert result["body"] == {"message": "internal error"}

    def test_fails_with_connection_error_message(self, patch_fetch_url):
        err = "Request failed: <urlopen error [Errno -2] Name or service not known>"
        api = fake_grafana()
        api.route("GET", "/api/folders", status=-1, info={"msg": err})
        patch_fetch_url(api)

        result = run_module(grafana_folder.main, folder_args(), expect_success=False)

        assert result["msg"] == "Grafana folders API answered with HTTP -1"
        assert result["body"] == err
