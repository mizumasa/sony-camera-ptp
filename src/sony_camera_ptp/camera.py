from __future__ import annotations

import contextlib
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional, Sequence, Union

from ._native import NativeBackend, device_info


STILL_OBJECT_HANDLE = 0xFFFFC001
EVENT_OBJECT_ADDED = 0xC201
PROPERTY_DIAL_MODE = 0xD25A
PROPERTY_OPERATING_MODE = 0x5013
PROPERTY_SAVE_MEDIA = 0xD222
SAVE_MEDIA_VALUES = {
    "host": 0x0001,
    "camera": 0x0010,
    "both": 0x0011,
}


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


@dataclass(frozen=True)
class CaptureResult:
    """Result of a still-image capture."""

    response: Response
    object_handle: int
    path: Optional[Path]
    size: int


@dataclass(frozen=True)
class ObjectInfo:
    """Minimal PTP object information needed to download an image."""

    object_handle: int
    compressed_size: int
    filename: Optional[str]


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
        self._authenticated = False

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
        self._authenticated = False

    def close_session(self) -> None:
        self._require_connection()
        self._backend.close_session(self._handle)
        self._session_open = False
        self._authenticated = False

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
        self._authenticated = True

    def send(self, opcode: int, params: Sequence[int] = (), data: bytes = b"") -> Response:
        self._require_connection()
        return _response(self._backend.send(self._handle, opcode, params, data))

    def receive(self, opcode: int, params: Sequence[int] = ()) -> tuple[bytes, Response]:
        self._require_connection()
        data, response = self._backend.receive(self._handle, opcode, params)
        return data, _response(response)

    def get_object(self, handle: int) -> bytes:
        return self.receive(0x1009, [handle])[0]

    def get_object_info(self, handle: int) -> ObjectInfo:
        """Return the compressed size advertised by the camera for an object."""
        data, _ = self.receive(0x1008, [handle])
        if len(data) < 12:
            raise RuntimeError(
                f"camera returned an incomplete object-info dataset for 0x{handle:08X}"
            )
        return ObjectInfo(
            handle,
            int.from_bytes(data[8:12], "little"),
            self._read_ptp_string(data, 52),
        )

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

    def wait_event(self) -> Response:
        """Wait for and return the next camera event."""
        self._require_connection()
        return _response(self._backend.wait_event(self._handle))

    def capture_still(
        self,
        output_path: Optional[Union[str, Path]] = None,
        *,
        timeout: float = 30.0,
        save_media: Union[str, int] = "both",
    ) -> CaptureResult:
        """Capture one still image and optionally save it to ``output_path``.

        This follows the Camera Remote Command sample flow: authenticate, switch
        to still shooting mode, select the host as the save destination, trigger
        the shutter, wait for the object-added event, and download the image.
        The session must already be open with :meth:`open_session`.

        ``save_media`` can be ``"host"`` (PC only), ``"camera"`` (memory
        card only), ``"both"`` (PC and memory card), or the corresponding
        numeric value ``0x0001``, ``0x0010``, or ``0x0011``.
        """
        self._require_session()
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")

        media_value = self._save_media_value(save_media)
        self._prepare_still_capture(media_value)
        response = self.capture()
        object_handle = self._wait_for_object_added(timeout)
        object_info, image = self._download_captured_object(object_handle, timeout)

        output = self._resolve_output_path(output_path, object_info)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(image)

        return CaptureResult(response, object_handle, output, len(image))

    def capture_to(
        self,
        path: Union[str, Path],
        object_handle: int = STILL_OBJECT_HANDLE,
    ) -> Path:
        """Download a camera object to a local path.

        ``object_handle`` defaults to the still-image handle used by the SDK
        sample. For a newly captured image, prefer :meth:`capture_still`, which
        obtains the handle from the camera event.
        """
        output = Path(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(self.get_object(object_handle))
        return output

    def _prepare_still_capture(self, save_media: int) -> None:
        if not self._authenticated:
            self.authenticate()
        self.set_property_raw(PROPERTY_DIAL_MODE, b"\x01")
        self.set_property_raw(PROPERTY_OPERATING_MODE, (1).to_bytes(4, "little"))
        self.set_property_raw(PROPERTY_SAVE_MEDIA, save_media.to_bytes(2, "little"))

    @staticmethod
    def _save_media_value(save_media: Union[str, int]) -> int:
        if isinstance(save_media, str):
            try:
                return SAVE_MEDIA_VALUES[save_media.lower()]
            except KeyError as exc:
                choices = ", ".join(SAVE_MEDIA_VALUES)
                raise ValueError(f"save_media must be one of: {choices}") from exc
        if save_media in SAVE_MEDIA_VALUES.values():
            return save_media
        raise ValueError("save_media must be 0x0001, 0x0010, or 0x0011")

    def _wait_for_object_added(self, timeout: float) -> int:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            event = self.wait_event()
            if event.code == EVENT_OBJECT_ADDED:
                if not event.params:
                    raise RuntimeError("camera object-added event has no object handle")
                return event.params[0]
        raise TimeoutError("timed out waiting for the captured image")

    @staticmethod
    def _read_ptp_string(data: bytes, offset: int) -> Optional[str]:
        """Read a PTP UTF-16LE string from an ObjectInfo dataset."""
        if len(data) <= offset:
            return None
        count = data[offset]
        end = offset + 1 + count * 2
        if count == 0 or end > len(data):
            return None
        value = data[offset + 1:end].decode("utf-16-le", errors="replace").rstrip("\0")
        return value or None

    @staticmethod
    def _safe_camera_filename(filename: Optional[str], handle: int) -> str:
        if filename:
            # ObjectInfo filenames are camera-provided data; never allow them
            # to escape the selected local output directory.
            safe_name = filename.replace("\\", "/").rsplit("/", 1)[-1]
            if safe_name not in ("", ".", ".."):
                return safe_name
        return f"capture_{handle:08X}.jpg"

    def _resolve_output_path(
        self,
        output_path: Optional[Union[str, Path]],
        object_info: ObjectInfo,
    ) -> Path:
        filename = self._safe_camera_filename(object_info.filename, object_info.object_handle)
        if output_path is None:
            return Path.cwd() / filename

        raw_path = str(output_path)
        candidate = Path(output_path)
        is_directory = (
            (candidate.exists() and candidate.is_dir())
            or raw_path.endswith(("/", "\\"))
            or candidate.suffix == ""
        )
        return candidate / filename if is_directory else candidate

    def _download_captured_object(self, handle: int, timeout: float) -> tuple[ObjectInfo, bytes]:
        deadline = time.monotonic() + timeout
        last_info = ObjectInfo(handle, 0, None)
        while time.monotonic() < deadline:
            info = self.get_object_info(handle)
            last_info = info
            if info.compressed_size > 0:
                image = self.get_object(handle)
                if image:
                    return info, image
            time.sleep(0.1)
        raise TimeoutError(
            f"captured object 0x{handle:08X} was empty after {timeout:.1f}s "
            f"(advertised size: {last_info.compressed_size} bytes)"
        )

    def _require_session(self) -> None:
        self._require_connection()
        if not self._session_open:
            raise RuntimeError("open a PTP session before capturing")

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
