# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

"""
Datasource endpoints of the Grafana API.

This file has no dependency on AnsibleModule. Errors are raised as
GrafanaAPIError; callers decide how to report them.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from urllib.parse import quote

from ._client import GrafanaAPIError, GrafanaNotFoundError


def _uid_path(uid):
    return f"/api/datasources/uid/{quote(uid, safe='')}"


class DatasourceAPI:
    """API calls for datasources in the client's active organization."""

    def __init__(self, client):
        self.client = client

    def get_by_uid(self, uid):
        """Return the datasource with this uid, or None if it does not exist."""
        return self._get_or_none(_uid_path(uid))

    def get_by_name(self, name):
        """Return the datasource with this exact name, or None if it does not exist."""
        return self._get_or_none(f"/api/datasources/name/{quote(name, safe='')}")

    def _get_or_none(self, path):
        try:
            return self.client.request("GET", path)
        except GrafanaNotFoundError:
            return None

    def list(self):
        """
        Return every datasource the caller can read in the active organization.

        Grafana's list returns fewer fields than a lookup by uid: it leaves out
        version, secureJsonFields, basicAuthUser and withCredentials, among others.
        """
        return self.client.request("GET", "/api/datasources") or []

    def create(self, payload):
        """Create a datasource and return Grafana's response."""
        return self.client.request("POST", "/api/datasources", data=payload)

    def update(self, uid, payload):
        """Replace the datasource with this uid and return Grafana's response."""
        return self.client.request("PUT", _uid_path(uid), data=payload)

    def delete(self, uid):
        try:
            return self.client.request("DELETE", _uid_path(uid))
        except GrafanaNotFoundError:
            return None

    def health(self, uid):
        """
        Run the datasource's health check and return its status and message.

        Grafana answers a failed check with HTTP 400 and the same body as a
        successful one, so that is read as a result, not an error. Any other
        failure, such as missing permissions or a plugin that is not running, is
        reported in the result instead of raised, so one datasource cannot stop
        the others from being reported.

        Only status and message are returned: details is free form and set by
        the plugin.
        """
        try:
            response = self.client.request("GET", f"{_uid_path(uid)}/health")
        except GrafanaNotFoundError:
            response = None
        except GrafanaAPIError as e:
            response = e.json
            if not (isinstance(response, dict) and "status" in response):
                return {"status": "UNKNOWN", "message": e.msg}

        if response is None:
            # Grafana answers 404 when the plugin has no health check, or when
            # the datasource was deleted since it was listed.
            return {
                "status": "UNKNOWN",
                "message": "Grafana returned no health check result for this "
                "datasource. Its plugin may not support health checks.",
            }
        return {
            "status": response.get("status", "UNKNOWN"),
            "message": response.get("message", ""),
        }
