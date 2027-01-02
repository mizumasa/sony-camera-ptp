"""ctypes declarations for the small, stable C ABI in native/."""

from __future__ import annotations

import ctypes
import os
import platform
from pathlib import Path
from typing import Iterable, Union

from .errors import NativeBackendUnavailableError, PtpError


class _DeviceInfo(ctypes.Structure):
    _fields_ = [
        ("bus_number", ctypes.c_int32),
        ("device_address", ctypes.c_int32),
        ("vendor_id", ctypes.c_uint16),
        ("product_id", ctypes.c_uint16),
        ("manufacturer", ctypes.c_char * 64),
        ("product", ctypes.c_char * 128),
        ("serial_number", ctypes.c_char * 128),
    ]


class _Response(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_uint16),
        ("session_id", ctypes.c_uint32),
        ("transaction_id", ctypes.c_uint32),
        ("params", ctypes.c_uint32 * 5),
        ("param_count", ctypes.c_uint8),
    ]


def _text(value: bytes) -> str:
    return value.split(b"\0", 1)[0].decode("utf-8", errors="replace")


def _library_names() -> Iterable[str]:
    override = os.environ.get("SONY_CAMERA_NATIVE_LIBRARY")
    if override:
        yield override
    system = platform.system()
    if system == "Windows":
        yield "sony_camera_bridge.dll"
    elif system == "Darwin":
        yield "libsony_camera_bridge.dylib"
    else:
        yield "libsony_camera_bridge.so"


def _candidate_paths() -> Iterable[Union[Path, str]]:
    for name in _library_names():
        yield name
        yield Path(__file__).resolve().parent / name
        yield Path(__file__).resolve().parent / "native" / name


def _load_library() -> ctypes.CDLL:
    errors = []
    for candidate in _candidate_paths():
        try:
            return ctypes.CDLL(str(candidate))
        except OSError as exc:
            errors.append(f"{candidate}: {exc}")
    detail = "\n".join(errors)
    raise NativeBackendUnavailableError(
        "Native backend is not installed. Build native/sony_camera_bridge.cpp "
        f"and set SONY_CAMERA_NATIVE_LIBRARY if needed.\n{detail}"
    )


class NativeBackend:
    def __init__(self) -> None:
        self.lib = _load_library()
        self._configure()

    def _configure(self) -> None:
        lib = self.lib
        lib.sc_enumerate.argtypes = [ctypes.POINTER(_DeviceInfo), ctypes.c_size_t]
        lib.sc_enumerate.restype = ctypes.c_size_t
        lib.sc_open.argtypes = [ctypes.c_int32, ctypes.c_int32]
        lib.sc_open.restype = ctypes.c_void_p
        lib.sc_close.argtypes = [ctypes.c_void_p]
        lib.sc_close.restype = ctypes.c_int
        lib.sc_open_session.argtypes = [ctypes.c_void_p]
        lib.sc_open_session.restype = ctypes.c_int
        lib.sc_close_session.argtypes = [ctypes.c_void_p]
        lib.sc_close_session.restype = ctypes.c_int
        lib.sc_send.argtypes = [
            ctypes.c_void_p, ctypes.c_uint16, ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint8, ctypes.c_void_p, ctypes.c_uint32,
            ctypes.POINTER(_Response),
        ]
        lib.sc_send.restype = ctypes.c_int
        lib.sc_receive.argtypes = [
            ctypes.c_void_p, ctypes.c_uint16, ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint8, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(_Response),
        ]
        lib.sc_receive.restype = ctypes.c_int
        lib.sc_wait_event.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Response)]
        lib.sc_wait_event.restype = ctypes.c_int
        lib.sc_reset.argtypes = [ctypes.c_void_p]
        lib.sc_reset.restype = ctypes.c_int
        lib.sc_clear_halt.argtypes = [ctypes.c_void_p]
        lib.sc_clear_halt.restype = ctypes.c_int
        lib.sc_free_data.argtypes = [ctypes.c_void_p]
        lib.sc_free_data.restype = None
        lib.sc_last_error.argtypes = []
        lib.sc_last_error.restype = ctypes.c_char_p

    def last_error(self) -> str:
        value = self.lib.sc_last_error()
        return value.decode("utf-8", errors="replace") if value else "native error"

    def enumerate(self) -> list[_DeviceInfo]:
        capacity = 64
        items = (_DeviceInfo * capacity)()
        count = min(self.lib.sc_enumerate(items, capacity), capacity)
        return list(items[:count])

    def open(self, bus: int, address: int) -> int:
        handle = self.lib.sc_open(bus, address)
        if not handle:
            raise PtpError(self.last_error())
        return int(handle)

    def close(self, handle: int) -> None:
        code = self.lib.sc_close(handle)
        if code != 0:
            raise PtpError(self.last_error(), code)

    def _params(self, params: Iterable[int]):
        values = list(params)
        if len(values) > 5:
            raise ValueError("PTP supports at most five parameters")
        return (ctypes.c_uint32 * 5)(*(values + [0] * (5 - len(values))))

    def send(self, handle: int, code: int, params: Iterable[int], data: bytes = b"") -> _Response:
        values = list(params)
        cparams = self._params(values)
        response = _Response()
        payload = ctypes.create_string_buffer(data) if data else None
        rc = self.lib.sc_send(handle, code, cparams, len(values), payload, len(data), ctypes.byref(response))
        if rc != 0:
            raise PtpError(self.last_error(), rc)
        return response

    def receive(self, handle: int, code: int, params: Iterable[int]) -> tuple[bytes, _Response]:
        values = list(params)
        cparams = self._params(values)
        data_ptr = ctypes.c_void_p()
        data_size = ctypes.c_uint32()
        response = _Response()
        rc = self.lib.sc_receive(
            handle, code, cparams, len(values), ctypes.byref(data_ptr),
            ctypes.byref(data_size), ctypes.byref(response)
        )
        if rc != 0:
            raise PtpError(self.last_error(), rc)
        try:
            data = ctypes.string_at(data_ptr, data_size.value) if data_ptr else b""
        finally:
            if data_ptr:
                self.lib.sc_free_data(data_ptr)
        return data, response

    def wait_event(self, handle: int) -> _Response:
        event = _Response()
        rc = self.lib.sc_wait_event(handle, ctypes.byref(event))
        if rc != 0:
            raise PtpError(self.last_error(), rc)
        return event

    def reset(self, handle: int) -> None:
        code = self.lib.sc_reset(handle)
        if code != 0:
            raise PtpError(self.last_error(), code)

    def clear_halt(self, handle: int) -> None:
        code = self.lib.sc_clear_halt(handle)
        if code != 0:
            raise PtpError(self.last_error(), code)

    def open_session(self, handle: int) -> None:
        self.send(handle, 0x1002, [1])

    def close_session(self, handle: int) -> None:
        self.send(handle, 0x1003, [])


def device_info(native_info: _DeviceInfo) -> dict[str, object]:
    return {
        "bus_number": native_info.bus_number,
        "device_address": native_info.device_address,
        "vendor_id": native_info.vendor_id,
        "product_id": native_info.product_id,
        "manufacturer": _text(native_info.manufacturer),
        "product": _text(native_info.product),
        "serial_number": _text(native_info.serial_number),
    }
