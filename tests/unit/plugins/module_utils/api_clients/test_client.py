from __future__ import absolute_import, division, print_function

__metaclass__ = type

import io
import json

import pytest

from ansible.module_utils.six.moves.urllib.error import HTTPError, URLError
from ansible.module_utils.urls import ConnectionError, SSLValidationError
from ansible_collections.community.grafana.plugins.module_utils.api_clients import (
    _client,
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
    auth_header,
)


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


@pytest.fixture
def client():
    return GrafanaClient(GRAFANA_URL, username=GRAFANA_USER, password=GRAFANA_PASSWORD)


class TestGrafanaAPIError:
    def test_to_dict_leaves_out_body(self):
        error = GrafanaAPIError(
            "boom", method="GET", url="https://x/api", status=500, body="secret"
        )

        assert str(error) == "boom"
        assert error.to_dict() == {
            "msg": "boom",
            "method": "GET",
            "url": "https://x/api",
            "status": 500,
        }

    @pytest.mark.parametrize(
        "body, expected",
        [
            pytest.param('{"message": "x"}', {"message": "x"}, id="json"),
            pytest.param("not json", None, id="not-json"),
            pytest.param("", None, id="empty"),
            pytest.param(None, None, id="none"),
        ],
    )
    def test_json(self, body, expected):
        assert GrafanaAPIError("boom", body=body).json == expected

    def test_not_found_is_an_api_error(self):
        assert issubclass(GrafanaNotFoundError, GrafanaAPIError)


class TestInit:
    def test_basic_auth(self, mocker):
        request = mocker.patch.object(_client, "Request")

        client = GrafanaClient(
            GRAFANA_URL + "/", username=GRAFANA_USER, password=GRAFANA_PASSWORD
        )

        assert client.base_url == GRAFANA_URL
        request.assert_called_once_with(
            headers={
                "Content-Type": "application/json",
                "Authorization": auth_header(),
            },
            validate_certs=True,
            use_proxy=True,
            client_cert=None,
            client_key=None,
            timeout=10,
            use_netrc=False,
        )

    def test_api_key(self, mocker):
        request = mocker.patch.object(_client, "Request")

        GrafanaClient(
            GRAFANA_URL,
            api_key="token",
            username=GRAFANA_USER,
            password=GRAFANA_PASSWORD,
            validate_certs=False,
            use_proxy=False,
            client_cert="/cert.pem",
            client_key="/key.pem",
            timeout=30,
        )

        request.assert_called_once_with(
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer token",
            },
            validate_certs=False,
            use_proxy=False,
            client_cert="/cert.pem",
            client_key="/key.pem",
            timeout=30,
            use_netrc=False,
        )

    def test_switch_active_organization(self, client):
        client.switch_active_organization("3")

        assert client._request.headers["X-Grafana-Org-Id"] == 3


class TestRequest:
    def test_returns_decoded_json(self, api, client):
        api.route("GET", "/api/health", {"version": "11.0.0"})

        assert client.request("GET", "/api/health") == {"version": "11.0.0"}

    def test_sends_sorted_json_and_headers(self, api, client):
        api.route("POST", "/api/things", {"id": 1})

        client.request("POST", "/api/things", data={"b": 2, "a": 1})

        request = api.sent("POST", "/api/things")[0]
        assert request.body == {"a": 1, "b": 2}
        assert request.headers["Authorization"] == auth_header()
        assert request.headers["Content-Type"] == "application/json"

    def test_sends_no_body_without_data(self, mocker, client):
        open_ = mocker.patch.object(client._request, "open")
        open_.return_value.read.return_value = b""

        assert client.request("DELETE", "/api/things/1") is None
        open_.assert_called_once_with(
            "DELETE", GRAFANA_URL + "/api/things/1", data=None
        )

    def test_data_is_json_encoded(self, mocker, client):
        open_ = mocker.patch.object(client._request, "open")
        open_.return_value.read.return_value = b"{}"

        client.request("PUT", "/api/x", data={"z": None, "a": [1]})

        assert open_.call_args.kwargs["data"] == json.dumps(
            {"a": [1], "z": None}, sort_keys=True
        )

    def test_empty_body_returns_none(self, api, client):
        api.route("DELETE", "/api/things/1", "")

        assert client.request("DELETE", "/api/things/1") is None

    def test_invalid_json_raises(self, api, client):
        api.route("GET", "/api/health", "<html>oops</html>")

        with pytest.raises(GrafanaAPIError) as exc:
            client.request("GET", "/api/health")

        assert not isinstance(exc.value, GrafanaNotFoundError)
        assert exc.value.msg == (
            "Grafana API returned a response that is not valid JSON for "
            "GET %s/api/health" % GRAFANA_URL
        )
        assert exc.value.status == 200
        assert exc.value.body == "<html>oops</html>"

    def test_not_found(self, api, client):
        api.route("GET", "/api/things/1", {"message": "not found"}, status=404)

        with pytest.raises(GrafanaNotFoundError) as exc:
            client.request("GET", "/api/things/1")

        url = GRAFANA_URL + "/api/things/1"
        assert exc.value.msg == (
            "Grafana API answered with HTTP 404 for GET %s. Check that the object "
            "exists and that the Grafana URL is correct: not found" % url
        )
        assert exc.value.method == "GET"
        assert exc.value.url == url
        assert exc.value.status == 404
        assert exc.value.json == {"message": "not found"}

    @pytest.mark.parametrize(
        "status, message",
        [
            pytest.param(401, "Unauthorized to perform action 'GET' on '%s'", id="401"),
            pytest.param(
                403, "Permission denied to perform action 'GET' on '%s'", id="403"
            ),
            pytest.param(
                500, "Grafana API answered with HTTP 500 for GET %s", id="500"
            ),
        ],
    )
    def test_http_errors(self, api, client, status, message):
        api.route("GET", "/api/x", "", status=status)

        with pytest.raises(GrafanaAPIError) as exc:
            client.request("GET", "/api/x")

        assert not isinstance(exc.value, GrafanaNotFoundError)
        assert exc.value.msg == message % (GRAFANA_URL + "/api/x")
        assert exc.value.status == status

    @pytest.mark.parametrize(
        "body, suffix",
        [
            pytest.param({"message": " bad input \n"}, ": bad input", id="message"),
            pytest.param({"message": "   "}, "", id="blank-message"),
            pytest.param({"message": 42}, "", id="message-not-a-string"),
            pytest.param({"error": "x"}, "", id="no-message"),
            pytest.param(["message"], "", id="not-a-dict"),
            pytest.param("plain text", "", id="not-json"),
        ],
    )
    def test_error_message_from_grafana(self, api, client, body, suffix):
        api.route("POST", "/api/x", body, status=400)

        with pytest.raises(GrafanaAPIError) as exc:
            client.request("POST", "/api/x", data={"password": "secret"})

        assert exc.value.msg == (
            "Grafana API answered with HTTP 400 for POST %s/api/x%s"
            % (GRAFANA_URL, suffix)
        )
        assert "secret" not in exc.value.msg

    @pytest.mark.parametrize(
        "error, reason",
        [
            pytest.param(URLError("refused"), "refused", id="url-error"),
            pytest.param(SSLValidationError("bad cert"), "bad cert", id="ssl"),
            pytest.param(ConnectionError("reset"), "reset", id="connection"),
            pytest.param(OSError("timed out"), "timed out", id="os-error"),
        ],
    )
    def test_connection_errors(self, mocker, client, error, reason):
        mocker.patch.object(client._request, "open", side_effect=error)

        with pytest.raises(GrafanaAPIError) as exc:
            client.request("GET", "/api/health")

        url = GRAFANA_URL + "/api/health"
        assert exc.value.msg == "Failed to connect to Grafana at %s: %s" % (url, reason)
        assert exc.value.method == "GET"
        assert exc.value.url == url
        assert exc.value.status is None

    def test_http_error_without_body(self, mocker, client):
        error = HTTPError(GRAFANA_URL, 502, "Bad Gateway", {}, io.BytesIO(b""))
        mocker.patch.object(client._request, "open", side_effect=error)

        with pytest.raises(GrafanaAPIError) as exc:
            client.request("GET", "/api/health")

        assert exc.value.status == 502
        assert exc.value.body == ""


class TestGetOrganizationIdByName:
    def test_found(self, api, client):
        api.route(
            "GET",
            "/api/user/orgs",
            [{"orgId": 1, "name": "Main Org."}, {"orgId": 4, "name": "Team"}],
        )

        assert client.get_organization_id_by_name("Team") == 4

    def test_missing(self, api, client):
        api.route("GET", "/api/user/orgs", [{"orgId": 1, "name": "Main Org."}])

        assert client.get_organization_id_by_name("team") is None

    def test_empty_response(self, api, client):
        api.route("GET", "/api/user/orgs", "")

        assert client.get_organization_id_by_name("Team") is None

    def test_not_found(self, api, client):
        api.route("GET", "/api/user/orgs", status=404)

        assert client.get_organization_id_by_name("Team") is None

    def test_other_errors_are_raised(self, api, client):
        api.route("GET", "/api/user/orgs", status=401)

        with pytest.raises(GrafanaAPIError):
            client.get_organization_id_by_name("Team")
