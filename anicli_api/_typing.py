# typing and imports compat

from typing_extensions import Final


class UnsetType:
    """sentinel type"""

    __slots__ = ()


UNSET: Final[UnsetType] = UnsetType()
