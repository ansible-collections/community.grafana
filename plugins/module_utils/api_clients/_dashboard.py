# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

"""
Dashboard and folder endpoints of the Grafana API.

This file has no dependency on AnsibleModule. Errors are raised as
GrafanaAPIError; callers decide how to report them.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from urllib.parse import quote, urlencode

from ._client import GrafanaAPIError, GrafanaNotFoundError

# The uid Grafana's search accepts for the root ("General") folder.
GENERAL_FOLDER_UID = "general"

# Page sizes. 5000 is the most Grafana's search returns in one page.
SEARCH_PAGE_SIZE = 5000
FOLDER_PAGE_SIZE = 1000


def is_general_folder(folder):
    """True if folder names the root folder, which has no uid of its own."""
    return folder is None or folder.strip().lower() in ("", GENERAL_FOLDER_UID)


def _get_or_none(client, path):
    try:
        return client.request("GET", path)
    except GrafanaNotFoundError:
        return None


def _paged(client, path, params, page_size):
    """Yield every item of a paged list endpoint."""
    page = 1
    while True:
        query = urlencode(dict(params, limit=page_size, page=page), doseq=True)
        items = client.request("GET", f"{path}?{query}") or []
        yield from items
        if len(items) < page_size:
            return
        page += 1


class DashboardAPI:
    """API calls for dashboards in the client's active organization."""

    def __init__(self, client):
        self.client = client

    @staticmethod
    def _uid_path(uid):
        return f"/api/dashboards/uid/{quote(uid, safe='')}"

    def get_by_uid(self, uid):
        """
        Return the dashboard with this uid as {"dashboard": ..., "meta": ...},
        or None if it does not exist.
        """
        return _get_or_none(self.client, self._uid_path(uid))

    def search(self, query=None, folder_uids=None, tags=None):
        """
        Return the search results for dashboards, every page of them.

        folder_uids limits the results to dashboards directly in these folders.
        Use GENERAL_FOLDER_UID for the root folder. tags limits the results to
        dashboards that have every one of these tags.

        Grafana matches query against titles without regard to case and also
        returns partial matches, so callers filter for an exact title.
        """
        params = {"type": "dash-db"}
        if query:
            params["query"] = query
        if folder_uids:
            params["folderUIDs"] = list(folder_uids)
        if tags:
            params["tag"] = list(tags)
        return list(_paged(self.client, "/api/search", params, SEARCH_PAGE_SIZE))

    def find_by_title(self, title, folder_uid=None):
        """
        Return the search results for dashboards with exactly this title,
        directly in the folder with this uid, or in the root folder if
        folder_uid is None.

        Grafana allows several dashboards with the same title in one folder, so
        this can return more than one.
        """
        folder = folder_uid or GENERAL_FOLDER_UID
        return [
            hit
            for hit in self.search(query=title, folder_uids=[folder])
            if hit.get("title") == title
        ]

    def save(self, payload):
        """Create or update a dashboard and return Grafana's response."""
        return self.client.request("POST", "/api/dashboards/db", data=payload)

    def delete(self, uid):
        try:
            return self.client.request("DELETE", self._uid_path(uid))
        except GrafanaNotFoundError:
            return None


class FolderAPI:
    """API calls for folders in the client's active organization."""

    def __init__(self, client):
        self.client = client

    def get_by_uid(self, uid):
        """Return the folder with this uid, or None if it does not exist."""
        return _get_or_none(self.client, f"/api/folders/{quote(uid, safe='')}")

    def list(self, parent_uid=None):
        """
        Return the folders directly under the folder with this uid, or the
        top level folders if parent_uid is None.
        """
        params = {"parentUid": parent_uid} if parent_uid else {}
        return list(_paged(self.client, "/api/folders", params, FOLDER_PAGE_SIZE))

    def resolve(self, folder, parent_uid=None):
        """
        Return the folder named by folder, or None for the root folder.

        folder is the uid or the title of a folder. A uid is tried first. A title
        is looked up among the folders directly under parent_uid, or among the
        top level folders if parent_uid is None.

        Raises GrafanaAPIError if no folder matches, or if several folders have
        this title.
        """
        if is_general_folder(folder):
            return None

        # Users without folders:read on every folder, such as Editors, get 403
        # instead of 404 for a uid that does not exist, so a title would never
        # reach the lookup below. A 403 is treated as "not a uid". A folder the
        # user really cannot read is not in the listing either, so it is then
        # reported as not existing.
        try:
            found = self.get_by_uid(folder)
        except GrafanaAPIError as e:
            if e.status != 403:
                raise
            found = None
        if found and (not parent_uid or found.get("parentUid") == parent_uid):
            return found

        matches = [f for f in self.list(parent_uid) if f.get("title") == folder]
        where = f" in the folder with uid {parent_uid}" if parent_uid else ""
        if not matches:
            raise GrafanaAPIError(f"Dashboard folder '{folder}' does not exist{where}")
        if len(matches) > 1:
            uids = ", ".join(sorted(f["uid"] for f in matches))
            raise GrafanaAPIError(
                f"Several folders are named '{folder}'{where} (uids: {uids}). "
                "Use the folder uid instead."
            )
        return matches[0]


def dashboard_result(response=None, search_hit=None):
    """
    The dashboard as the modules return it.

    Built from a lookup by uid ({"dashboard": ..., "meta": ...}), which fills in
    every field, or from a search result, which leaves out version, provisioned
    and model.
    """
    if response is not None:
        model = response.get("dashboard") or {}
        meta = response.get("meta") or {}
        return {
            "uid": model.get("uid"),
            "id": model.get("id"),
            "title": model.get("title"),
            "url": meta.get("url"),
            "version": model.get("version", meta.get("version")),
            "tags": model.get("tags") or [],
            "folderUid": meta.get("folderUid") or None,
            "folderTitle": meta.get("folderTitle") or "General",
            "provisioned": meta.get("provisioned", False),
            "model": model,
        }

    hit = search_hit or {}
    return {
        "uid": hit.get("uid"),
        "id": hit.get("id"),
        "title": hit.get("title"),
        "url": hit.get("url"),
        "version": None,
        "tags": hit.get("tags") or [],
        "folderUid": hit.get("folderUid") or None,
        "folderTitle": hit.get("folderTitle") or "General",
        "provisioned": None,
        "model": None,
    }
