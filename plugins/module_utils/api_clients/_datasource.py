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

from ._client import GrafanaAPIError
from ._api import GrafanaApi


class DatasourceAPI(GrafanaApi):
    """API calls for datasources in the client's active organization."""

    GET_BY_UID_PATH = "/api/datasources/uid/"
    GET_BY_NAME_PATH = "/api/datasources/name/"
    LIST_PATH = "/api/datasources"

    def get_health(self, uid: str):
        """
        Run the health check of a datasource.

        Grafana answers a failed check with HTTP 400 and the same body as a
        successful one, so that is read as a result, not an error. Any other
        failure, such as missing permissions or a plugin that is not running, is
        reported in the result instead of raised, so one datasource cannot stop
        the others from being reported.

        Args:
            uid: The uid of the datasource.

        Returns:
            A dict with the status and message of the check. The status is
            UNKNOWN if the check could not be run. Grafana's details field is
            left out, because it is free form and set by the plugin.
        """
        try:
            response = self._get_or_none(
                f"{self._format_path('GET_BY_UID_PATH', uid)}/health"
            )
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
