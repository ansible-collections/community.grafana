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

from urllib.parse import quote

from ._client import GrafanaAPIError
from ._api import GrafanaApi

# Fields of the dashboard JSON that Grafana manages.
MANAGED_FIELDS = ("id", "version")


class DashboardAPI(GrafanaApi):
    """API calls for dashboards in the client's active organization."""

    GET_BY_UID_PATH = "/api/dashboards/uid/"
    # 5000 is the most Grafana's search returns in one page.
    PAGE_SIZE = 5000

    def search_dashboards(self, query=None, folder_uids=None, tags=None):
        """
        Return the search results for dashboards, every page of them.

        folder_uids limits the results to dashboards directly in these folders.
        Use ROOT_FOLDER_UID for the root folder. tags limits the results to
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
        return list(self._get_paged("/api/search", params))

    def find_by_title(self, title, folder_uid=None):
        """
        Return the search results for dashboards with exactly this title,
        directly in the folder with this uid, or in any folder if folder_uid is
        None. Use ROOT_FOLDER_UID for the root folder.

        Grafana allows several dashboards with the same title in one folder, so
        this can return more than one.
        """
        folder_uids = [folder_uid] if folder_uid else None
        return [
            hit
            for hit in self.search_dashboards(query=title, folder_uids=folder_uids)
            if hit.get("title") == title
        ]

    # TODO: why is this even here
    @classmethod
    def normalize_folder_uid(cls, folder_uid):
        """The uid of a folder as Grafana reports it, which is "" for the root folder."""
        return "" if folder_uid == cls.ROOT_FOLDER_UID else folder_uid

    def save(self, model, folder_uid, existing=None, message=None):
        """
        Create or update a dashboard in the folder with this uid and return
        Grafana's response.

        existing is the Dashboard as it was read, if it exists. Grafana refuses
        the save if the dashboard changed since then. message is saved in the
        version history of the dashboard.
        """
        payload = {
            "dashboard": dict(model),
            "folderUid": self.normalize_folder_uid(folder_uid),
            "overwrite": False,
        }
        if existing:
            payload["dashboard"]["uid"] = existing.uid
            payload["dashboard"]["version"] = existing.version
        if message:
            payload["message"] = message
        return self.client.request("POST", "/api/dashboards/db", data=payload)


class FolderAPI(GrafanaApi):
    """API calls for folders in the client's active organization."""

    GET_BY_UID_PATH = "/api/folders/"

    def list(self, parent_uid=None):
        """
        Return the folders directly under the folder with this uid, or the
        top level folders if parent_uid is None.

        This overrides GrafanaApi.list to add the optional parent_uid.
        """
        params = {"parentUid": parent_uid} if parent_uid else {}
        return list(self._get_paged("/api/folders", params))

    def get_by_uid_or_name(self, folder=None, parent_uid=None):
        """
        Return the uid of the folder named by folder, or ROOT_FOLDER_UID for the root
        folder. See find.
        """
        return self.find(folder, parent_uid)["uid"]

    def find(self, folder=None, parent_uid=None):
        """
        Return the folder named by folder. The root folder, for a folder that is
        None, empty or ROOT_FOLDER_UID, is {"uid": ROOT_FOLDER_UID, "title": "General"}.

        folder is the uid or the title of a folder. A uid is tried first. A title
        is looked up among the folders directly under parent_uid, or among the
        top level folders if parent_uid is None.

        Raises GrafanaAPIError if no folder matches, or if several folders have
        this title.
        """
        if folder is None or folder.strip().lower() in ("", self.ROOT_FOLDER_UID):
            return {"uid": self.ROOT_FOLDER_UID, "title": "General"}
        return self.get_by_uid(folder, parent_uid) or self.get_by_name(
            folder, parent_uid
        )

    def get_by_uid(self, uid, parent_uid=None):
        """
        Return the folder with this uid, or None if there is none. If parent_uid
        is given, the folder must be directly under it.

        This overrides GrafanaApi.get_by_uid to add the optional parent_uid.
        """
        # Users without folders:read on every folder, such as Editors, get 403
        # instead of 404 for a uid that does not exist, so a title would never
        # reach the name lookup. A 403 is treated as "not a uid". A folder the
        # user really cannot read is not in the listing either, so it is then
        # reported as not existing.
        try:
            found = super().get_by_uid(uid)
        except GrafanaAPIError as e:
            if e.status != 403:
                raise
            return None
        if found and (not parent_uid or found.get("parentUid") == parent_uid):
            return found
        return None

    def get_by_name(self, name, parent_uid=None):
        """
        Return the folder with exactly this name, directly under parent_uid or
        among the top level folders if parent_uid is None.

        This overrides GrafanaApi.get_by_name. Grafana has no endpoint to get a
        folder by name, so this searches the listing. Unlike the base class, it
        raises GrafanaAPIError if no folder matches, or if several folders have
        this name.
        """
        matches = [f for f in self.list(parent_uid) if f.get("title") == name]
        where = f" in the folder with uid {parent_uid}" if parent_uid else ""
        if not matches:
            raise GrafanaAPIError(f"Dashboard folder '{name}' does not exist{where}")
        if len(matches) > 1:
            uids = ", ".join(sorted(f["uid"] for f in matches))
            raise GrafanaAPIError(
                f"Several folders are named '{name}'{where} (uids: {uids}). "
                "Use the folder uid instead."
            )
        return matches[0]


class Dashboard:
    """
    A dashboard as Grafana returns it, from one of two places:

    - A lookup by uid, {"dashboard": ..., "meta": ...}, which has every field.
    - A search result, which keeps its fields at the top level and leaves out
      version, provisioned and the dashboard JSON.

    Which one it is is told from the "dashboard" key.
    """

    def __init__(self, response):
        self.response = response
        self.full = "dashboard" in response

    @property
    def model(self):
        """The dashboard JSON, or the search result fields."""
        return (self.response.get("dashboard") or {}) if self.full else self.response

    @property
    def meta(self):
        return (self.response.get("meta") or {}) if self.full else self.response

    @property
    def uid(self):
        return self.model.get("uid")

    @property
    def id(self):
        return self.model.get("id")

    @property
    def title(self):
        return self.model.get("title")

    @property
    def version(self):
        return self.model.get("version")

    @property
    def label(self):
        """How to name the dashboard in messages."""
        return self.title or f"with uid {self.uid}"

    @property
    def folder_uid(self):
        """The uid of the folder the dashboard is in, "" for the root folder."""
        return self.meta.get("folderUid") or ""

    def matches(self, other):
        """
        Whether this dashboard and other have the same dashboard JSON, apart
        from the fields Grafana manages, and are in the same folder. A save
        that would change neither is not needed.
        """
        return self._comparable() == other._comparable()

    def _comparable(self):
        model = {k: v for k, v in self.model.items() if k not in MANAGED_FIELDS}
        return self.folder_uid, model

    def to_dict(self):
        return self.response

    def to_output(self):
        """The dashboard as the modules return it."""
        return {
            "uid": self.uid,
            "id": self.id,
            "title": self.title,
            "url": self.meta.get("url"),
            "version": (
                self.model.get("version", self.meta.get("version"))
                if self.full
                else None
            ),
            "tags": self.model.get("tags") or [],
            "folderUid": self.folder_uid or None,
            "folderTitle": self.meta.get("folderTitle") or "General",
            "provisioned": self.meta.get("provisioned", False) if self.full else None,
            "model": self.model if self.full else None,
        }
