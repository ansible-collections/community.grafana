from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils.api_clients._api import (
    GrafanaApi,
)
from ansible_collections.community.grafana.plugins.module_utils.api_clients._client import (
    GrafanaAPIError,
    GrafanaClient,
    GrafanaNotFoundError,
)

from ....common.grafana_mocks import (
    GRAFANA_PASSWORD,
    GRAFANA_URL,
    GRAFANA_USER,
    FakeGrafana,
)


class ThingAPI(GrafanaApi):
    GET_BY_UID_PATH = "/api/things/uid/"
    GET_BY_NAME_PATH = "/api/things/name/"
    LIST_PATH = "/api/things"
    PAGE_SIZE = 2


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


@pytest.fixture
def client():
    return GrafanaClient(GRAFANA_URL, username=GRAFANA_USER, password=GRAFANA_PASSWORD)


@pytest.fixture
def things(client):
    return ThingAPI(client)


@pytest.mark.parametrize(
    "method, args, attr",
    [
        ("get_by_uid", ["a"], "GET_BY_UID_PATH"),
        ("get_by_name", ["a"], "GET_BY_NAME_PATH"),
        ("list", [], "LIST_PATH"),
        ("create", [{}], "LIST_PATH"),
        ("update", ["a", {}], "GET_BY_UID_PATH"),
        ("delete", ["a"], "GET_BY_UID_PATH"),
    ],
)
def test_path_not_set(api, client, method, args, attr):
    with pytest.raises(NotImplementedError, match="GrafanaApi does not set " + attr):
        getattr(GrafanaApi(client), method)(*args)

    assert api.calls() == []


class TestLookups:
    @pytest.mark.parametrize(
        "method, path",
        [
            ("get_by_uid", "/api/things/uid/a%2Fb%20c"),
            ("get_by_name", "/api/things/name/a%2Fb%20c"),
        ],
    )
    def test_key_is_quoted(self, api, things, method, path):
        api.route("GET", path, {"uid": "x"})

        assert getattr(things, method)("a/b c") == {"uid": "x"}

    @pytest.mark.parametrize(
        "method, kind", [("get_by_uid", "uid"), ("get_by_name", "name")]
    )
    def test_missing(self, api, things, method, kind):
        api.route("GET", "/api/things/%s/a" % kind, status=404)

        assert getattr(things, method)("a") is None

    @pytest.mark.parametrize(
        "method, kind", [("get_by_uid", "uid"), ("get_by_name", "name")]
    )
    def test_other_errors_are_raised(self, api, things, method, kind):
        api.route("GET", "/api/things/%s/a" % kind, status=403)

        with pytest.raises(GrafanaAPIError) as exc:
            getattr(things, method)("a")

        assert exc.value.status == 403

    def test_list(self, api, things):
        api.route("GET", "/api/things", [{"uid": "x"}])

        assert things.list() == [{"uid": "x"}]

    def test_list_empty_body(self, api, things):
        api.route("GET", "/api/things", "")

        assert things.list() == []

    def test_list_missing_endpoint_is_an_error(self, api, things):
        api.route("GET", "/api/things", status=404)

        with pytest.raises(GrafanaNotFoundError):
            things.list()


class TestPaging:
    """ThingAPI has a page size of 2."""

    @pytest.mark.parametrize(
        "pages",
        [
            pytest.param([[]], id="empty"),
            pytest.param([[1]], id="one-short-page"),
            pytest.param([[1, 2], [3]], id="short-last-page"),
            pytest.param([[1, 2], [3, 4], []], id="full-last-page"),
        ],
    )
    def test_reads_until_a_short_page(self, api, things, pages):
        for number, items in enumerate(pages, start=1):
            api.route("GET", "/api/search?q=x&limit=2&page=%d" % number, items)

        found = list(things._get_paged("/api/search", {"q": "x"}))

        assert found == [item for page in pages for item in page]
        assert len(api.requests) == len(pages)

    def test_empty_body(self, api, things):
        api.route("GET", "/api/search?limit=2&page=1", "")

        assert list(things._get_paged("/api/search", {})) == []

    def test_parameters_are_encoded(self, api, things):
        api.route("GET", "/api/search?q=a+%26b&tag=x&tag=y&limit=2&page=1", [1])
        params = {"q": "a &b", "tag": ["x", "y"]}

        assert list(things._get_paged("/api/search", params)) == [1]
        assert params == {"q": "a &b", "tag": ["x", "y"]}

    def test_error_on_a_later_page(self, api, things):
        api.route("GET", "/api/search?limit=2&page=1", [1, 2])
        api.route("GET", "/api/search?limit=2&page=2", status=500)

        with pytest.raises(GrafanaAPIError):
            list(things._get_paged("/api/search", {}))


class TestWrites:
    def test_create(self, api, things):
        api.route("POST", "/api/things", {"id": 1})

        assert things.create({"name": "a"}) == {"id": 1}
        assert api.requests[0].body == {"name": "a"}

    def test_update(self, api, things):
        api.route("PUT", "/api/things/uid/a%2Fb", {"message": "updated"})

        assert things.update("a/b", {"name": "a"}) == {"message": "updated"}
        assert api.requests[0].body == {"name": "a"}

    def test_update_missing_is_an_error(self, api, things):
        api.route("PUT", "/api/things/uid/a", status=404)

        with pytest.raises(GrafanaNotFoundError):
            things.update("a", {})

    def test_delete(self, api, things):
        api.route("DELETE", "/api/things/uid/a", {"message": "deleted"})

        assert things.delete("a") == {"message": "deleted"}

    def test_delete_missing(self, api, things):
        api.route("DELETE", "/api/things/uid/a", status=404)

        assert things.delete("a") is None

    def test_delete_errors_are_raised(self, api, things):
        api.route("DELETE", "/api/things/uid/a", status=403)

        with pytest.raises(GrafanaAPIError):
            things.delete("a")


class TestRetries:
    """Temporary failures are retried for every operation but POST."""

    @pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
    def test_reads_are_retried(self, api, things, mocker, status):
        sleep = mocker.patch("ansible.module_utils.api.time.sleep")
        api.route("GET", "/api/things/uid/a", status=status)

        with pytest.raises(GrafanaAPIError):
            things.get_by_uid("a")

        assert len(api.requests) == 3
        assert sleep.call_args_list == [mocker.call(1), mocker.call(2)]

    def test_permanent_errors_are_not_retried(self, api, things):
        api.route("GET", "/api/things/uid/a", status=403)

        with pytest.raises(GrafanaAPIError):
            things.get_by_uid("a")

        assert len(api.requests) == 1

    @pytest.mark.parametrize("verb", ["PUT", "PATCH"])
    def test_updates_are_retried(self, api, things, mocker, verb):
        sleep = mocker.patch("ansible.module_utils.api.time.sleep")
        api.route(verb, "/api/things/uid/a", status=503)
        api.route(verb, "/api/things/uid/a", {"message": "updated"})
        operation = None if verb == "PUT" else verb

        things.update("a", {"name": "a"}, operation=operation)

        sleep.assert_called_once_with(1)
        assert len(api.requests) == 2

    def test_deletes_are_retried(self, api, things, mocker):
        sleep = mocker.patch("ansible.module_utils.api.time.sleep")
        api.route("DELETE", "/api/things/uid/a", status=503)
        api.route("DELETE", "/api/things/uid/a", {"message": "deleted"})

        assert things.delete("a") == {"message": "deleted"}
        sleep.assert_called_once_with(1)
        assert len(api.requests) == 2

    def test_missing_after_retry_is_none(self, api, things, mocker):
        """A 404 on a retried delete is still handled as a missing object."""
        mocker.patch("ansible.module_utils.api.time.sleep")
        api.route("DELETE", "/api/things/uid/a", status=503)
        api.route("DELETE", "/api/things/uid/a", status=404)

        assert things.delete("a") is None
        assert len(api.requests) == 2

    def test_creates_are_not_retried(self, api, things, mocker):
        """POST is sent once because repeating it could create two objects."""
        sleep = mocker.patch("ansible.module_utils.api.time.sleep")
        api.route("POST", "/api/things", status=503)

        with pytest.raises(GrafanaAPIError):
            things.create({"name": "a"})

        sleep.assert_not_called()
        assert len(api.requests) == 1


@pytest.mark.parametrize(
    "method,args,verb,suffix",
    [
        ("get_by_uid", ["a/b"], "GET", "/a%2Fb"),
        ("get_by_name", ["a b"], "GET", "/a%20b"),
        ("list", [], "GET", ""),
        ("create", [{"name": "a"}], "POST", ""),
        ("update", [42, {"name": "a"}], "PUT", "/42"),
        ("delete", [42], "DELETE", "/42"),
    ],
)
def test_explicit_path_without_class_default(api, client, method, args, verb, suffix):
    path = "/api/other"
    api.route(verb, path + suffix, [])
    getattr(GrafanaApi(client), method)(*args, path=path)
    assert api.calls() == [(verb, path + suffix)]


def test_update_overrides_apply_to_one_request(api, things):
    api.route("PATCH", "/api/custom/a%2Fb", {})
    api.route("PUT", "/api/things/uid/a%2Fb", {})
    things.update("a/b", {"name": "a"}, path="/api/custom/", operation="PATCH")
    things.update("a/b", {"name": "b"})
    assert [request.body for request in api.requests] == [{"name": "a"}, {"name": "b"}]


def test_invalid_update_operation(api, things):
    with pytest.raises(ValueError, match="PUT or PATCH"):
        things.update("a", {}, operation="POST")
    assert not api.requests
