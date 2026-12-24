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

from typing import Optional

from ._client import GrafanaAPIError
from ._api import GrafanaApi
from ..models._dashboard import ROOT_FOLDER_UID, Dashboard


class DashboardAPI(GrafanaApi):
    """
    API calls for dashboards in the client's active organization.
    """

    GET_BY_UID_PATH = "/api/dashboards/uid/"
    # 5000 is the most Grafana's search returns in one page.
    PAGE_SIZE = 5000

    def get_uid_by_id(self, dashboard_id: int):
        """Resolve a numeric dashboard ID in the active organization.

        Args:
            dashboard_id: The numeric dashboard ID.

        Returns:
            The matching UID or None if the search has no exact match.
        """
        hits = (
            self.client.request("GET", f"/api/search?dashboardIds={dashboard_id}") or []
        )
        for hit in hits:
            if hit["id"] == dashboard_id:
                return hit["uid"]
        return None

    def search_dashboards(
        self,
        query: Optional[str] = None,
        folder_uids: Optional[list] = None,
        tags: Optional[list] = None,
    ):
        """
        Search for dashboards, and get every page of the results.

        Args:
            query: Text to look for in dashboard titles. Grafana ignores case
                and also returns partial matches, so callers that want an exact
                title must filter the results.
            folder_uids: Only return dashboards directly in these folders. Use
                ROOT_FOLDER_UID for the root folder. All folders if None.
            tags: Only return dashboards that have every one of these tags.

        Returns:
            The search results. Each one has the dashboard's uid, title, tags,
            url and folder, but not the dashboard JSON.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
        """
        params = {"type": "dash-db"}
        if query:
            params["query"] = query
        if folder_uids:
            params["folderUIDs"] = list(folder_uids)
        if tags:
            params["tag"] = list(tags)
        return list(self._get_paged("/api/search", params))

    def find_by_title(self, title: str, folder_uid: Optional[str] = None):
        """
        Find the dashboards with exactly this title.

        Grafana allows several dashboards with the same title, even in one
        folder, so this can find more than one.

        Args:
            title: The title to match, with the same case.
            folder_uid: Only look directly in the folder with this uid. Use
                ROOT_FOLDER_UID for the root folder. Every folder if None.

        Returns:
            The search results for the matching dashboards, which can be empty.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
        """
        folder_uids = [folder_uid] if folder_uid else None
        return [
            hit
            for hit in self.search_dashboards(query=title, folder_uids=folder_uids)
            if hit.get("title") == title
        ]

    def save(
        self,
        model: dict,
        folder_uid: str,
        existing: Optional[Dashboard] = None,
        message: Optional[str] = None,
    ):
        """
        Create or update a dashboard.

        Args:
            model: The dashboard JSON to save.
            folder_uid: The uid of the folder to save the dashboard in, "" for
                the root folder.
            existing: The dashboard as it was read, to update it, or None to
                create one. Its uid and version replace those in model, and
                Grafana refuses the save if the dashboard changed since then.
            message: A message to save in the version history of the dashboard.

        Returns:
            Grafana's response, which has the uid, id, url and version of the
            saved dashboard but not the dashboard JSON.

        Raises:
            GrafanaAPIError: Grafana refused the save, for example because the
                dashboard changed since existing was read.
        """
        payload = {
            "dashboard": dict(model),
            "folderUid": folder_uid,
            "overwrite": False,
        }
        if existing:
            payload["dashboard"]["uid"] = existing.uid
            payload["dashboard"]["version"] = existing.version
        if message:
            payload["message"] = message
        return self.client.request("POST", "/api/dashboards/db", data=payload)


class FolderAPI(GrafanaApi):
    """
    API calls for folders in the client's active organization.
    """

    LIST_PATH = "/api/folders"
    GET_BY_UID_PATH = "/api/folders/"

    def list(self, parent_uid: Optional[str] = None, *, path: Optional[str] = None):
        """
        List the folders directly under a folder.

        This overrides GrafanaApi.list to add parent_uid.

        Args:
            parent_uid: The uid of the parent folder. The top level folders if
                None.
            path: Override the folder endpoint for this request.

        Returns:
            The folders, each with its uid and title.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
        """
        params = {"parentUid": parent_uid} if parent_uid else {}
        return list(self._get_paged(self._format_path("LIST_PATH", path=path), params))

    def get_by_uid_or_name(
        self, folder: Optional[str] = None, parent_uid: Optional[str] = None
    ):
        """
        Get the uid of a folder given by its uid or its title.

        Args:
            folder: The uid or the title of the folder. See find.
            parent_uid: The uid of the parent folder, to find a subfolder by its
                title. See find.

        Returns:
            The uid of the folder, or ROOT_FOLDER_UID for the root folder.

        Raises:
            GrafanaAPIError: No folder matches, or several folders have this
                title.
        """
        return self.find(folder, parent_uid)["uid"]

    def find(self, folder: Optional[str] = None, parent_uid: Optional[str] = None):
        """
        Find a folder given by its uid or its title.

        A uid is tried first, then a title.

        Args:
            folder: The uid or the title of the folder. None and an empty string
                mean the root folder. So does ROOT_FOLDER_UID, in any case, unless
                parent_uid is set: newer Grafana versions, such as 12.4 and 13,
                allow a subfolder to be titled "General".
            parent_uid: The uid of the parent folder. A title is looked up among
                the folders directly under it, or among the top level folders if
                None. A folder found by uid must be directly under it too.

        Returns:
            The folder as Grafana returns it, with at least its uid and title.
            The root folder is {"uid": ROOT_FOLDER_UID, "title": "General"}.

        Raises:
            GrafanaAPIError: No folder matches, or several folders have this
                title.
        """
        name = (folder or "").strip().lower()
        if not name or (name == ROOT_FOLDER_UID and not parent_uid):
            return {"uid": ROOT_FOLDER_UID, "title": "General"}
        return self.get_by_uid(folder, parent_uid) or self.get_by_name(
            folder, parent_uid
        )

    def get_by_uid(
        self, uid: str, parent_uid: Optional[str] = None, *, path: Optional[str] = None
    ):
        """
        Get a folder by its uid.

        This overrides GrafanaApi.get_by_uid to add parent_uid. An HTTP 403 is
        treated as a missing folder: see the comment below.

        Args:
            uid: The uid of the folder.
            parent_uid: If set, the folder must be directly under the folder with
                this uid.
            path: Override the folder endpoint for this request.

        Returns:
            The folder, or None if there is none, or if it is not directly under
            parent_uid.

        Raises:
            GrafanaAPIError: Grafana answered with an error other than HTTP 403
                or 404.
        """
        # Users without folders:read on every folder, such as Editors, get 403
        # instead of 404 for a uid that does not exist, so a title would never
        # reach the name lookup. A 403 is treated as "not a uid". A folder the
        # user really cannot read is not in the listing either, so it is then
        # reported as not existing.
        try:
            found = super().get_by_uid(uid, path=path)
        except GrafanaAPIError as e:
            if e.status != 403:
                raise
            return None
        if found and (not parent_uid or found.get("parentUid") == parent_uid):
            return found
        return None

    def get_by_name(
        self, name: str, parent_uid: Optional[str] = None, *, path: Optional[str] = None
    ):
        """
        Get a folder by its exact title.

        This overrides GrafanaApi.get_by_name. Grafana has no endpoint to get a
        folder by title, so this searches the listing. Unlike the base class, it
        raises an error rather than returning None when no folder matches.

        Args:
            name: The title of the folder, with the same case.
            parent_uid: The uid of the parent folder to look in. The top level
                folders if None.
            path: Override the folder endpoint for this request.

        Returns:
            The folder.

        Raises:
            GrafanaAPIError: No folder matches, or several folders have this
                title.
        """
        matches = [
            f for f in self.list(parent_uid, path=path) if f.get("title") == name
        ]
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
