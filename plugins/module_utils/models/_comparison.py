# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type


def matches(current, desired) -> bool:
    """Compare the fields that the resource model selects.

    Args:
        current: The existing resource.
        desired: The requested state of the same resource.

    Returns:
        True if the selected values match.
    """
    return current._comparable() == desired._comparable()
