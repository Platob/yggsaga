"""Compact, sortable record lifecycle states."""

from enum import IntEnum


class State(IntEnum):
    """Useful cross-record lifecycle states in their expected order."""

    UNKNOWN = 0
    CREATED = 1
    PENDING = 2
    ACTIVE = 3
    SUSPENDED = 4
    PARTIALLY_FILLED = 5
    FILLED = 6
    SETTLED = 7
    CANCELLED = 8
    EXPIRED = 9
    REJECTED = 10
    FAILED = 11
    CLOSED = 12
    DELETED = 13

    def to_bytes(self) -> bytes:
        return int(self).to_bytes(4, byteorder="big", signed=False)

    def is_end(self) -> bool:
        """Return whether this state is a terminal lifecycle outcome."""
        return self in {
            State.FILLED,
            State.SETTLED,
            State.CANCELLED,
            State.EXPIRED,
            State.REJECTED,
            State.FAILED,
            State.CLOSED,
            State.DELETED,
        }

    @classmethod
    def from_name(cls, name: str, default: object = ...) -> "State | object":
        try:
            if not isinstance(name, str):
                raise TypeError("a state name must be a str")
            return cls[name]
        except (KeyError, TypeError):
            if default is ...:
                if not isinstance(name, str):
                    raise TypeError("a state name must be a str")
                raise ValueError(f"unknown state name: {name!r}")
            return default

    @classmethod
    def from_int(cls, value: int, default: object = ...) -> "State | object":
        try:
            if type(value) is not int:
                raise TypeError("a state integer value must be an int")
            if not 0 <= value <= 0xFFFFFFFF:
                raise ValueError("a state integer value must fit in 32 bits")
            return cls(value)
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    @classmethod
    def from_(cls, value: object, default: object = ...) -> "State | object":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls.from_name(value, default=default)
        if type(value) is int:
            return cls.from_int(value, default=default)
        if default is ...:
            raise TypeError(
                f"cannot parse State from {type(value).__name__}; "
                "expected State, name, or int"
            )
        return default

    def merge_with(
        self,
        other: object,
        default: object = ...,
    ) -> "State | object":
        """Return the later known lifecycle state."""
        try:
            parsed = State.from_(other)
            if not isinstance(parsed, State):
                raise TypeError("other did not resolve to a State")
            if self is State.UNKNOWN:
                return parsed
            if parsed is State.UNKNOWN:
                return self
            return self if self >= parsed else parsed
        except (TypeError, ValueError):
            if default is ...:
                raise
            return default

    def __bytes__(self) -> bytes:
        return self.to_bytes()

    def __int__(self) -> int:
        return self.value

    def __index__(self) -> int:
        return self.value

    def __hash__(self) -> int:
        return hash(self.value)

    def __repr__(self) -> str:
        return f"{type(self).__name__}.{self.name}"

    def __str__(self) -> str:
        return self.name

    def __format__(self, format_spec: str) -> str:
        if not format_spec:
            return self.name
        return format(self.value, format_spec)


__all__ = ["State"]
