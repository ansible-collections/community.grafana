# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

from time import sleep
from urllib.parse import urlencode

from ._api import GrafanaApi
from ._client import GrafanaAPIError
from ..models._annotation import correlation_tag

MAX_RESULTS = 10000


class AnnotationAPI(GrafanaApi):
    """Access annotations by numeric ID in the selected organization."""

    LIST_PATH = "/api/annotations"
    GET_BY_UID_PATH = "/api/annotations/"

    @staticmethod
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
        for attempt in range(3):
            try:
                return operation(*args)
            except GrafanaAPIError as exc:
                if attempt == 2 or exc.status not in (None, 429, 500, 502, 503, 504):
                    raise
                sleep(2**attempt)

    def get_by_id(self, annotation_id: int):
        """Read one annotation and resolve the dashboard UID if necessary.

        Args:
            annotation_id: The numeric ID that Grafana assigned.

        Returns:
            The response or None if the annotation does not exist.

        Raises:
            GrafanaAPIError: The ID identifies an alert or the request failed.
        """
        row = self._retry(self.get_by_uid, str(annotation_id))
        if row is None:
            return None
        if row.get("alertId") or row.get("alertUID"):
            raise GrafanaAPIError("The ID refers to an alert annotation.")
        # Grafana 11 omits the dashboard UID on a lookup by ID.
        if row.get("dashboardId") and not row.get("dashboardUID"):
            dashboards = self._retry(
                self.client.request,
                "GET",
                "/api/search?dashboardIds=%s" % row["dashboardId"],
            )
            row["dashboardUID"] = next(
                (d["uid"] for d in dashboards if d["id"] == row["dashboardId"]), None
            )
        return row

    def search(self, params):
        """Find annotations that match all supplied filters.

        Args:
            params (dict): Validated search options from the info module.

        Returns:
            list: Annotation responses in the order Grafana returned them.

        Raises:
            GrafanaAPIError: The request fails or the search exceeds the safety limit.
        """
        query = {"type": "annotation"}
        for key, field in (
            ("time_from", "from"),
            ("time_to", "to"),
            ("dashboard_uid", "dashboardUID"),
            ("panel_id", "panelId"),
        ):
            if params.get(key) is not None:
                query[field] = params[key]
        tags = sorted(set(params.get("tags") or []))
        if params.get("correlation_key"):
            tags.append(correlation_tag(params["correlation_key"]))
        query["tags"] = tags
        # The legacy endpoint has no offset. Requery the whole range to
        # keep regions and events that share a timestamp together.
        limit = params.get("limit")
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
                    "More than 10000 annotations match. Narrow the search or set limit."
                )
            size = min(size * 2, MAX_RESULTS + 1)

    def update(self, annotation_id: int, payload: dict):
        """Update the writable fields with PATCH.

        Args:
            annotation_id: The numeric ID of the annotation.
            payload: The fields to update.

        Returns:
            The response from Grafana.
        """
        path = self._format_path("GET_BY_UID_PATH", str(annotation_id))
        return self._retry(self.client.request, "PATCH", path, payload)

    def delete(self, annotation_id: int):
        """Delete one annotation and tolerate concurrent deletion.

        Args:
            annotation_id: The numeric ID of the annotation.
        """
        return self._retry(super().delete, str(annotation_id))
