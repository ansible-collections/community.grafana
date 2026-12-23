# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

from time import time
from urllib.parse import quote, unquote

PREFIX = "ansible_correlation:"


def normalize_tags(tags):
    """Validate and sort the ordinary tags from a task.

    Args:
        tags: The tags from the module options.

    Returns:
        A list of unique tags.

    Raises:
        ValueError: A tag is invalid or uses the reserved prefix.
    """
    result = set()
    for tag in tags:
        parts = [part.strip() for part in tag.split(":")]
        if len(parts) > 2 or not all(parts) or parts[0] == PREFIX[:-1]:
            raise ValueError(f"Invalid or reserved annotation tag: {tag}")
        result.add(":".join(parts))
    return sorted(result)


def correlation_tag(key):
    """Encode an external key as a single Grafana tag value.

    Args:
        key (str): The external event identifier.

    Returns:
        str: The reserved tag with a URL-encoded value.
    """
    return PREFIX + quote(key, safe="")


class Annotation:
    """An annotation as Grafana returns it or as a task predicts it."""

    def __init__(self, fields: dict):
        """Store normalized fields for comparison and output.

        Args:
            fields: The annotation in the format that both modules return.
        """
        self.fields = fields

    @property
    def id(self):
        """Return the numeric ID, or None before creation."""
        return self.fields.get("id")

    @classmethod
    def from_response(cls, row: dict):
        """Normalize a lookup or search result from Grafana.

        Args:
            row: The response for one annotation.

        Returns:
            An annotation with sorted tags and a separate correlation key.
        """
        tags = row.get("tags") or []
        result = dict(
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
        return cls(dict(result, id=row["id"]))

    def to_output(self):
        """Return the normalized fields for the module result or diff."""
        return self.fields.copy()

    def _comparable(self):
        """Return the normalized annotation fields for comparison."""
        return self.fields

    def to_payload(self):
        """Build a request body for creation or update.

        Returns:
            The writable fields. Only creation can set the dashboard and panel.
        """
        fields = self.fields
        tags = list(fields["tags"])
        if fields["correlation_key"]:
            tags.append(correlation_tag(fields["correlation_key"]))
        payload = dict(
            text=fields["text"],
            time=fields["time"],
            timeEnd=fields["time_end"],
            tags=tags,
        )
        if self.id is None:
            if fields["dashboard_uid"]:
                payload["dashboardUID"] = fields["dashboard_uid"]
            if fields["panel_id"]:
                payload["panelId"] = fields["panel_id"]
        return payload


class DesiredAnnotation:
    """The annotation fields that the task specifies."""

    def __init__(self, params: dict):
        """Store the requested fields.

        Args:
            params: The validated module options.
        """
        self.params = params

    def _new_annotation(self):
        """Build a new annotation with a default start time and no ID.

        Returns:
            dict: A point annotation unless the caller supplies a later end time.
        """
        params = self.params
        if not params["text"]:
            raise ValueError("Creation requires text.")

        start = params["time"] or int(time() * 1000)
        return {
            "dashboard_uid": params["dashboard_uid"],
            "panel_id": params["panel_id"],
            "text": params["text"],
            "tags": params["tags"] or [],
            "correlation_key": params["correlation_key"],
            "time": start,
            "time_end": params["time_end"] or start,
        }

    def _updated_annotation(self, current):
        """Apply only the supplied changes to a copy of the annotation.

        When the start time changes, a point stays a point. A region keeps
        its end time unless the caller supplies a new one.

        Args:
            current (dict): The normalized annotation from Grafana.

        Returns:
            dict: The updated annotation with its original ID and location.
        """
        for field in ("dashboard_uid", "panel_id"):
            value = self.params[field]
            if value is not None and value != current[field]:
                raise ValueError(f"Cannot change {field} on an existing annotation.")

        updated = current.copy()
        for field in ("text", "tags", "correlation_key", "time", "time_end"):
            if self.params[field] is not None:
                updated[field] = self.params[field]

        if current["time"] == current["time_end"] and self.params["time_end"] is None:
            updated["time_end"] = updated["time"]
        return updated

    def update(self, existing=None):
        """Build the requested annotation and validate its time range.

        Args:
            existing: The existing Annotation or None for creation.

        Returns:
            The Annotation to compare with the current state.

        Raises:
            ValueError: A required field is missing or the update is invalid.
        """
        if existing is None:
            result = self._new_annotation()
        else:
            result = self._updated_annotation(existing.fields)

        if result["time_end"] < result["time"]:
            raise ValueError("time_end cannot precede time.")
        return Annotation(result)
