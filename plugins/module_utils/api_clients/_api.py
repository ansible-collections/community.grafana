from abc import ABC
from urllib.parse import quote, urlencode

from ._client import GrafanaNotFoundError


class GrafanaApi(ABC):
    ITEM_UID_PATH = None
    ITEM_NAME_PATH = None
    LIST_PATH = None

    def __init__(self, client):
        self.client = client

    def _append_to_item_path(self, suffix):
        return f"{self.ITEM_UID_PATH}{quote(suffix, safe='')}"

    def _arg_or_class_var(self, value, class_var):
        if value is not None:
            return value

        _v = getattr(self, class_var)
        if _v is not None:
            return _v

        raise ValueError(
            "This GrafanaApi method requires either a method argument or "
            f"{class_var} is defined."
        )

    def get_by_uid(self, uid):
        """
        Return the dashboard with this uid as {"dashboard": ..., "meta": ...},
        or None if it does not exist.
        """
        try:
            return self.client.request("GET", self._uid_path(uid))
        except GrafanaNotFoundError:
            return None

    def delete(self, uid):
        try:
            return self.client.request("DELETE", self._uid_path(uid))
        except GrafanaNotFoundError:
            return None

    def get_by_name(self, name):
        """Return the datasource with this exact name, or None if it does not exist."""
        return self._get_or_none(f"/api/datasources/name/{quote(name, safe='')}")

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
