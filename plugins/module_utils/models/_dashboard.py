# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

"""
Dashboards, as Grafana returns them and as a user wants them to be.

This file has no dependency on AnsibleModule and sends no requests.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from typing import Optional

# Fields of the dashboard JSON that Grafana manages.
MANAGED_FIELDS = ("id", "version")

# The uid Grafana's search accepts for the root ("General") folder. Dashboards
# report "" instead, see Dashboard.folder_uid.
ROOT_FOLDER_UID = "general"


class Dashboard:
    """
    A dashboard in the shape Grafana returns it, from one of two places:

    - A lookup by uid, {"dashboard": ..., "meta": ...}, which has every field.
      DesiredDashboard and the result of DesiredDashboard.update use this shape
      too.
    - A search result, which keeps its fields at the top level and leaves out
      version, provisioned and the dashboard JSON.

    Which one it is is told from the "dashboard" key.
    """

    def __init__(self, response: dict):
        """
        Wrap a response from Grafana.

        Args:
            response: A lookup by uid, {"dashboard": ..., "meta": ...}, or a
                search result.
        """
        self.response = response
        self.full = "dashboard" in response

    @property
    def model(self):
        """
        The dashboard JSON, or the fields of a search result.
        """
        return (self.response.get("dashboard") or {}) if self.full else self.response

    @property
    def meta(self):
        """
        The meta of a lookup by uid, or the fields of a search result.
        """
        return (self.response.get("meta") or {}) if self.full else self.response

    @property
    def uid(self):
        """
        The uid of the dashboard, or None if it has none yet.
        """
        return self.model.get("uid")

    @property
    def id(self):
        """
        The numeric id of the dashboard, or None if Grafana has not saved it.
        """
        return self.model.get("id")

    @property
    def title(self):
        """
        The title of the dashboard.
        """
        return self.model.get("title")

    @property
    def version(self):
        """
        The version of the dashboard JSON, or None if it is not known.
        """
        return self.model.get("version")

    @property
    def label(self):
        """
        How to name the dashboard in messages.
        """
        return self.title or f"with uid {self.uid}"

    @property
    def folder_uid(self):
        """
        The uid of the folder the dashboard is in, "" for the root folder.
        """
        uid = self.meta.get("folderUid") or ""
        return "" if uid == ROOT_FOLDER_UID else uid

    def matches(self, other: "Dashboard"):
        """
        Check whether saving one dashboard over the other would change nothing.

        Args:
            other: The dashboard to compare with, usually the existing one.

        Returns:
            True if both have the same dashboard JSON, apart from the fields
            Grafana manages, and are in the same folder.
        """
        return self._comparable() == other._comparable()

    def _comparable(self):
        """
        Get what matches compares.

        Returns:
            A tuple of the folder uid and the dashboard JSON without the fields
            Grafana manages.
        """
        model = {k: v for k, v in self.model.items() if k not in MANAGED_FIELDS}
        return self.folder_uid, model

    def to_dict(self):
        """
        Get the response this dashboard wraps.

        Returns:
            The response, as given to the constructor.
        """
        return self.response

    def to_output(self):
        """
        Format the dashboard the way the modules return it.

        Returns:
            A dict with the uid, id, title, url, version, tags, folderUid,
            folderTitle, provisioned and model of the dashboard. A search result
            has no version, provisioned or model, so those are None.
        """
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


class DesiredDashboard(Dashboard):
    """
    The dashboard the module wants: the dashboard JSON from the options, and
    the folder it should be in. Grafana has not seen it, so its meta only holds
    the folder, and only if the folder option is set.

    folder is the folder as FolderAPI.find returns it, or None if the folder
    option is not set. A dashboard without a folder is created in the root
    folder, and an existing one stays where it is.
    """

    def __init__(self, model: dict, folder: Optional[dict] = None):
        """
        Build the desired dashboard.

        Args:
            model: The dashboard JSON to save, or for state=absent and
                state=export only the uid and title to find it by.
            folder: The folder as FolderAPI.find returns it, or None if the
                folder option is not set.
        """
        meta = {}
        if folder is not None:
            meta["folderUid"] = folder["uid"]
            meta["folderTitle"] = folder["title"]
        super().__init__({"dashboard": model, "meta": meta})

    def update(self, existing: Optional[Dashboard] = None):
        """
        Apply this dashboard on top of the existing one.

        The dashboard JSON is replaced whole by this one. The uid, id and
        version come from existing, with the version one higher, as a save
        makes it. The folder is this one if it is set, otherwise the folder of
        existing, or the root folder for a new dashboard. The rest of the meta
        is kept from existing, so some of it, such as the url after a rename,
        can be out of date.

        Args:
            existing: The dashboard as it is now, or None if it does not exist
                yet.

        Returns:
            A Dashboard as Grafana will hold it once this one is saved over
            existing, or created if existing is None.
        """
        model = dict(self.model)
        if existing is None:
            meta = {"folderUid": "", "folderTitle": "General"}
        else:
            meta = dict(existing.meta)
            # update the UID if its None or an empty string (gaurd against
            # bad user input)
            if not self.uid:
                model["uid"] = existing.uid
            model["id"] = existing.id
            model["version"] = (existing.version or 0) + 1
        meta.update(self.meta)
        return Dashboard({"dashboard": model, "meta": meta})
