# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

"""
Base class for the models of one kind of Grafana object.

This file has no dependency on AnsibleModule and sends no requests.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from abc import ABC, abstractmethod


class GrafanaModel(ABC):
    """
    One Grafana object, such as a dashboard or a datasource, wrapping the dict
    Grafana returns for it, or the dict a module builds from its options.

    Subclasses say which of their fields a save writes, by setting one of
    WRITABLE_FIELDS or MANAGED_FIELDS but not both, and which dict holds those
    fields, by overriding fields if it is not the whole response.
    writable_values is built on those.

    Subclasses define comparable_state, which says what a save writes, and
    to_output, which says how the modules return the object. matches and
    diff_model are built on those, and subclasses override _to_diff only if
    their object needs it, for example because it holds secrets.

    Models are not compared with ==. Two objects can differ, for example in
    their id or version, and still be the same as far as a save is concerned.
    """

    # The fields a save writes, for an object whose fields Grafana fixes. Any
    # other field is read only. None if the object can have any field, such as
    # the dashboard JSON, in which case MANAGED_FIELDS is used instead.
    WRITABLE_FIELDS = None
    # The fields Grafana sets itself, for an object that can have any field.
    # Every other field is writable. Must be empty if WRITABLE_FIELDS is set.
    MANAGED_FIELDS = ()

    def __init_subclass__(cls, **kwargs):
        """
        Check that the subclass does not set both WRITABLE_FIELDS and
        MANAGED_FIELDS, including through the classes it inherits from.

        Raises:
            TypeError: Both are set.
        """
        super().__init_subclass__(**kwargs)
        if cls.WRITABLE_FIELDS is not None and cls.MANAGED_FIELDS:
            raise TypeError(
                f"{cls.__name__} sets both WRITABLE_FIELDS and MANAGED_FIELDS, "
                "but only one of them can be used"
            )

    def __init__(self, response: dict):
        """
        Wrap an object.

        Args:
            response: The object, as Grafana returns it or as the module
                builds it.
        """
        self.response = response

    @property
    def fields(self):
        """
        The fields of the object, the dict that WRITABLE_FIELDS and
        MANAGED_FIELDS name keys of. The whole response, unless a subclass
        overrides this.
        """
        return self.response

    @property
    def uid(self):
        """
        The uid of the object, or None if it has none yet.
        """
        return self.fields.get("uid")

    def writable_values(self):
        """
        Get the values of the fields of the object that a save writes.

        Returns:
            A new dict, from field name to value, of the WRITABLE_FIELDS that
            the object has, or if WRITABLE_FIELDS is None, of every field not in
            MANAGED_FIELDS.
        """
        fields = self.fields
        if self.WRITABLE_FIELDS is None:
            return {k: v for k, v in fields.items() if k not in self.MANAGED_FIELDS}
        return {k: fields[k] for k in self.WRITABLE_FIELDS if k in fields}

    @abstractmethod
    def comparable_state(self):
        """
        Get the parts of the object that a save writes.

        This is usually writable_values, normalized and with anything a save
        writes outside of fields added, such as the folder of a dashboard. It
        leaves out what Grafana manages, such as ids and versions, so that an
        object built from the module options can be compared with the one
        Grafana holds. If two objects have equal comparable states, saving
        one over the other changes nothing. A subclass whose objects have parts
        that cannot be compared, such as secrets, also overrides matches.

        Returns:
            A value built only from dicts, lists, tuples and scalars, so that ==
            compares it and pytest can show a diff when a test fails.
        """

    def matches(self, other: "GrafanaModel"):
        """
        Check whether saving one object over the other would change nothing.

        Args:
            other: The object to compare with, usually the existing one.

        Returns:
            True if both have the same comparable state, so the save can be
            skipped.
        """
        return self.comparable_state() == other.comparable_state()

    def to_dict(self):
        """
        Get the dict this object wraps.

        Returns:
            The dict, as given to the constructor, unredacted.
        """
        return self.response

    @abstractmethod
    def to_output(self):
        """
        Format the object the way the modules return it.

        Returns:
            A dict that can go in the module result. Secrets in it are
            redacted.
        """

    def _to_diff(self):
        """
        Format the object for one side of the diff of a module.

        Returns:
            The same dict as to_output. Subclasses override this if their diff
            should differ from their output.
        """
        return self.to_output()

    @staticmethod
    def diff_model(before: "GrafanaModel", after: "GrafanaModel"):
        """
        Build the diff of a module result from two models.

        Args:
            before: The model as it is now, or None if it does not exist yet.
            after: The model as a save would leave the object, or None for a
                delete.

        Returns:
            A dict holding the _to_diff view of before under "before" and of
            after under "after", either one None for a missing side.
        """
        return {
            "before": before._to_diff() if before else None,
            "after": after._to_diff() if after else None,
        }
