# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

from typing import Union
from urllib.parse import urlencode

from ansible.module_utils.api import retry_with_delays_and_condition

from ._api import GrafanaApi
from ._dashboard import DashboardAPI
from ._client import GrafanaAPIError
from ..models._annotation import correlation_tag

MAX_RESULTS = 10000


def _temporary_error(error):
    """Return True for connection failures and temporary HTTP errors."""
    return isinstance(error, GrafanaAPIError) and error.status in (
        None,
        429,
        500,
        502,
        503,
        504,
    )


class AnnotationAPI(GrafanaApi):
    """Read annotations and alert events in the selected organization."""

    LIST_PATH = "/api/annotations"
    GET_BY_UID_PATH = "/api/annotations/"

    @staticmethod
    @retry_with_delays_and_condition((1, 2), should_retry_error=_temporary_error)
    def _retry(operation, *args):
        """Retry a read, update or deletion after a temporary failure.

        Args:
            operation: The API method to call.
            args: Arguments for the method.

        Returns:
            The decoded response.

        Raises:
            GrafanaAPIError: A permanent error occurred or all attempts failed.
        """
        return operation(*args)

    def get_by_id(self, annotation_id: int):
        """Read one annotation and resolve the dashboard UID if necessary.

        Args:
            annotation_id: The numeric ID that Grafana assigned.

        Returns:
            The response or None if the annotation does not exist.

        Raises:
            GrafanaAPIError: The request failed.
        """
        row = self._retry(self.get_by_uid, str(annotation_id))
        if row is None:
            return None
        # Grafana 11 omits the dashboard UID on a lookup by ID.
        if row.get("dashboardId") and not row.get("dashboardUID"):
            row["dashboardUID"] = self._retry(
                DashboardAPI(self.client).get_uid_by_id, row["dashboardId"]
            )
        return row

    def search(
        self,
        *,
        annotation_type="all",
        time_from=None,
        time_to=None,
        dashboard_uid=None,
        panel_id=None,
        tags=None,
        correlation_key=None,
        limit=None,
    ):
        """Find events that match all supplied filters.

        Args:
            annotation_type: Select annotation, alert or all events.
            time_from: Start of the interval in milliseconds.
            time_to: End of the interval in milliseconds.
            dashboard_uid: Dashboard identifier.
            panel_id: Panel number on the dashboard.
            tags: Tags that every result must contain.
            correlation_key: External identifier stored as a tag.
            limit: Maximum number of results.

        Returns:
            Matching rows in Grafana's search order.

        Raises:
            GrafanaAPIError: The search failed or exceeded the result limit.
        """
        query = {}
        if annotation_type != "all":
            query["type"] = annotation_type
        for field, value in (
            ("from", time_from),
            ("to", time_to),
            ("dashboardUID", dashboard_uid),
            ("panelId", panel_id),
        ):
            if value is not None:
                query[field] = value
        query["tags"] = list(tags or [])
        if correlation_key:
            query["tags"].append(correlation_tag(correlation_key))

        # /api/annotations has no offset. Increasing the limit keeps events
        # with identical timestamps together.
        size = limit or 100
        while True:
            query["limit"] = size
            rows = self._retry(
                self.client.request,
                "GET",
                self.LIST_PATH + "?" + urlencode(query, doseq=True),
            )
            if limit or len(rows) < size:
                return rows
            if size > MAX_RESULTS:
                raise GrafanaAPIError(
                    f"More than {MAX_RESULTS} annotations match. Narrow the search interval or set limit."
                )
            size = min(size * 2, MAX_RESULTS + 1)

    def update(self, uid: Union[str, int], payload: dict):
        """Update the writable fields with PATCH.

        Args:
            uid: The numeric ID of the annotation.
            payload: The fields to update.

        Returns:
            The response from Grafana.
        """
        path = self._format_path("GET_BY_UID_PATH", str(uid))
        return self._retry(self.client.request, "PATCH", path, payload)

    def delete(self, uid: Union[str, int]):
        """Delete one annotation and tolerate concurrent deletion.

        Args:
            uid: The numeric ID of the annotation.
        """
        return self._retry(super().delete, str(uid))
