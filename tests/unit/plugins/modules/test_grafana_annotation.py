from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.modules.grafana_annotation import (
    main,
)
from ...common.grafana_mocks import FakeGrafana, grafana_args
from ...common.utils import ModuleTestCase, run_module

PATH = "/api/annotations"
ROW = dict(
    id=1, text="Deploy", time=123, tags=["b", "a", "ansible_correlation:run%3A1"]
)


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


class TestAnnotation(ModuleTestCase):
    def test_create_twice(self, api):
        for aid in (1, 2):
            api.route("POST", PATH, dict(id=aid))
            api.route("GET", f"{PATH}/{aid}", dict(ROW, id=aid))
        for aid in (1, 2):
            result = run_module(
                main,
                grafana_args(
                    text="Deploy", time=123, tags=["a", "b"], correlation_key="run:1"
                ),
            )
            assert result["changed"] and result["annotation"]["id"] == aid
            assert result["diff"] == {"before": None, "after": result["annotation"]}
        assert len(api.sent("POST", PATH)) == 2
        assert api.requests[0].body["tags"] == ["a", "b", "ansible_correlation:run%3A1"]

    def test_no_change(self, api):
        api.route("GET", PATH + "/1", ROW)
        result = run_module(main, grafana_args(annotation_id=1, tags=["a", "b", "b"]))
        assert not result["changed"]
        assert "diff" not in result
        assert len(api.requests) == 1

    def test_update(self, api):
        api.route("GET", PATH + "/1", ROW)
        api.route("PATCH", PATH + "/1", {})
        api.route("GET", PATH + "/1", dict(ROW, text="Done"))
        result = run_module(main, grafana_args(annotation_id=1, text="Done"))
        assert result["changed"]
        assert result["diff"]["before"]["text"] == "Deploy"
        assert result["annotation"]["text"] == "Done"
        assert api.requests[1].body == {"text": "Done"}
        assert result["msg"] == "Annotation 1 updated"

    @pytest.mark.parametrize(
        "params",
        [
            dict(text="Create"),
            dict(annotation_id=1, text="Update"),
            dict(annotation_id=1, state="absent"),
        ],
    )
    def test_check(self, api, params):
        api.route("GET", PATH + "/1", ROW)
        result = run_module(main, grafana_args(_ansible_check_mode=True, **params))
        assert result["changed"]
        assert all(r.method == "GET" for r in api.requests)

    def test_missing(self, api):
        api.route("GET", PATH + "/1", status=404)
        assert not run_module(main, grafana_args(annotation_id=1, state="absent"))[
            "changed"
        ]
        run_module(
            main,
            grafana_args(annotation_id=1, text="never create"),
            expect_success=False,
        )
        assert api.calls() == [("GET", PATH + "/1")] * 2

    @pytest.mark.parametrize(
        "params",
        [
            {},
            dict(state="absent"),
            dict(state="absent", annotation_id=None),
            dict(text=None, org_name="missing"),
            dict(text="Create", panel_id=1, dashboard_uid=None),
            dict(text=" "),
            dict(text="x", panel_id=1),
            dict(text="x", time=2, time_end=1),
            dict(annotation_id=0),
            dict(text="x", tags=["ansible_correlation:bad"]),
        ],
    )
    def test_invalid(self, api, params):
        run_module(main, grafana_args(**params), expect_success=False)
        assert not api.requests

    def test_delete(self, api):
        api.route("GET", PATH + "/1", ROW)
        api.route("DELETE", PATH + "/1", {})
        result = run_module(main, grafana_args(annotation_id=1, state="absent"))
        assert result["changed"] and result["annotation"] is None
        assert result["diff"]["before"]["id"] == 1
        assert result["diff"]["after"] is None
        assert len(api.sent("DELETE", PATH + "/1")) == 1

    def test_cannot_move(self, api):
        api.route("GET", PATH + "/1", ROW)
        result = run_module(
            main,
            grafana_args(annotation_id=1, dashboard_uid="other"),
            expect_success=False,
        )
        assert "Cannot change dashboard_uid" in result["msg"]
        assert len(api.requests) == 1

    def test_panel_create(self, api):
        api.route("POST", PATH, dict(id=1))
        api.route("GET", PATH + "/1", dict(ROW, dashboardUID="dashboard", panelId=5))
        run_module(
            main, grafana_args(text="Deploy", dashboard_uid="dashboard", panel_id=5)
        )
        assert api.requests[0].body["dashboardUID"] == "dashboard"
        assert api.requests[0].body["panelId"] == 5

    def test_wrong_organization(self, api):
        api.route("GET", "/api/user/orgs", [])
        error = run_module(
            main, grafana_args(org_name="missing", text="Deploy"), expect_success=False
        )
        assert "missing" in error["msg"]
        assert len(api.requests) == 1

    @pytest.mark.parametrize(
        "old_end, changes, expected_end",
        [
            (123, {"time": 200}, 200),
            (300, {"time": 200}, 300),
            (123, {"time_end": 300}, 300),
            (300, {"time": 200, "time_end": 200}, 200),
        ],
    )
    def test_update_times(self, api, old_end, changes, expected_end):
        api.route("GET", PATH + "/1", dict(ROW, timeEnd=old_end))
        result = run_module(
            main, grafana_args(annotation_id=1, _ansible_check_mode=True, **changes)
        )
        assert result["diff"]["before"]["time_end"] == old_end
        assert result["annotation"]["time_end"] == expected_end
        assert result["annotation"]["time"] == changes.get("time", 123)

    def test_start_after_existing_end(self, api):
        api.route("GET", PATH + "/1", dict(ROW, timeEnd=300))
        result = run_module(
            main, grafana_args(annotation_id=1, time=301), expect_success=False
        )
        assert "time_end cannot precede time" in result["msg"]
        assert api.calls() == [("GET", PATH + "/1")]

    def test_missing_after_write(self, api):
        api.route("POST", PATH, dict(id=123))
        api.route("GET", PATH + "/123", status=404)
        result = run_module(main, grafana_args(text="test"), expect_success=False)
        assert "123" in result["msg"]
        assert len(api.sent("POST", PATH)) == 1

    @pytest.mark.parametrize("state", ["present", "absent"])
    @pytest.mark.parametrize(
        "marker", [dict(alertUID="test"), dict(alertId=5), dict(newState="Alerting")]
    )
    def test_protect_alert(self, api, state, marker):
        api.route("GET", PATH + "/1", dict(id=1, **marker))
        result = run_module(
            main, grafana_args(state=state, annotation_id=1), expect_success=False
        )
        assert "Annotation 1 belongs to an alert" in result["msg"]
        assert api.calls() == [("GET", PATH + "/1")]
