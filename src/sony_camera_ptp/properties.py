"""Sony extended device-property dataset parsing and encoding."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple


_INTEGER_TYPES = {
    0x0001: (1, True),
    0x0002: (1, False),
    0x0003: (2, True),
    0x0004: (2, False),
    0x0005: (4, True),
    0x0006: (4, False),
    0x0007: (8, True),
    0x0008: (8, False),
    0x0009: (16, True),
    0x000A: (16, False),
}
_ARRAY_TYPES = {
    0x4001: (1, True),
    0x4002: (1, False),
    0x4003: (2, True),
    0x4004: (2, False),
    0x4005: (4, True),
    0x4006: (4, False),
    0x4007: (8, True),
    0x4008: (8, False),
    0x4009: (16, True),
    0x400A: (16, False),
}


@dataclass(frozen=True)
class DevicePropertyInfo:
    """Parsed Sony extended property information."""

    property_code: int
    data_type: int
    get_set: int
    is_enable: int
    form_flag: int
    default_value: Any = None
    current_value: Any = None
    minimum_value: Any = None
    maximum_value: Any = None
    step_size: Any = None
    values: Tuple[Any, ...] = ()

    @property
    def writable(self) -> bool:
        return self.get_set != 0

    @property
    def enabled(self) -> bool:
        return self.is_enable == 1


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def take(self, size: int) -> bytes:
        if size < 0 or self.offset + size > len(self.data):
            raise ValueError("truncated Sony device-property dataset")
        value = self.data[self.offset:self.offset + size]
        self.offset += size
        return value

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return int.from_bytes(self.take(2), "little")

    def u32(self) -> int:
        return int.from_bytes(self.take(4), "little")

    def u64(self) -> int:
        return int.from_bytes(self.take(8), "little")


def _read_integer(reader: _Reader, size: int, signed: bool) -> int:
    return int.from_bytes(reader.take(size), "little", signed=signed)


def _read_ptp_string(reader: _Reader) -> str:
    count = reader.u8()
    raw = reader.take(count * 2)
    return raw.decode("utf-16-le", errors="replace").rstrip("\0")


def _read_value(reader: _Reader, data_type: int) -> Any:
    if data_type == 0xFFFF:
        return _read_ptp_string(reader)
    if data_type in _INTEGER_TYPES:
        size, signed = _INTEGER_TYPES[data_type]
        return _read_integer(reader, size, signed)
    if data_type in _ARRAY_TYPES:
        size, signed = _ARRAY_TYPES[data_type]
        count = reader.u32()
        return tuple(_read_integer(reader, size, signed) for _ in range(count))
    raise ValueError(f"unsupported Sony property data type 0x{data_type:04X}")


def parse_device_properties(data: bytes) -> Dict[int, DevicePropertyInfo]:
    """Parse the payload returned by ``SONY_GETALLEXTDEVICEPROPINFO``."""
    reader = _Reader(data)
    if len(data) < 8:
        raise ValueError("device-property dataset is missing its count")
    count = reader.u64()
    result: Dict[int, DevicePropertyInfo] = {}
    for _ in range(count):
        property_code = reader.u16()
        data_type = reader.u16()
        get_set = reader.u8()
        is_enable = reader.u8()
        default_value = _read_value(reader, data_type)
        current_value = _read_value(reader, data_type)
        form_flag = reader.u8()
        minimum = maximum = step = None
        values: Tuple[Any, ...] = ()
        if form_flag == 1 and data_type in _INTEGER_TYPES:
            size, signed = _INTEGER_TYPES[data_type]
            minimum = _read_integer(reader, size, signed)
            maximum = _read_integer(reader, size, signed)
            step = _read_integer(reader, size, signed)
        elif form_flag == 2 and data_type in _INTEGER_TYPES:
            size, signed = _INTEGER_TYPES[data_type]
            first_count = reader.u16()
            parsed = [_read_integer(reader, size, signed) for _ in range(first_count)]
            # Camera Remote Command 2.02.00's v3 parser reads a second
            # enumeration block. Older bodies may omit it, so accept both.
            if reader.offset + 2 <= len(data):
                second_count = int.from_bytes(data[reader.offset:reader.offset + 2], "little")
                remaining = len(data) - reader.offset - 2
                if second_count <= remaining // size:
                    reader.offset += 2
                    parsed.extend(_read_integer(reader, size, signed) for _ in range(second_count))
            values = tuple(parsed)
        result[property_code] = DevicePropertyInfo(
            property_code=property_code,
            data_type=data_type,
            get_set=get_set,
            is_enable=is_enable,
            form_flag=form_flag,
            default_value=default_value,
            current_value=current_value,
            minimum_value=minimum,
            maximum_value=maximum,
            step_size=step,
            values=values,
        )
    return result


def encode_property_value(info: DevicePropertyInfo, value: Any) -> bytes:
    """Encode a Python value for ``SONY_SETEXTDEVICEPROPVALUE``."""
    if isinstance(value, bytes):
        return value
    if info.data_type == 0xFFFF:
        text = str(value)
        encoded = text + "\0"
        return bytes([len(encoded)]) + encoded.encode("utf-16-le")
    if info.data_type in _INTEGER_TYPES:
        size, signed = _INTEGER_TYPES[info.data_type]
        return int(value).to_bytes(size, "little", signed=signed)
    if info.data_type in _ARRAY_TYPES:
        size, signed = _ARRAY_TYPES[info.data_type]
        values = tuple(value)
        return len(values).to_bytes(4, "little") + b"".join(
            int(item).to_bytes(size, "little", signed=signed) for item in values
        )
    raise ValueError(f"unsupported Sony property data type 0x{info.data_type:04X}")
