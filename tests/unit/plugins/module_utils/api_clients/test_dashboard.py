from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils.api_clients._client import (
    GrafanaAPIError,
    GrafanaClient,
)
from ansible_collections.community.grafana.plugins.module_utils.api_clients._dashboard import (
    DashboardAPI,
    FolderAPI,
)
from ansible_collections.community.grafana.plugins.module_utils.models._dashboard import (
    ROOT_FOLDER_UID,
    Dashboard,
)

from ....common.grafana_mocks import (
    GRAFANA_PASSWORD,
    GRAFANA_URL,
    GRAFANA_USER,
    FakeGrafana,
)

SAVE_PATH = "/api/dashboards/db"
TOP_FOLDERS = "/api/folders?limit=1000&page=1"
SUBFOLDERS = "/api/folders?parentUid=parent&limit=1000&page=1"
ROOT = {"uid": ROOT_FOLDER_UID, "title": "General"}


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


@pytest.fixture
def client():
    return GrafanaClient(GRAFANA_URL, username=GRAFANA_USER, password=GRAFANA_PASSWORD)


@pytest.fixture
def dashboards(client):
    return DashboardAPI(client)


@pytest.fixture
def folders(client):
    return FolderAPI(client)


class TestSearchDashboards:
    @pytest.mark.parametrize(
        "kwargs, query",
        [
            pytest.param({}, "", id="all"),
            pytest.param({"query": "My Dash"}, "&query=My+Dash", id="query"),
            pytest.param(
                {"folder_uids": ["a", "b"]},
                "&folderUIDs=a&folderUIDs=b",
                id="folders",
            ),
            pytest.param({"tags": ["x", "y"]}, "&tag=x&tag=y", id="tags"),
            pytest.param({"query": "", "folder_uids": [], "tags": []}, "", id="empty"),
        ],
    )
    def test_query(self, api, dashboards, kwargs, query):
        path = "/api/search?type=dash-db%s&limit=5000&page=1" % query
        api.route("GET", path, [{"uid": "a"}])

        assert dashboards.search_dashboards(**kwargs) == [{"uid": "a"}]

    def test_every_page_is_read(self, api, dashboards, mocker):
        mocker.patch.object(DashboardAPI, "PAGE_SIZE", 1)
        api.route("GET", "/api/search?type=dash-db&limit=1&page=1", [{"uid": "a"}])
        api.route("GET", "/api/search?type=dash-db&limit=1&page=2", [])

        assert dashboards.search_dashboards() == [{"uid": "a"}]
        assert len(api.requests) == 2


class TestFindByTitle:
    def test_only_exact_titles(self, api, dashboards):
        exact = [{"uid": "a", "title": "Nodes"}, {"uid": "b", "title": "Nodes"}]
        others = [{"uid": "c", "title": "nodes"}, {"uid": "d", "title": "Nodes 2"}]
        api.route(
            "GET",
            "/api/search?type=dash-db&query=Nodes&limit=5000&page=1",
            exact + others,
        )

        assert dashboards.find_by_title("Nodes") == exact

    def test_in_folder(self, api, dashboards):
        api.route(
            "GET",
            "/api/search?type=dash-db&query=Nodes&folderUIDs=general&limit=5000&page=1",
            [],
        )

        assert dashboards.find_by_title("Nodes", ROOT_FOLDER_UID) == []


class TestSave:
    def test_create(self, api, dashboards):
        api.route("POST", SAVE_PATH, {"uid": "new"})
        model = {"title": "Nodes"}

        assert dashboards.save(model, "infra") == {"uid": "new"}
        assert api.requests[0].body == {
            "dashboard": {"title": "Nodes"},
            "folderUid": "infra",
            "overwrite": False,
        }

    def test_update_uses_existing_uid_and_version(self, api, dashboards):
        api.route("POST", SAVE_PATH, {"uid": "abc"})
        existing = Dashboard({"dashboard": {"uid": "abc", "version": 3}, "meta": {}})
        model = {"title": "Nodes", "uid": "other", "version": 9}

        dashboards.save(model, "", existing, "a message")

        assert api.requests[0].body == {
            "dashboard": {"title": "Nodes", "uid": "abc", "version": 3},
            "folderUid": "",
            "overwrite": False,
            "message": "a message",
        }
        # The caller's dashboard JSON is not changed.
        assert model == {"title": "Nodes", "uid": "other", "version": 9}

    def test_conflict_is_raised(self, api, dashboards):
        api.route("POST", SAVE_PATH, {"message": "version mismatch"}, status=412)

        with pytest.raises(GrafanaAPIError, match="version mismatch") as exc:
            dashboards.save({"title": "Nodes"}, "")

        assert exc.value.status == 412


class TestFolderList:
    def test_top_level(self, api, folders):
        api.route("GET", TOP_FOLDERS, [{"uid": "a", "title": "A"}])

        assert folders.list() == [{"uid": "a", "title": "A"}]

    def test_subfolders(self, api, folders):
        api.route("GET", SUBFOLDERS, [{"uid": "a", "title": "A"}])

        assert folders.list("parent") == [{"uid": "a", "title": "A"}]


class TestFolderGetByUid:
    def test_found(self, api, folders):
        api.route("GET", "/api/folders/a", {"uid": "a", "title": "A"})

        assert folders.get_by_uid("a") == {"uid": "a", "title": "A"}

    # Editors get 403 instead of 404 for a uid that does not exist.
    @pytest.mark.parametrize("status", [403, 404])
    def test_missing(self, api, folders, status):
        api.route("GET", "/api/folders/a", status=status)

        assert folders.get_by_uid("a") is None

    def test_other_errors_are_raised(self, api, folders):
        api.route("GET", "/api/folders/a", status=500)

        with pytest.raises(GrafanaAPIError):
            folders.get_by_uid("a")

    @pytest.mark.parametrize(
        "folder, found",
        [
            ({"uid": "a", "parentUid": "parent"}, True),
            ({"uid": "a", "parentUid": "other"}, False),
            ({"uid": "a"}, False),
        ],
    )
    def test_must_be_under_parent(self, api, folders, folder, found):
        api.route("GET", "/api/folders/a", folder)

        assert folders.get_by_uid("a", "parent") == (folder if found else None)


class TestFolderGetByName:
    def test_exact_title(self, api, folders):
        ops = {"uid": "a", "title": "Ops"}
        api.route("GET", TOP_FOLDERS, [{"uid": "b", "title": "ops"}, ops])

        assert folders.get_by_name("Ops") == ops

    @pytest.mark.parametrize(
        "parent, path, where",
        [
            (None, TOP_FOLDERS, ""),
            ("parent", SUBFOLDERS, " in the folder with uid parent"),
        ],
    )
    def test_missing(self, api, folders, parent, path, where):
        api.route("GET", path, [{"uid": "b", "title": "Other"}])

        with pytest.raises(GrafanaAPIError) as exc:
            folders.get_by_name("Ops", parent)

        assert exc.value.msg == "Dashboard folder 'Ops' does not exist" + where

    def test_ambiguous(self, api, folders):
        api.route(
            "GET",
            TOP_FOLDERS,
            [{"uid": "b", "title": "Ops"}, {"uid": "a", "title": "Ops"}],
        )

        with pytest.raises(GrafanaAPIError) as exc:
            folders.get_by_name("Ops")

        assert exc.value.msg == (
            "Several folders are named 'Ops' (uids: a, b). Use the folder uid instead."
        )


class TestFolderFind:
    @pytest.mark.parametrize("folder", [None, "", "  ", "general", "General"])
    def test_root(self, api, folders, folder):
        assert folders.find(folder) == ROOT
        assert folders.get_by_uid_or_name(folder) == ROOT_FOLDER_UID
        assert api.calls() == []

    @pytest.mark.parametrize("folder", ["General", "general"])
    def test_subfolder_titled_general(self, api, folders, folder):
        # Grafana answers a lookup of the uid "general" with the root folder.
        api.route("GET", "/api/folders/general", {"uid": "general"})
        api.route("GET", "/api/folders/General", status=404)
        api.route("GET", SUBFOLDERS, [{"uid": "sub", "title": folder}])

        assert folders.get_by_uid_or_name(folder, "parent") == "sub"

    def test_subfolder_titled_general_missing(self, api, folders):
        api.route("GET", "/api/folders/General", status=404)
        api.route("GET", SUBFOLDERS, [])

        with pytest.raises(GrafanaAPIError, match="in the folder with uid parent"):
            folders.find("General", "parent")

    def test_uid_is_tried_first(self, api, folders):
        api.route("GET", "/api/folders/ops", {"uid": "ops", "title": "Operations"})

        assert folders.find("ops")["title"] == "Operations"
        assert api.calls() == [("GET", "/api/folders/ops")]

    def test_title_after_uid(self, api, folders):
        api.route("GET", "/api/folders/My%20Ops", status=403)
        api.route("GET", TOP_FOLDERS, [{"uid": "a", "title": "My Ops"}])

        assert folders.get_by_uid_or_name("My Ops") == "a"

    def test_title_under_parent(self, api, folders):
        # The uid exists, but in another folder, so it is looked up as a title.
        api.route("GET", "/api/folders/ops", {"uid": "ops", "parentUid": "other"})
        api.route("GET", SUBFOLDERS, [{"uid": "a", "title": "ops"}])

        assert folders.get_by_uid_or_name("ops", "parent") == "a"

    def test_missing(self, api, folders):
        api.route("GET", "/api/folders/ops", status=404)
        api.route("GET", TOP_FOLDERS, [])

        with pytest.raises(GrafanaAPIError, match="'ops' does not exist"):
            folders.find("ops")


def test_get_uid_by_id(api, client):
    api.route(
        "GET",
        "/api/search?dashboardIds=7",
        [dict(id=8, uid="other"), dict(id=7, uid="target")],
    )
    api.route("GET", "/api/search?dashboardIds=9", [])
    dashboards = DashboardAPI(client)
    assert dashboards.get_uid_by_id(7) == "target"
    assert dashboards.get_uid_by_id(9) is None


def test_folder_path_override(api, folders):
    folder = {"uid": "ab", "title": "Ops", "parentUid": "parent"}
    api.route("GET", "/api/custom/ab", folder)
    api.route("GET", "/api/custom?parentUid=parent&limit=1000&page=1", [folder])
    assert folders.get_by_uid("ab", "parent", path="/api/custom") == folder
    assert folders.get_by_name("Ops", "parent", path="/api/custom") == folder
