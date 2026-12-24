from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest
import yaml

from ansible_collections.community.grafana.plugins.doc_fragments import (
    annotation_resource,
    folder_resource,
    org_resource,
    rest_api_client,
)
from ansible_collections.community.grafana.plugins.module_utils._arg_spec_fragments import (
    AnnotationResource,
    FolderResource,
    OrgResource,
    RestApiClient,
)


def test_rest_api_client_spec():
    spec = RestApiClient.argument_spec()

    assert spec["url"]["required"] is True
    assert spec["url"]["aliases"] == ["grafana_url"]
    assert spec["url_username"]["default"] == "admin"
    assert spec["url_password"]["no_log"] is True
    assert spec["grafana_api_key"]["no_log"] is True
    assert spec["validate_certs"]["default"] is True
    assert spec["use_proxy"]["default"] is True
    assert spec["timeout"] == {"type": "int", "default": 10}


def test_rest_api_client_constraints():
    assert RestApiClient.required_together() == [["url_username", "url_password"]]
    assert RestApiClient.mutually_exclusive() == [["url_username", "grafana_api_key"]]


def test_org_resource():
    assert OrgResource.argument_spec() == {
        "org_id": {"default": 1, "type": "int"},
        "org_name": {"type": "str"},
    }
    assert OrgResource.mutually_exclusive() == [["org_id", "org_name"]]


def test_folder_resource():
    assert FolderResource.argument_spec() == {
        "folder": {"type": "str"},
        "parent_folder": {"type": "str"},
    }
    assert FolderResource.required_by() == {"parent_folder": "folder"}


def test_argument_spec_is_a_new_dict():
    spec = RestApiClient.argument_spec()
    spec["url"]["required"] = False

    assert RestApiClient.argument_spec()["url"]["required"] is True


@pytest.mark.parametrize(
    "spec_class, fragment",
    [
        pytest.param(RestApiClient, rest_api_client, id="rest_api_client"),
        pytest.param(OrgResource, org_resource, id="org_resource"),
        pytest.param(AnnotationResource, annotation_resource, id="annotation_resource"),
        pytest.param(FolderResource, folder_resource, id="folder_resource"),
    ],
)
def test_spec_matches_doc_fragment(spec_class, fragment):
    """The argument spec and its doc fragment must be kept in step."""
    doc = yaml.safe_load(fragment.ModuleDocFragment.DOCUMENTATION)["options"]
    spec = spec_class.argument_spec()

    assert set(doc) == set(spec)
    for name, option in spec.items():
        documented = doc[name]
        assert documented["type"] == option["type"], name
        assert documented.get("default") == option.get("default"), name
        assert documented.get("required", False) == option.get("required", False), name
        assert documented.get("aliases", []) == option.get("aliases", []), name
