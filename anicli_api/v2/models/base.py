from __future__ import annotations

import dataclasses
import json
import sys
import typing
from typing import Any, TypeVar

if sys.version_info >= (3, 10):
    import types

    _UNION_TYPES: tuple[type, ...] = (typing.Union, types.UnionType)
else:
    _UNION_TYPES = (typing.Union,)

T = TypeVar("T", bound="BaseDTO")


def _serialize_value(val: Any) -> Any:
    if isinstance(val, BaseDTO):
        return val.to_dict()
    if hasattr(val, "to_dict") and callable(val.to_dict):
        return val.to_dict()
    if isinstance(val, (list, tuple)):
        return [_serialize_value(item) for item in val]
    if isinstance(val, dict):
        return {k: _serialize_value(v) for k, v in val.items()}
    return val


def _deserialize_value(target_type: Any, val: Any) -> Any:
    if val is None:
        return None
    if target_type is Any or target_type is None:
        return val

    origin = typing.get_origin(target_type)
    args = typing.get_args(target_type)

    if origin in _UNION_TYPES:
        non_none = [a for a in args if a is not type(None)]
        if len(non_none) == 1:
            return _deserialize_value(non_none[0], val)
        for candidate in non_none:
            if isinstance(candidate, type) and issubclass(candidate, BaseDTO) and isinstance(val, dict):
                return candidate.from_dict(val)
            if isinstance(candidate, type) and isinstance(val, candidate):
                return val
        return val

    if origin in (list, tuple, typing.Sequence):
        item_type = args[0] if args else Any
        if isinstance(val, (list, tuple)):
            return [_deserialize_value(item_type, item) for item in val]
        return val

    if origin in (dict, typing.Mapping):
        val_type = args[1] if len(args) == 2 else Any
        if isinstance(val, dict):
            return {k: _deserialize_value(val_type, v) for k, v in val.items()}
        return val

    if isinstance(target_type, type) and issubclass(target_type, BaseDTO):
        if isinstance(val, dict):
            return target_type.from_dict(val)
        return val

    if hasattr(target_type, "from_dict") and callable(target_type.from_dict) and isinstance(val, dict):
        return target_type.from_dict(val)

    if target_type is str:
        return str(val) if val is not None else None
    if target_type is int:
        return int(val) if val is not None else None
    if target_type is float:
        return float(val) if val is not None else None
    if target_type is bool:
        return bool(val) if val is not None else None

    return val


class BaseDTO:
    """Zero-field serialization mixin for dataclass Data Transfer Objects."""

    def to_dict(self) -> dict[str, Any]:
        """Serialize DTO to a pure JSON-serializable dictionary."""
        result: dict[str, Any] = {}
        for f in dataclasses.fields(self):  # type: ignore[arg-type]
            val = getattr(self, f.name)
            result[f.name] = _serialize_value(val)
        return result

    def to_json(self, **kwargs: Any) -> str:
        """Serialize DTO to a JSON string."""
        return json.dumps(self.to_dict(), **kwargs)

    @classmethod
    def from_dict(cls: type[T], data: dict[str, Any]) -> T:
        """Construct a DTO instance from a dictionary."""
        if not isinstance(data, dict):
            raise TypeError(f"Expected dict for {cls.__name__}.from_dict, got {type(data).__name__}")

        try:
            type_hints = typing.get_type_hints(cls)
        except Exception:
            type_hints = {}

        kwargs: dict[str, Any] = {}
        for f in dataclasses.fields(cls):  # type: ignore[arg-type]
            if f.name in data:
                raw_val = data[f.name]
            elif f.name == "format" and "type" in data:
                raw_val = data["type"]
            else:
                continue

            field_type = type_hints.get(f.name, f.type)
            if raw_val is None and f.default_factory is not dataclasses.MISSING:
                kwargs[f.name] = f.default_factory()
            else:
                kwargs[f.name] = _deserialize_value(field_type, raw_val)

        return cls(**kwargs)

    @classmethod
    def from_json(cls: type[T], json_str: str, **kwargs: Any) -> T:
        """Construct a DTO instance from a JSON string."""
        data = json.loads(json_str, **kwargs)
        return cls.from_dict(data)


__all__ = ["BaseDTO"]
