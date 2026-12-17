# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

"""
HTTP client for the Grafana API.

This file has no dependency on AnsibleModule so it can be shared by modules,
lookup plugins, and callback plugins. Errors are raised as GrafanaAPIError;
callers decide how to report them.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json

from ansible.module_utils.common.text.converters import to_text
from ansible.module_utils.six.moves.urllib.error import HTTPError, URLError
from ansible.module_utils.urls import (
    ConnectionError,
    Request,
    SSLValidationError,
    basic_auth_header,
)


def _parse_json(body):
    """Return the decoded JSON body, or None if it is empty or not JSON."""
    if not body:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


class GrafanaAPIError(Exception):
    def __init__(self, msg, method=None, url=None, status=None, body=None):
        super().__init__(msg)
        self.msg = msg
        self.method = method
        self.url = url
        self.status = status
        self.body = body

    def to_dict(self):
        """
        Details suitable for passing to fail_json as keyword arguments.

        The response body is left out on purpose: it can echo back request
        data such as datasource passwords or secure JSON fields. It stays
        available on the exception for callers that need to inspect it.
        """
        return {
            "msg": self.msg,
            "method": self.method,
            "url": self.url,
            "status": self.status,
        }

    @property
    def json(self):
        """The response body decoded as JSON, or None."""
        return _parse_json(self.body)


class GrafanaNotFoundError(GrafanaAPIError):
    """
    Grafana answered with HTTP 404.

    Raised like any other error so that a 404 from a write, or from a wrong
    Grafana URL, is not mistaken for success. Lookups that expect a missing
    object catch it and return None.
    """


class GrafanaClient:
    def __init__(
        self,
        url,
        api_key=None,
        username=None,
        password=None,
        validate_certs=True,
        use_proxy=True,
        client_cert=None,
        client_key=None,
        timeout=10,
    ):
        self.base_url = url.rstrip("/")

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            headers["Authorization"] = basic_auth_header(username, password)

        # Authorization is set explicitly above, so netrc lookup is disabled to
        # keep it from replacing that header.
        self._request = Request(
            headers=headers,
            validate_certs=validate_certs,
            use_proxy=use_proxy,
            client_cert=client_cert,
            client_key=client_key,
            timeout=timeout,
            use_netrc=False,
        )

    def request(self, method, path, data=None):
        """
        Send a request to the Grafana API.

        Returns the decoded JSON body, or None for an empty body.
        Raises GrafanaNotFoundError for a 404 and GrafanaAPIError for any other
        failure.
        """
        url = f"{self.base_url}{path}"
        if data is not None:
            data = json.dumps(data, sort_keys=True)

        try:
            response = self._request.open(method, url, data=data)
            body = to_text(response.read())
        except HTTPError as e:
            body = to_text(e.read())
            error_class = GrafanaNotFoundError if e.code == 404 else GrafanaAPIError
            raise error_class(
                self._http_error_message(e.code, method, url, body),
                method=method,
                url=url,
                status=e.code,
                body=body,
            )
        except (URLError, SSLValidationError, ConnectionError, OSError) as e:
            raise GrafanaAPIError(
                f"Failed to connect to Grafana at {url}: {getattr(e, 'reason', e)}",
                method=method,
                url=url,
            )

        if not body:
            return None
        try:
            return json.loads(body)
        except ValueError:
            raise GrafanaAPIError(
                f"Grafana API returned a response that is not valid JSON for {method} {url}",
                method=method,
                url=url,
                status=response.status,
                body=body,
            )

    @staticmethod
    def _http_error_message(status, method, url, body=None):
        if status == 401:
            msg = f"Unauthorized to perform action '{method}' on '{url}'"
        elif status == 403:
            msg = f"Permission denied to perform action '{method}' on '{url}'"
        elif status == 404:
            msg = (
                f"Grafana API answered with HTTP 404 for {method} {url}. Check "
                "that the object exists and that the Grafana URL is correct"
            )
        else:
            msg = f"Grafana API answered with HTTP {status} for {method} {url}"

        grafana_message = GrafanaClient._grafana_error_message(body)
        if grafana_message:
            msg = f"{msg}: {grafana_message}"
        return msg

    @staticmethod
    def _grafana_error_message(body):
        """
        Return the "message" field of a Grafana error response, or None.

        Only this field is used so that the rest of the body, which can echo
        back request data, does not end up in task output.
        """
        parsed = _parse_json(body)
        if not isinstance(parsed, dict):
            return None
        message = parsed.get("message")
        if not isinstance(message, str):
            return None
        return message.strip() or None

    def get_organization_id_by_name(self, name):
        """Return the id of the current user's organization with this name, or None."""
        try:
            for org in self.request("GET", "/api/user/orgs") or []:
                if org.get("name") == name:
                    return org["orgId"]
        except GrafanaNotFoundError:
            pass

        return None

    def switch_active_organization(self, org_id):
        self._request.headers["X-Grafana-Org-Id"] = int(org_id)
