# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#


class RestApiClient:
    """
    Connection options for modules built on the REST API client.

    Documented by the community.grafana.rest_api_client doc fragment; keep the
    two in step.
    """

    @staticmethod
    def argument_spec():
        """
        Get the argument spec of the connection options.

        Returns:
            A new dict, which the caller can update with its own options.
        """
        return dict(
            url=dict(aliases=["grafana_url"], type="str", required=True),
            url_username=dict(aliases=["grafana_user"], type="str", default="admin"),
            url_password=dict(
                aliases=["grafana_password"], type="str", default="admin", no_log=True
            ),
            grafana_api_key=dict(type="str", no_log=True),
            use_proxy=dict(type="bool", default=True),
            validate_certs=dict(type="bool", default=True),
            client_cert=dict(type="path"),
            client_key=dict(type="path"),
            timeout=dict(type="int", default=10),
        )

    @staticmethod
    def required_together():
        return [["url_username", "url_password"]]

    @staticmethod
    def mutually_exclusive():
        return [["url_username", "grafana_api_key"]]


class OrgResource:
    """
    Options for resources that belong to a Grafana organization.

    Documented by the community.grafana.org_resource doc fragment.
    """

    @staticmethod
    def argument_spec():
        return dict(
            org_id=dict(default=1, type="int"),
            org_name=dict(type="str"),
        )

    @staticmethod
    def mutually_exclusive():
        return [["org_id", "org_name"]]


class FolderResource:
    """
    Options for resources that belong in a Grafana folder.

    Documented by the community.grafana.folder_resource doc fragment.
    """

    @staticmethod
    def argument_spec():
        """
        Get the argument spec of the folder options.

        Returns:
            A new dict, which the caller can update with its own options.
        """
        return dict(
            folder=dict(type="str"),
            parent_folder=dict(type="str"),
        )

    @staticmethod
    def required_by():
        return {"parent_folder": "folder"}


class AnnotationResource:
    """Options for managing and finding Grafana annotations."""

    @staticmethod
    def argument_spec():
        """Build the argument specification for both annotation modules.

        Returns:
            dict: Shared annotation options for AnsibleModule.
        """
        return dict(
            annotation_id=dict(type="int"),
            dashboard_uid=dict(type="str"),
            panel_id=dict(type="int"),
            tags=dict(type="list", elements="str"),
            correlation_key=dict(type="str", no_log=False),
        )

    @staticmethod
    def required_by():
        """Return the dashboard requirement for panel annotations."""
        return {"panel_id": "dashboard_uid"}

    @staticmethod
    def validate(module):
        """Validate identifiers and times, then normalize tags in place.

        Args:
            module (AnsibleModule): The module whose parameters need validation.
        """
        p = module.params
        for field in (
            "annotation_id",
            "panel_id",
            "time",
            "time_end",
            "time_from",
            "time_to",
            "limit",
        ):
            if p.get(field) is not None and p[field] <= 0:
                module.fail_json(msg=f"{field} must be positive")
        for field in ("dashboard_uid", "text", "correlation_key"):
            if p.get(field) is not None and not p[field].strip():
                module.fail_json(msg=f"{field} cannot be empty")
        if p["panel_id"] is not None and p["dashboard_uid"] is None:
            module.fail_json(msg="panel_id requires dashboard_uid.")
        if p["tags"] is not None:
            from .models._annotation import normalize_tags

            try:
                p["tags"] = normalize_tags(p["tags"])
            except ValueError as error:
                module.fail_json(msg=f"Invalid tags parameter. {error}")
