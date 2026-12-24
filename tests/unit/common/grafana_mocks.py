# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
"""Grafana-specific helpers for unit tests."""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import io
import json

from ansible.module_utils.six.moves.urllib.error import HTTPError
from ansible.module_utils.urls import basic_auth_header
from ansible_collections.community.grafana.plugins.module_utils.api_clients import (
    _client,
)

GRAFANA_URL = "https://grafana.example.com"
GRAFANA_USER = "admin"
GRAFANA_PASSWORD = "admin"


def grafana_args(**params):
    """Module args with the Grafana connection options filled in.

    Keyword arguments are added to the defaults and override them.
    To test a missing connection option, build the dict by hand instead.
    """
    args = {
        "url": GRAFANA_URL,
        "url_username": GRAFANA_USER,
        "url_password": GRAFANA_PASSWORD,
    }
    args.update(params)
    return args


def auth_header(user=GRAFANA_USER, password=GRAFANA_PASSWORD):
    return basic_auth_header(user, password)


def json_headers(user=GRAFANA_USER, password=GRAFANA_PASSWORD):
    """Headers the modules send with each Grafana API request."""
    return {
        "Content-Type": "application/json",
        "Authorization": auth_header(user, password),
    }


class MockResponse:
    """Minimal stand-in for the response object fetch_url returns."""

    def __init__(self, data, status=200):
        self.data = data
        self.status = status

    def read(self):
        return self.data


def mock_response(body=None, status=200, info=None):
    """Build the ``(response, info)`` tuple that fetch_url returns.

    ``body`` is JSON-encoded unless it is already a string or bytes.
    If ``body`` is None, the response is None, as when fetch_url gets an HTTP
    error with no body. ``info`` keys are added to the info dict.

    fetch_url reads the body of an HTTP error itself: it is in ``info["body"]``,
    and nothing is left to read in the response.
    """
    info_dict = {"status": status}
    if info:
        info_dict.update(info)
    if body is None:
        return (None, info_dict)
    if not isinstance(body, (str, bytes)):
        body = json.dumps(body)
    if status >= 400:
        info_dict["body"] = body.encode("utf-8") if isinstance(body, str) else body
        return (MockResponse(b"", status), info_dict)
    return (MockResponse(body, status), info_dict)


class Request:
    """A request that FakeGrafana received."""

    def __init__(self, method, path, body, headers):
        self.method = method
        self.path = path
        self.body = body
        self.headers = headers

    def __repr__(self):
        return "Request(%s %s, body=%r)" % (self.method, self.path, self.body)


class FakeGrafana:
    """A fake Grafana API to use as the side_effect of a mocked fetch_url.

    Register a response for each request the module should make:

        api = FakeGrafana()
        api.route("GET", "/api/health", {"version": "11.0.0"})
        api.route("GET", "/api/teams/search?name=a", status=404)
        mocker.patch.object(grafana_team, "fetch_url", side_effect=api)

    If a route has several responses, they are returned in order, and the
    last one is repeated after that. A request with no registered route fails
    the test, so every API call the module makes is expected. ``requests``
    records what the module sent, with JSON bodies decoded.
    """

    def __init__(self, base_url=GRAFANA_URL):
        self.base_url = base_url
        self.requests = []
        self._routes = {}

    def route(self, method, path, body=None, status=200, info=None):
        """Register a response. A 2xx response without a body returns ``{}``.

        ``info`` keys are added to the info dict fetch_url returns.
        """
        if body is None and 200 <= status < 300:
            body = {}
        self._routes.setdefault((method, path), []).append(
            mock_response(body, status, info)
        )
        return self

    def __call__(self, module, url, data=None, headers=None, method="GET", **kwargs):
        if not url.startswith(self.base_url):
            raise AssertionError("Request outside of %s: %s" % (self.base_url, url))
        path = url[len(self.base_url) :]
        body = json.loads(data) if data else None
        self.requests.append(Request(method, path, body, headers))

        responses = self._routes.get((method, path))
        if not responses:
            raise AssertionError("Unexpected Grafana request: %s %s" % (method, path))
        return responses.pop(0) if len(responses) > 1 else responses[0]

    def patch_client(self, mocker):
        """Send the requests of GrafanaClient (api_clients/_client.py) here.

        GrafanaClient uses ansible-core's Request instead of fetch_url, so this
        patches Request.open. A response with a status of 400 or more is raised
        as an HTTPError with the registered body, as urllib does.
        """
        mocker.patch.object(
            _client.Request, "open", autospec=True, side_effect=self._request_open
        )
        return self

    def _request_open(self, request, method, url, data=None, **kwargs):
        response, info = self(
            None, url, data=data, headers=dict(request.headers), method=method
        )
        status = info["status"]
        if status >= 400:
            body = info.get("body", b"")
            raise HTTPError(url, status, "HTTP Error %d" % status, {}, io.BytesIO(body))
        body = response.read() if response is not None else ""
        return MockResponse(body, status)

    def sent(self, method, path):
        """Return the requests sent to ``method path``, oldest first."""
        return [r for r in self.requests if r.method == method and r.path == path]

    def calls(self):
        """Return ``(method, path)`` for every request, in order."""
        return [(r.method, r.path) for r in self.requests]
