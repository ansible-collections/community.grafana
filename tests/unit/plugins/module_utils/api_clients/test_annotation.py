from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils.api_clients import (
    _annotation,
)
from ansible_collections.community.grafana.plugins.module_utils.api_clients._client import (
    GrafanaAPIError,
    GrafanaClient,
)
from ....common.grafana_mocks import FakeGrafana, GRAFANA_URL


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


@pytest.fixture
def annotations():
    return _annotation.AnnotationAPI(GrafanaClient(GRAFANA_URL, api_key="token"))


def test_dashboard_uid(api, annotations):
    api.route(
        "GET",
        "/api/annotations/3",
        dict(id=3, text="hello", time=1, dashboardId=7, dashboardUID=None),
    )
    api.route("GET", "/api/search?dashboardIds=7", [dict(id=7, uid="abc")])
    assert annotations.get(3)["dashboard_uid"] == "abc"
    assert api.requests[0].headers["Authorization"] == "Bearer token"


def test_search_limit(api, annotations):
    rows = [dict(id=i, time=1, text="hello") for i in range(1, 102)]
    path = "/api/annotations?type=annotation&limit="
    api.route("GET", path + "100", rows[:100])
    api.route("GET", path + "200", rows)
    assert [a["id"] for a in annotations.search({})] == list(range(1, 102))


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_retries(api, annotations, mocker, status):
    sleep = mocker.patch.object(_annotation, "sleep")
    api.route("GET", "/api/annotations/3", status=status)
    with pytest.raises(GrafanaAPIError):
        annotations.get(3)
    assert len(api.requests) == 3
    assert sleep.call_args_list == [mocker.call(1), mocker.call(2)]


@pytest.mark.parametrize("status", [401, 403])
def test_denied(api, annotations, status):
    api.route("GET", "/api/annotations/3", status=status)
    with pytest.raises(GrafanaAPIError) as error:
        annotations.get(3)
    assert error.value.status == status
    assert len(api.requests) == 1


def test_create_timeout(annotations, mocker):
    request = mocker.patch.object(
        annotations.client._request, "open", side_effect=OSError("timeout")
    )
    with pytest.raises(GrafanaAPIError, match="timeout"):
        annotations.save(
            dict(
                time=1,
                time_end=1,
                text="hello",
                tags=[],
                correlation_key=None,
                dashboard_uid=None,
                panel_id=None,
            )
        )
    assert request.call_count == 1


def test_alert_annotation(api, annotations):
    api.route("GET", "/api/annotations/1", dict(id=1, alertUID="some-alert"))
    with pytest.raises(GrafanaAPIError, match="alert annotation"):
        annotations.get(1)


def test_delete_race(api, annotations):
    api.route("DELETE", "/api/annotations/1", status=404)
    annotations.delete(1)
    assert len(api.requests) == 1


def test_search_overflow(api, annotations, mocker):
    mocker.patch.object(_annotation, "MAX_RESULTS", 100)
    path = "/api/annotations?type=annotation&limit="
    api.route("GET", path + "100", [{}] * 100)
    api.route("GET", path + "101", [{}] * 101)
    with pytest.raises(GrafanaAPIError, match="Narrow the search"):
        annotations.search({})


def test_missing_after_write(api, annotations):
    api.route("POST", "/api/annotations", dict(id=123))
    api.route("GET", "/api/annotations/123", status=404)
    with pytest.raises(GrafanaAPIError, match="123"):
        annotations.save(
            dict(
                time=1,
                time_end=1,
                text="hello",
                tags=[],
                correlation_key=None,
                dashboard_uid=None,
                panel_id=None,
            )
        )
    assert len(api.sent("POST", "/api/annotations")) == 1
