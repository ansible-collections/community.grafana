from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.modules.grafana_annotation_info import (
    main,
)
from ...common.grafana_mocks import FakeGrafana, grafana_args
from ...common.utils import ModuleTestCase, run_module


class TestAnnotationInfo(ModuleTestCase):
    def test_filtered(self, mocker):
        api = FakeGrafana().patch_client(mocker)
        api.route(
            "GET",
            "/api/annotations?type=annotation&from=1&to=9&dashboardUID=a%2Fb&panelId=2&tags=a&tags=b&tags=ansible_correlation%3Arun%253A1&limit=3",
            [dict(id=4, text="Done", time=2, tags=["ansible_correlation:run%3A1"])],
        )
        result = run_module(
            main,
            grafana_args(
                type="annotation",
                time_from=1,
                time_to=9,
                dashboard_uid="a/b",
                panel_id=2,
                tags=["b", "a"],
                correlation_key="run:1",
                limit=3,
            ),
        )
        assert not result["changed"]
        assert result["annotations"][0]["correlation_key"] == "run:1"

    def test_missing(self, mocker):
        api = FakeGrafana().patch_client(mocker)
        api.route("GET", "/api/annotations/1", status=404)
        assert run_module(main, grafana_args(annotation_id=1))["annotations"] == []

    @pytest.mark.parametrize(
        "params",
        [
            dict(time_from=1),
            dict(time_from=1, time_to=None),
            dict(time_from=None, time_to=2),
            dict(time_from=2, time_to=1),
            dict(type="unknown"),
            dict(type=None),
            dict(limit=0),
            dict(limit=10001),
            dict(annotation_id=1, tags=["x"]),
        ],
    )
    def test_invalid(self, params):
        run_module(main, grafana_args(**params), expect_success=False)

    def test_single(self, mocker):
        api = FakeGrafana().patch_client(mocker)
        api.route("GET", "/api/annotations/1", dict(id=1, text="Example", time=1))
        result = run_module(main, grafana_args(annotation_id=1))
        assert result["annotations"][0]["id"] == 1

    def test_order(self, mocker):
        api = FakeGrafana().patch_client(mocker)
        rows = [dict(id=i, time=10, text="Event") for i in (3, 1, 2)]
        api.route("GET", "/api/annotations?limit=100", rows)
        result = run_module(main, grafana_args())
        assert [row["id"] for row in result["annotations"]] == [3, 1, 2]

    @pytest.mark.parametrize(
        "kind, expected", [("alert", 1), ("annotation", 0), ("all", 1)]
    )
    def test_alert_by_id(self, mocker, kind, expected):
        api = FakeGrafana().patch_client(mocker)
        api.route("GET", "/api/annotations/1", dict(id=1, time=1, alertId=12))
        rows = run_module(main, grafana_args(annotation_id=1, type=kind))["annotations"]
        assert len(rows) == expected
        if rows:
            assert rows[0]["alert_id"] == 12
            assert rows[0]["alert_uid"] is None
            assert rows[0]["text"] == ""

    def test_alert_search(self, mocker):
        api = FakeGrafana().patch_client(mocker)
        alert = dict(
            id=2, time=1, alertUID="cpu", newState="Alerting", prevState="Normal"
        )
        api.route("GET", "/api/annotations?type=alert&limit=100", [alert])
        api.route(
            "GET",
            "/api/annotations?limit=100",
            [alert, dict(id=1, text="Deploy", time=1)],
        )
        row = run_module(main, grafana_args(type="alert"))["annotations"][0]
        assert row["alert_uid"] == "cpu"
        assert row["previous_state"] == "Normal"
        assert row["new_state"] == "Alerting"
        rows = run_module(main, grafana_args())["annotations"]
        assert [item["type"] for item in rows] == ["alert", "annotation"]
        assert rows[0] == row
        assert rows[1]["alert_id"] is None
