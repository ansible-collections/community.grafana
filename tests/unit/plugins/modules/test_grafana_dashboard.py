from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json

import pytest

from ansible_collections.community.grafana.plugins.modules import grafana_dashboard

from ...common.grafana_mocks import (
    GRAFANA_URL,
    FakeGrafana,
    MockResponse,
    auth_header,
    grafana_args,
)
from ...common.utils import ModuleTestCase, run_module

MODEL = {"uid": "dash1", "title": "My Dashboard", "panels": []}
SAVE_PATH = "/api/dashboards/db"
DASH_PATH = "/api/dashboards/uid/dash1"
SEARCH_PATH = "/api/search?type=dash-db&query=My+Dashboard&limit=5000&page=1"
OPS = {"uid": "ops", "title": "Ops"}


def current_dashboard(folder=None, **model):
    """What Grafana returns for a dashboard created from MODEL."""
    folder = folder or {"uid": "", "title": "General"}
    return {
        "dashboard": dict(dict(MODEL, id=12, version=3), **model),
        "meta": {
            "url": "/d/dash1/my-dashboard",
            "folderUid": folder["uid"],
            "folderTitle": folder["title"],
            "provisioned": False,
        },
    }


def without(model, *keys):
    return {k: v for k, v in model.items() if k not in keys}


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


@pytest.fixture
def open_url(mocker):
    """The download of dashboard JSON, which returns MODEL."""
    return mocker.patch.object(
        grafana_dashboard, "open_url", return_value=MockResponse(json.dumps(MODEL))
    )


def route_create(api, uid="dash1", **model):
    """Route the lookup, save and second lookup of a new dashboard."""
    path = "/api/dashboards/uid/%s" % uid
    api.route("GET", path, status=404)
    api.route("POST", SAVE_PATH, {"uid": uid})
    api.route("GET", path, current_dashboard(uid=uid, version=1, **model))


class TestArguments(ModuleTestCase):
    @pytest.mark.parametrize(
        "args, message",
        [
            pytest.param(
                {"uid": "a"},
                "state is present but any of the following are missing: "
                "path, content, dashboard_id",
                id="present-source",
            ),
            pytest.param(
                {"state": "absent"},
                "state is absent but any of the following are missing: uid, title",
                id="absent-uid-or-title",
            ),
            pytest.param(
                {"state": "export", "uid": "a"},
                "state is export but all of the following are missing: path",
                id="export-path",
            ),
            pytest.param(
                {"state": "export", "path": "/tmp/x"},
                "state is export but any of the following are missing: uid, title",
                id="export-uid-or-title",
            ),
            pytest.param(
                {"path": "/tmp/x", "content": {}, "dashboard_id": "1"},
                "parameters are mutually exclusive: path|content|dashboard_id",
                id="sources",
            ),
            pytest.param(
                {"content": {}, "org_id": 2, "org_name": "A"},
                "parameters are mutually exclusive: org_id|org_name",
                id="org",
            ),
            pytest.param(
                {"content": MODEL, "parent_folder": "p"},
                "missing parameter(s) required by 'parent_folder': folder",
                id="parent-folder",
            ),
            pytest.param(
                {"content": MODEL, "timeout": 0},
                "timeout must be at least 1 second, not 0",
                id="timeout",
            ),
        ],
    )
    def test_invalid_options(self, api, args, message):
        result = run_module(
            grafana_dashboard.main, grafana_args(**args), expect_success=False
        )

        assert result["msg"] == message
        assert api.calls() == []


class TestSource(ModuleTestCase):
    """Where the dashboard JSON comes from, and the checks on it."""

    def saved(self, api, **args):
        """Create the dashboard, and return the dashboard JSON that was sent."""
        result = run_module(grafana_dashboard.main, grafana_args(**args))
        assert result["changed"] is True
        return api.sent("POST", SAVE_PATH)[0].body["dashboard"]

    def fail(self, **args):
        return run_module(
            grafana_dashboard.main, grafana_args(**args), expect_success=False
        )

    @pytest.mark.parametrize("content", [MODEL, json.dumps(MODEL)], ids=["dict", "str"])
    def test_content(self, api, content):
        route_create(api)

        assert self.saved(api, content=content) == MODEL

    def test_file(self, api, tmp_path):
        path = tmp_path / "dashboard.json"
        path.write_text(json.dumps(dict(MODEL, title="Café")), encoding="utf-8")
        route_create(api)

        assert self.saved(api, path=str(path))["title"] == "Café"

    def test_url_without_credentials(self, api, open_url):
        route_create(api)
        url = "https://example.com/dashboard.json"

        saved = self.saved(
            api, path=url, validate_certs=False, use_proxy=False, timeout=30
        )

        assert saved == MODEL
        # Exactly these arguments, so no Grafana credentials.
        open_url.assert_called_once_with(
            url, method="GET", validate_certs=False, use_proxy=False, timeout=30
        )

    @pytest.mark.parametrize(
        "args, revision", [({}, 1), ({"dashboard_revision": "37"}, 37)]
    )
    def test_grafana_com(self, api, open_url, args, revision):
        route_create(api)

        assert self.saved(api, dashboard_id="1860", **args) == MODEL
        assert open_url.call_args.args == (
            "https://grafana.com/api/dashboards/1860/revisions/%d/download" % revision,
        )

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param(
                {"dashboard": dict(MODEL, id=5, version=8), "meta": {"slug": "x"}},
                id="api-export",
            ),
            pytest.param(dict(MODEL, id=5, version=8), id="managed-fields"),
            pytest.param(
                {
                    "apiVersion": "dashboard.grafana.app/v1beta1",
                    "kind": "Dashboard",
                    "metadata": {"name": "dash1"},
                    "spec": without(MODEL, "uid"),
                },
                id="resource",
            ),
            pytest.param(
                {
                    "apiVersion": "dashboard.grafana.app/v0alpha1",
                    "metadata": {"name": "other"},
                    "spec": MODEL,
                },
                id="resource-with-uid",
            ),
        ],
    )
    def test_formats(self, api, content):
        route_create(api)

        assert self.saved(api, content=content) == MODEL

    def test_uid_and_title_options_win(self, api):
        route_create(api, uid="custom")

        saved = self.saved(api, content=MODEL, uid="custom", title="Renamed")

        assert saved == dict(MODEL, uid="custom", title="Renamed")

    def test_file_missing(self, api, tmp_path):
        path = str(tmp_path / "missing.json")

        result = self.fail(path=path)

        assert result["msg"].startswith("Unable to read the dashboard file " + path)

    def test_download_fails(self, api, open_url):
        open_url.side_effect = OSError("no route to host")

        assert self.fail(path="http://example.com/d.json")["msg"] == (
            "Unable to download the dashboard from http://example.com/d.json: "
            "no route to host"
        )

    def test_download_is_not_json(self, api, open_url):
        open_url.return_value = MockResponse("<html>")

        assert self.fail(path="http://example.com/d.json")["msg"].startswith(
            "The dashboard from http://example.com/d.json is not valid JSON: "
        )

    @pytest.mark.parametrize(
        "content, message",
        [
            ("{nope", "The dashboard from the content option is not valid JSON"),
            ("[1]", "The dashboard JSON must be an object, not a list."),
            ({"uid": "a"}, "The dashboard JSON has no title."),
            ({"title": "  "}, "The dashboard JSON has no title."),
            ({"uid": 83, "title": "A"}, "has a uid that is not a string: 83."),
            (
                {"apiVersion": "dashboard.grafana.app/v2", "spec": {"title": "A"}},
                "apiVersion dashboard.grafana.app/v2, which this module does not",
            ),
            (
                {"apiVersion": "dashboard.grafana.app/v1", "kind": "Dashboard"},
                "apiVersion dashboard.grafana.app/v1, which this module does not",
            ),
        ],
    )
    def test_invalid_json(self, api, content, message):
        assert message in self.fail(content=content)["msg"]
        assert api.calls() == []

    def test_file_is_not_utf8(self, api, tmp_path):
        path = tmp_path / "dashboard.json"
        path.write_bytes(b'{"title": "caf\xe9"}')

        assert self.fail(path=str(path))["msg"].startswith(
            "Unable to read the dashboard file %s: 'utf-8' codec" % path
        )

    def test_download_is_not_utf8(self, api, open_url):
        open_url.return_value = MockResponse(b'{"title": "caf\xe9"}')

        assert self.fail(path="http://example.com/d.json")["msg"].startswith(
            "Unable to download the dashboard from http://example.com/d.json: "
            "'utf-8' codec"
        )

    def test_empty_dashboard_id(self, api):
        assert "dashboard_id" in self.fail(dashboard_id="")["msg"]


class TestInputs(ModuleTestCase):
    """The inputs option, checked through the result of a check mode create."""

    def model(self, api, model, **args):
        api.route("GET", DASH_PATH, status=404)
        result = run_module(
            grafana_dashboard.main,
            grafana_args(
                content=dict(MODEL, **model), _ansible_check_mode=True, **args
            ),
        )
        return result["dashboard"]["model"]

    def test_not_set_keeps_placeholders(self, api):
        model = {"__inputs": [{"name": "DS"}], "ds": "${DS}"}

        assert self.model(api, model) == dict(MODEL, **model)

    def test_replaced_everywhere(self, api):
        model = self.model(
            api,
            {
                "__inputs": [{"name": "DS"}, {"name": "HOST", "value": "web1"}],
                "panels": [{"ds": {"uid": "${DS}"}, "expr": "up{h='${HOST}'}/${DS}"}],
                "other": "${UNKNOWN} $DS",
            },
            inputs={"DS": 'a"b\\c'},
        )

        assert model == dict(
            MODEL,
            panels=[{"ds": {"uid": 'a"b\\c'}, "expr": "up{h='web1'}/a\"b\\c"}],
            other="${UNKNOWN} $DS",
        )

    def test_given_value_replaces_default(self, api):
        model = self.model(
            api,
            {"__inputs": [{"name": "HOST", "value": "web1"}], "h": "${HOST}"},
            inputs={"HOST": "web2"},
        )

        assert model["h"] == "web2"

    def test_values_that_are_not_strings(self, api):
        model = self.model(
            api,
            {
                "__inputs": [{"name": "ON"}, {"name": "OFF", "value": False}],
                "expr": 'up{on="${ON}",off="${OFF}",port="${PORT}"}',
            },
            inputs={"ON": True, "PORT": 9100},
        )

        assert model["expr"] == 'up{on="true",off="false",port="9100"}'

    def test_empty_inputs_use_defaults(self, api):
        model = self.model(
            api,
            {"__inputs": [{"name": "HOST", "value": ""}, {}], "h": "<${HOST}>"},
            inputs={},
        )

        assert model == dict(MODEL, h="<>")

    def test_undeclared_input_warns(self, api, mocker):
        warn = mocker.patch.object(grafana_dashboard.AnsibleModule, "warn")

        model = self.model(api, {"h": "${HOST}"}, inputs={"HOST": "web1"})

        assert model["h"] == "web1"
        warn.assert_called_once()
        assert warn.call_args.args[0].endswith("where they appear: HOST")

    def test_missing_value_fails(self, api):
        content = dict(MODEL, __inputs=[{"name": "B"}, {"name": "A"}, {"name": "C"}])

        result = run_module(
            grafana_dashboard.main,
            grafana_args(content=content, inputs={"C": "x"}),
            expect_success=False,
        )

        assert result["msg"] == (
            "The dashboard declares inputs that have no value: A, B. "
            "Set them in the inputs option."
        )

    def test_no_inputs_at_all(self, api):
        assert self.model(api, {"h": "${HOST}"}, inputs={}) == dict(MODEL, h="${HOST}")

    def test_value_that_looks_like_a_placeholder(self, api):
        model = self.model(
            api,
            {"__inputs": [{"name": "A"}, {"name": "B"}], "a": "${A}"},
            inputs={"A": "${B}", "B": "b"},
        )

        assert model["a"] == "${B}"


class TestPresent(ModuleTestCase):
    def test_create(self, api):
        route_create(api)

        result = run_module(grafana_dashboard.main, grafana_args(content=MODEL))

        assert result["changed"] is True
        assert result["msg"] == "Dashboard My Dashboard created"
        assert result["uid"] == "dash1"
        assert result["dashboard"]["id"] == 12
        assert result["dashboard"]["version"] == 1
        assert result["diff"]["before"] is None
        assert result["diff"]["after"]["model"] == MODEL
        assert api.calls() == [
            ("GET", DASH_PATH),
            ("POST", SAVE_PATH),
            ("GET", DASH_PATH),
        ]
        assert api.sent("POST", SAVE_PATH)[0].body == {
            "dashboard": MODEL,
            "folderUid": "",
            "overwrite": False,
        }

    def test_create_without_uid(self, api):
        api.route("GET", SEARCH_PATH, [{"uid": "x", "title": "My Dashboard 2"}])
        api.route("POST", SAVE_PATH, {"uid": "dash1"})
        api.route("GET", DASH_PATH, current_dashboard())
        model = without(MODEL, "uid")

        result = run_module(grafana_dashboard.main, grafana_args(content=model))

        assert result["changed"] is True
        assert result["uid"] == "dash1"
        assert api.sent("POST", SAVE_PATH)[0].body["dashboard"] == model

    def test_create_in_folder(self, api):
        api.route("GET", "/api/folders/ops", OPS)
        route_create(api)

        run_module(grafana_dashboard.main, grafana_args(content=MODEL, folder="ops"))

        assert api.sent("POST", SAVE_PATH)[0].body["folderUid"] == "ops"

    def test_create_in_subfolder_by_title(self, api):
        api.route("GET", "/api/folders/Ops", status=404)
        api.route("GET", "/api/folders?parentUid=top&limit=1000&page=1", [OPS])
        route_create(api)

        run_module(
            grafana_dashboard.main,
            grafana_args(content=MODEL, folder="Ops", parent_folder="top"),
        )

        assert api.sent("POST", SAVE_PATH)[0].body["folderUid"] == "ops"

    def test_folder_missing_fails(self, api):
        api.route("GET", "/api/folders/Ops", status=404)
        api.route("GET", "/api/folders?limit=1000&page=1", [])

        result = run_module(
            grafana_dashboard.main,
            grafana_args(content=MODEL, folder="Ops"),
            expect_success=False,
        )

        assert result["msg"] == "Dashboard folder 'Ops' does not exist"

    def test_create_check_mode(self, api):
        api.route("GET", SEARCH_PATH, [])

        result = run_module(
            grafana_dashboard.main,
            grafana_args(content=without(MODEL, "uid"), _ansible_check_mode=True),
        )

        assert result["changed"] is True
        assert result["uid"] is None
        assert result["dashboard"]["title"] == "My Dashboard"
        assert result["dashboard"]["folderTitle"] == "General"
        assert api.calls() == [("GET", SEARCH_PATH)]

    @pytest.mark.parametrize("args", [{}, {"folder": "General"}, {"folder": ""}])
    def test_unchanged(self, api, args):
        api.route("GET", DASH_PATH, current_dashboard())

        result = run_module(grafana_dashboard.main, grafana_args(content=MODEL, **args))

        assert result["changed"] is False
        assert result["msg"] == "Dashboard My Dashboard unchanged"
        assert result["uid"] == "dash1"
        assert result["dashboard"]["version"] == 3
        assert "diff" not in result
        assert api.calls() == [("GET", DASH_PATH)]

    def test_unchanged_found_by_title(self, api):
        api.route("GET", SEARCH_PATH, [{"uid": "dash1", "title": "My Dashboard"}])
        api.route("GET", DASH_PATH, current_dashboard())

        result = run_module(
            grafana_dashboard.main, grafana_args(content=without(MODEL, "uid"))
        )

        assert result["changed"] is False
        assert result["uid"] == "dash1"

    @pytest.mark.parametrize("uid", [None, ""])
    def test_unchanged_with_an_empty_uid(self, api, uid):
        api.route("GET", SEARCH_PATH, [{"uid": "dash1", "title": "My Dashboard"}])
        api.route("GET", DASH_PATH, current_dashboard())

        result = run_module(
            grafana_dashboard.main,
            grafana_args(content=dict(MODEL, uid=uid), _ansible_check_mode=True),
        )

        assert result["changed"] is False
        assert result["uid"] == "dash1"

    def test_update(self, api):
        api.route("GET", DASH_PATH, current_dashboard(OPS, title="Old"))
        api.route("POST", SAVE_PATH, {"uid": "dash1"})
        api.route("GET", DASH_PATH, current_dashboard(OPS, version=4))

        result = run_module(
            grafana_dashboard.main,
            grafana_args(content=MODEL, commit_message="Rename it"),
        )

        assert result["changed"] is True
        assert result["msg"] == "Dashboard My Dashboard updated"
        assert result["dashboard"]["version"] == 4
        assert result["diff"]["before"]["title"] == "Old"
        assert result["diff"]["after"]["title"] == "My Dashboard"
        body = api.sent("POST", SAVE_PATH)[0].body
        # The version that was read, so that Grafana can detect a conflict.
        assert body["dashboard"] == dict(MODEL, id=12, version=3)
        # Without the folder option, the dashboard stays where it is.
        assert body["folderUid"] == "ops"
        assert body["overwrite"] is False
        assert body["message"] == "Rename it"

    def test_update_with_managed_fields_in_the_source(self, api):
        api.route("GET", DASH_PATH, current_dashboard(OPS, title="Old"))
        api.route("POST", SAVE_PATH, {"uid": "dash1"})
        api.route("GET", DASH_PATH, current_dashboard(OPS, version=4))

        run_module(
            grafana_dashboard.main,
            grafana_args(content=dict(MODEL, id=123, version=7)),
        )

        # The id and version of the source are replaced by Grafana's own.
        body = api.sent("POST", SAVE_PATH)[0].body
        assert body["dashboard"] == dict(MODEL, id=12, version=3)

    @pytest.mark.parametrize(
        "current, folder, sent",
        [
            pytest.param(None, "ops", "ops", id="to-folder"),
            pytest.param(OPS, "General", "", id="to-root"),
        ],
    )
    def test_move(self, api, current, folder, sent):
        api.route("GET", "/api/folders/ops", OPS)
        api.route("GET", DASH_PATH, current_dashboard(current))
        api.route("POST", SAVE_PATH, {"uid": "dash1"})

        result = run_module(
            grafana_dashboard.main, grafana_args(content=MODEL, folder=folder)
        )

        assert result["changed"] is True
        assert api.sent("POST", SAVE_PATH)[0].body["folderUid"] == sent

    def test_update_check_mode(self, api):
        api.route("GET", DASH_PATH, current_dashboard(title="Old"))

        result = run_module(
            grafana_dashboard.main,
            grafana_args(content=MODEL, _ansible_check_mode=True),
        )

        assert result["changed"] is True
        assert result["dashboard"]["title"] == "My Dashboard"
        assert result["dashboard"]["version"] == 4
        assert api.calls() == [("GET", DASH_PATH)]

    def test_title_is_ambiguous(self, api):
        hits = [{"uid": uid, "title": "My Dashboard"} for uid in ("a", "b")]
        api.route("GET", SEARCH_PATH, hits)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(content=without(MODEL, "uid")),
            expect_success=False,
        )

        assert result["msg"] == (
            "Several dashboards are titled 'My Dashboard'. "
            "Set the uid option, or the folder option, to choose one."
        )
        assert result["uids"] == ["a", "b"]

    def test_title_is_ambiguous_in_folder(self, api):
        hits = [{"uid": uid, "title": "My Dashboard"} for uid in ("a", "b")]
        api.route("GET", "/api/folders/ops", OPS)
        api.route("GET", SEARCH_PATH.replace("&limit", "&folderUIDs=ops&limit"), hits)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(content=without(MODEL, "uid"), folder="ops"),
            expect_success=False,
        )

        assert result["msg"] == (
            "Several dashboards are titled 'My Dashboard' in folder 'ops'. "
            "Set the uid option to choose one."
        )

    def test_save_conflict_fails(self, api):
        api.route("GET", DASH_PATH, current_dashboard(title="Old"))
        api.route("POST", SAVE_PATH, {"message": "version mismatch"}, status=412)

        result = run_module(
            grafana_dashboard.main, grafana_args(content=MODEL), expect_success=False
        )

        assert result["status"] == 412
        assert result["msg"].endswith(": version mismatch")

    def test_removed_after_save_fails(self, api):
        api.route("GET", DASH_PATH, status=404)
        api.route("POST", SAVE_PATH, {"uid": "dash1"})

        result = run_module(
            grafana_dashboard.main, grafana_args(content=MODEL), expect_success=False
        )

        assert result["msg"] == (
            "Dashboard My Dashboard was saved, but it was removed before it could "
            "be read back."
        )
        assert result["uid"] == "dash1"
        # The real fail_json can only return plain data.
        assert json.loads(json.dumps(result["dashboard"]))["model"] == MODEL

    def test_read_after_save_fails(self, api):
        api.route("GET", DASH_PATH, status=404)
        api.route("GET", DASH_PATH, status=403)
        api.route("POST", SAVE_PATH, {"uid": "dash1"})

        result = run_module(
            grafana_dashboard.main, grafana_args(content=MODEL), expect_success=False
        )

        # Reported as it is, not as a removed dashboard.
        assert result["status"] == 403
        assert "Permission denied" in result["msg"]

    def test_lookup_fails(self, api):
        api.route("GET", DASH_PATH, status=500)

        result = run_module(
            grafana_dashboard.main, grafana_args(content=MODEL), expect_success=False
        )

        assert result["status"] == 500


class TestAbsent(ModuleTestCase):
    def test_delete_by_uid(self, api):
        api.route("GET", DASH_PATH, current_dashboard())
        api.route("DELETE", DASH_PATH)

        result = run_module(
            grafana_dashboard.main, grafana_args(state="absent", uid="dash1")
        )

        assert result["changed"] is True
        assert result["msg"] == "Dashboard My Dashboard deleted"
        assert result["uid"] == "dash1"
        assert result["dashboard"] is None
        assert result["diff"]["before"]["uid"] == "dash1"
        assert result["diff"]["after"] is None
        assert len(api.sent("DELETE", DASH_PATH)) == 1

    def test_delete_by_title(self, api):
        api.route("GET", SEARCH_PATH, [{"uid": "dash1", "title": "My Dashboard"}])
        api.route("GET", DASH_PATH, current_dashboard())
        api.route("DELETE", DASH_PATH)

        result = run_module(
            grafana_dashboard.main, grafana_args(state="absent", name="My Dashboard")
        )

        assert result["changed"] is True
        assert len(api.sent("DELETE", DASH_PATH)) == 1

    def test_delete_check_mode(self, api):
        api.route("GET", DASH_PATH, current_dashboard())

        result = run_module(
            grafana_dashboard.main,
            grafana_args(state="absent", uid="dash1", _ansible_check_mode=True),
        )

        assert result["changed"] is True
        assert api.calls() == [("GET", DASH_PATH)]

    @pytest.mark.parametrize(
        "args, label, uid",
        [
            ({"uid": "dash1"}, "with uid dash1", "dash1"),
            ({"title": "My Dashboard"}, "My Dashboard", None),
        ],
    )
    def test_missing(self, api, args, label, uid):
        api.route("GET", DASH_PATH, status=404)
        api.route("GET", SEARCH_PATH, [])

        result = run_module(
            grafana_dashboard.main, grafana_args(state="absent", **args)
        )

        assert result["changed"] is False
        assert result["msg"] == "Dashboard %s does not exist." % label
        assert result["uid"] == uid
        assert result["dashboard"] is None

    def test_delete_fails(self, api):
        api.route("GET", DASH_PATH, current_dashboard())
        api.route("DELETE", DASH_PATH, status=403)

        result = run_module(
            grafana_dashboard.main,
            grafana_args(state="absent", uid="dash1"),
            expect_success=False,
        )

        assert result["status"] == 403
        assert result["method"] == "DELETE"


class TestExport(ModuleTestCase):
    def export(self, path, expect_success=True, **args):
        return run_module(
            grafana_dashboard.main,
            grafana_args(state="export", uid="dash1", path=str(path), **args),
            expect_success=expect_success,
        )

    @pytest.mark.parametrize("before", [None, "{}", "not json"])
    def test_export(self, api, tmp_path, before):
        api.route("GET", DASH_PATH, current_dashboard())
        path = tmp_path / "export.json"
        if before is not None:
            path.write_text(before)

        result = self.export(path)

        assert result["changed"] is True
        assert result["msg"] == "Dashboard My Dashboard exported to %s" % path
        assert result["uid"] == "dash1"
        assert result["dashboard"]["title"] == "My Dashboard"
        assert json.loads(path.read_text()) == current_dashboard()

    def test_already_exported(self, api, tmp_path):
        api.route("GET", DASH_PATH, current_dashboard())
        path = tmp_path / "export.json"
        path.write_text(json.dumps(current_dashboard()))

        result = self.export(path)

        assert result["changed"] is False
        assert result["msg"] == ("Dashboard My Dashboard already exported to %s" % path)

    def test_check_mode(self, api, tmp_path):
        api.route("GET", DASH_PATH, current_dashboard())
        path = tmp_path / "export.json"

        result = self.export(path, _ansible_check_mode=True)

        assert result["changed"] is True
        assert not path.exists()

    def test_missing_dashboard(self, api, tmp_path):
        api.route("GET", DASH_PATH, status=404)
        path = tmp_path / "export.json"

        result = self.export(path)

        assert result["changed"] is False
        assert result["msg"] == "Dashboard with uid dash1 does not exist."
        assert result["dashboard"] is None
        assert not path.exists()

    def test_follows_symlink(self, api, tmp_path):
        api.route("GET", DASH_PATH, current_dashboard())
        target = tmp_path / "target.json"
        target.write_text("{}")
        path = tmp_path / "export.json"
        path.symlink_to(target)

        self.export(path)

        assert path.is_symlink()
        assert json.loads(target.read_text()) == current_dashboard()

    def test_directory_path_fails(self, api, tmp_path):
        api.route("GET", DASH_PATH, current_dashboard())

        result = self.export(tmp_path, expect_success=False)

        assert result["msg"].startswith("Unable to write %s: " % tmp_path)

    def test_unwritable_path_fails(self, api, tmp_path):
        api.route("GET", DASH_PATH, current_dashboard())
        path = tmp_path / "missing" / "export.json"

        result = self.export(path, expect_success=False)

        assert result["msg"].startswith("Unable to write %s: " % path)


class TestConnection(ModuleTestCase):
    def test_basic_auth_and_org(self, api):
        api.route("GET", DASH_PATH, current_dashboard())

        run_module(grafana_dashboard.main, grafana_args(content=MODEL, org_id=2))

        assert api.requests[0].headers["Authorization"] == auth_header()
        assert api.requests[0].headers["X-Grafana-Org-Id"] == 2

    def test_org_name(self, api):
        api.route("GET", "/api/user/orgs", [{"orgId": 4, "name": "Team"}])
        api.route("GET", DASH_PATH, current_dashboard())

        run_module(grafana_dashboard.main, grafana_args(content=MODEL, org_name="Team"))

        assert api.requests[1].headers["X-Grafana-Org-Id"] == 4

    def test_api_key(self, api):
        api.route("GET", DASH_PATH, current_dashboard())

        run_module(
            grafana_dashboard.main,
            {"url": GRAFANA_URL, "grafana_api_key": "token", "content": MODEL},
        )

        assert api.requests[0].headers["Authorization"] == "Bearer token"
        assert "X-Grafana-Org-Id" not in api.requests[0].headers
