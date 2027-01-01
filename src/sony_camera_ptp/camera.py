from __future__ import annotations

import contextlib
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional, Sequence, Union

from ._native import NativeBackend, device_info


@dataclass(frozen=True)
class CameraInfo:
    bus_number: int
    device_address: int
    vendor_id: int
    product_id: int
    manufacturer: str
    product: str
    serial_number: str

    @property
    def key(self) -> tuple[int, int]:
        return self.bus_number, self.device_address


@dataclass(frozen=True)
class Response:
    code: int
    session_id: int
    transaction_id: int
    params: tuple[int, ...]


def _response(native_response) -> Response:
    count = min(native_response.param_count, 5)
    return Response(
        code=native_response.code,
        session_id=native_response.session_id,
        transaction_id=native_response.transaction_id,
        params=tuple(native_response.params[:count]),
    )


class Camera:
    """A connection to one physical camera."""

    def __init__(self, backend: NativeBackend, info: CameraInfo, handle: int):
        self._backend = backend
        self.info = info
        self._handle = handle
        self._session_open = False

    def __enter__(self) -> "Camera":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    @property
    def connected(self) -> bool:
        return self._handle is not None

    def close(self) -> None:
        if self._handle is None:
            return
        if self._session_open:
            with contextlib.suppress(Exception):
                self.close_session()
        self._backend.close(self._handle)
        self._handle = None

    def open_session(self) -> None:
        self._require_connection()
        self._backend.open_session(self._handle)
        self._session_open = True

    def close_session(self) -> None:
        self._require_connection()
        self._backend.close_session(self._handle)
        self._session_open = False

    def authenticate(self) -> None:
        """Run the SDIO authentication sequence used by the SDK sample."""
        self.receive(0x9201, [1, 0, 0])
        self.receive(0x9201, [2, 0, 0])
        version = 0
        while version != 0x012C:
            data, _ = self.receive(0x9202, [0x012C])
            if len(data) >= 2:
                version = int.from_bytes(data[:2], "little")
        self.receive(0x9201, [3, 0, 0])

    def send(self, opcode: int, params: Sequence[int] = (), data: bytes = b"") -> Response:
        self._require_connection()
        return _response(self._backend.send(self._handle, opcode, params, data))

    def receive(self, opcode: int, params: Sequence[int] = ()) -> tuple[bytes, Response]:
        self._require_connection()
        data, response = self._backend.receive(self._handle, opcode, params)
        return data, _response(response)

    def get_object(self, handle: int) -> bytes:
        return self.receive(0x1009, [handle])[0]

    def get_live_view(self) -> bytes:
        """Return the vendor live-view object payload.

        The SDK sample uses object handle 0xFFFFC002 for live view.
        """
        return self.get_object(0xFFFFC002)

    def get_all_properties_raw(self) -> bytes:
        return self.receive(0x9209)[0]

    def set_property_raw(self, property_code: int, value: bytes) -> Response:
        return self.send(0x9205, [property_code], value)

    def control_device(self, property_code: int, value: int, size: int = 4) -> Response:
        if size not in (2, 4):
            raise ValueError("control_device data size must be 2 or 4")
        return self.send(0x9207, [property_code], int(value).to_bytes(size, "little"))

    def capture(self) -> Response:
        """Trigger S1/S2 using the operation sequence from the SDK sample."""
        self.control_device(0xD2C1, 0x0002, size=2)
        time.sleep(1.5)
        self.control_device(0xD2C2, 0x0002, size=2)
        time.sleep(1.5)
        response = self.control_device(0xD2C2, 0x0001, size=2)
        time.sleep(1.5)
        self.control_device(0xD2C1, 0x0001, size=2)
        return response

    def capture_to(self, path: Union[str, Path], object_handle: int) -> Path:
        output = Path(path)
        output.write_bytes(self.get_object(object_handle))
        return output

    def _require_connection(self) -> None:
        if self._handle is None:
            raise RuntimeError("camera is not connected")


class CameraManager:
    """Enumerate and manage any number of cameras independently."""

    def __init__(self, backend: Optional[NativeBackend] = None):
        self._backend = backend or NativeBackend()

    def enumerate(self) -> list[CameraInfo]:
        return [CameraInfo(**device_info(item)) for item in self._backend.enumerate()]

    def connect(self, info: CameraInfo) -> Camera:
        handle = self._backend.open(info.bus_number, info.device_address)
        return Camera(self._backend, info, handle)

    @contextlib.contextmanager
    def connect_all(self, infos: Optional[Iterable[CameraInfo]] = None) -> Iterator[list[Camera]]:
        cameras: list[Camera] = []
        try:
            for info in (self.enumerate() if infos is None else infos):
                cameras.append(self.connect(info))
            yield cameras
        finally:
            for camera in cameras:
                camera.close()
