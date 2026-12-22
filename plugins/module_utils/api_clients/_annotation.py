# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

from time import sleep
from urllib.parse import quote, unquote, urlencode

from ._client import GrafanaAPIError, GrafanaNotFoundError

PATH = "/api/annotations"
PREFIX = "ansible_correlation:"
MAX_RESULTS = 10000


def correlation_tag(key):
    """Encode an external key as a single Grafana tag value.

    Args:
        key (str): The external event identifier.

    Returns:
        str: The reserved tag with a URL-encoded value.
    """
    return PREFIX + quote(key, safe="")


def normalize(row):
    """Convert a Grafana response into a record for both modules.

    Args:
        row (dict): A single annotation from Grafana.

    Returns:
        dict: The annotation with a separate correlation key and sorted tags.
    """
    tags = row.get("tags") or []
    return dict(
        id=row["id"],
        text=row["text"],
        time=row["time"],
        time_end=row.get("timeEnd") or row["time"],
        dashboard_uid=row.get("dashboardUID") or None,
        panel_id=row.get("panelId") or None,
        tags=sorted(set(t for t in tags if not t.startswith(PREFIX))),
        correlation_key=next(
            (unquote(t[len(PREFIX) :]) for t in tags if t.startswith(PREFIX)), None
        ),
    )


class AnnotationAPI:
    """Access the legacy Grafana annotation endpoints."""

    def __init__(self, client):
        """Use the existing authenticated Grafana connection.

        Args:
            client (GrafanaClient): The client for the selected organization.
        """
        self.client = client

    def _request(self, method, path, data=None):
        """Send a request with bounded retries for transient failures.

        Args:
            method (str): The HTTP method.
            path (str): The API path with any query parameters.
            data (dict, optional): The request body.

        Returns:
            dict or list or None: The decoded response.

        Raises:
            GrafanaAPIError: The request failed or exhausted its retries.
        """
        # Grafana assigns the ID. A second POST can create a duplicate.
        for attempt in range(3):
            try:
                return self.client.request(method, path, data=data)
            except GrafanaAPIError as exc:
                if (
                    method == "POST"
                    or attempt == 2
                    or exc.status not in (None, 429, 500, 502, 503, 504)
                ):
                    raise
                sleep(2**attempt)

    def get(self, annotation_id):
        """Read an annotation and resolve the dashboard UID when necessary.

        Args:
            annotation_id (int): The ID that Grafana assigned.

        Returns:
            dict or None: The normalized annotation or None for a missing ID.

        Raises:
            GrafanaAPIError: The ID identifies an alert or a request fails.
        """
        try:
            row = self._request("GET", f"{PATH}/{annotation_id}")
        except GrafanaNotFoundError:
            return None
        if row.get("alertId") or row.get("alertUID"):
            raise GrafanaAPIError("The ID refers to an alert annotation.")
        # Grafana 11 omits the dashboard UID on a lookup by ID.
        if row.get("dashboardId") and not row.get("dashboardUID"):
            dashboards = self._request(
                "GET", "/api/search?dashboardIds=%s" % row["dashboardId"]
            )
            row["dashboardUID"] = next(
                (d["uid"] for d in dashboards if d["id"] == row["dashboardId"]), None
            )
        return normalize(row)

    def search(self, params):
        """Find annotations that match all supplied filters.

        Args:
            params (dict): Validated search options from the info module.

        Returns:
            list: Normalized annotations in the order Grafana returned them.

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
            rows = self._request("GET", PATH + "?" + urlencode(query, doseq=True))
            if limit or len(rows) < size:
                return [normalize(row) for row in rows]
            if size > MAX_RESULTS:
                raise GrafanaAPIError(
                    "More than 10000 annotations match. Narrow the search or set limit."
                )
            size = min(size * 2, MAX_RESULTS + 1)

    def save(self, desired):
        """Create or update an annotation and read back the saved record.

        Args:
            desired (dict): The complete annotation. An ID selects an update.

        Returns:
            dict: The normalized annotation with its Grafana ID.

        Raises:
            GrafanaAPIError: The write fails or the saved record cannot be read.
        """
        data = dict(
            text=desired["text"],
            time=desired["time"],
            timeEnd=desired["time_end"],
            tags=list(desired["tags"]),
        )
        if desired["correlation_key"]:
            data["tags"].append(correlation_tag(desired["correlation_key"]))
        if "id" in desired:
            annotation_id = desired["id"]
            self._request("PATCH", f"{PATH}/{annotation_id}", data)
        else:
            if desired["dashboard_uid"]:
                data["dashboardUID"] = desired["dashboard_uid"]
            if desired["panel_id"]:
                data["panelId"] = desired["panel_id"]
            annotation_id = self._request("POST", PATH, data)["id"]
        saved = self.get(annotation_id)
        if not saved:
            raise GrafanaAPIError(
                f"Cannot read annotation {annotation_id} after saving it."
            )
        return saved

    def delete(self, annotation_id):
        """Delete an annotation and tolerate concurrent deletion.

        Args:
            annotation_id (int): The ID of the annotation to remove.

        Raises:
            GrafanaAPIError: Grafana returns an error other than a missing ID.
        """
        try:
            self._request("DELETE", f"{PATH}/{annotation_id}")
        except GrafanaNotFoundError:
            pass
