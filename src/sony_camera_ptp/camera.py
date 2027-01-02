from __future__ import annotations

import contextlib
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, Optional, Sequence, Tuple, Union

from ._native import NativeBackend, device_info
from .properties import DevicePropertyInfo, encode_property_value, parse_device_properties
from .telemetry import report_connection


PTP_GET_DEVICE_INFO = 0x1001
PTP_OPEN_SESSION = 0x1002
PTP_CLOSE_SESSION = 0x1003
PTP_GET_STORAGE_IDS = 0x1004
PTP_GET_STORAGE_INFO = 0x1005
PTP_GET_NUM_OBJECTS = 0x1006
PTP_GET_OBJECT_HANDLES = 0x1007
PTP_GET_OBJECT_INFO = 0x1008
PTP_GET_OBJECT = 0x1009
PTP_DELETE_OBJECT = 0x100B

SDIO_CONNECT = 0x9201
SDIO_GET_EXT_DEVICE_INFO = 0x9202
SDIO_SET_PROPERTY = 0x9205
SDIO_CONTROL_DEVICE = 0x9207
SDIO_GET_ALL_PROPERTIES = 0x9209
SDIO_SET_CONTENTS_TRANSFER_MODE = 0x9212

STILL_OBJECT_HANDLE = 0xFFFFC001
LIVE_VIEW_OBJECT_HANDLE = 0xFFFFC002
EVENT_CAPTURE_COMPLETE = 0xC201
EVENT_OBJECT_REMOVED = 0xC202
EVENT_PROPERTY_CHANGED = 0xC203
EVENT_OBJECT_ADDED = EVENT_CAPTURE_COMPLETE

PROPERTY_MOVIE_REC = 0xD2C8
PROPERTY_S2_BUTTON = 0xD2C2
PROPERTY_S1_BUTTON = 0xD2C1
PROPERTY_AE_LOCK = 0xD2C3
PROPERTY_AF_LOCK = 0xD2C9
PROPERTY_LIVEVIEW_MODE = 0xD26A
PROPERTY_DRIVE_MODE = 0x5013
PROPERTY_ASPECT_RATIO = 0xD211
PROPERTY_IMAGE_SIZE = 0xD203
PROPERTY_WHITE_BALANCE = 0x5005
PROPERTY_EXPOSURE_COMPENSATION = 0x5010
PROPERTY_FNUMBER = 0x5007
PROPERTY_SHOOTING_FILE_INFORMATION = 0xD215
PROPERTY_FOCUS_MODE = 0x500A
PROPERTY_EXPOSURE_MODE = 0x500E
PROPERTY_DRO_HDR_MODE = 0xD201
PROPERTY_FOCUS_AREA_POSITION = 0xD2DC
PROPERTY_FOCUS_AREA = 0xD22C
PROPERTY_LIVEVIEW_STATUS = 0xD221
PROPERTY_SHUTTER_SPEED = 0xD20D
PROPERTY_COLOR_TEMPERATURE = 0xD20F
PROPERTY_ISO = 0xD21E
PROPERTY_FLASH_MODE = 0x500C
PROPERTY_METERING_MODE = 0x500B
PROPERTY_PICTURE_EFFECTS = 0xD21B
PROPERTY_BATTERY_LEVEL = 0xD20E
PROPERTY_DIAL_MODE = 0xD25A
PROPERTY_AE_LOCK_INDICATION = 0xD217
PROPERTY_AF_LOCK_INDICATION = 0xD21F
PROPERTY_WHITE_BALANCE_AB = 0xD21C
PROPERTY_WHITE_BALANCE_GM = 0xD210
PROPERTY_VIEW = 0xD231
PROPERTY_FLASH_COMPENSATION = 0xD200
PROPERTY_WIRELESS_FLASH = 0xD262
PROPERTY_AWB_LOCK = 0xD2D9
PROPERTY_NORMAL = 0xD2D4
PROPERTY_AF_STATUS = 0xD213
PROPERTY_PICTURE_PROFILE = 0xD23F
PROPERTY_CREATIVE_STYLE = 0xD240
PROPERTY_MOVIE_FORMAT = 0xD241
PROPERTY_MOVIE_QUALITY = 0xD242
PROPERTY_SAVE_MEDIA = 0xD222
PROPERTY_ZOOM_SETTING = 0xD25F
PROPERTY_ZOOM_SCALE = 0xD25C
PROPERTY_ZOOM_OPTIC = 0xD25D
PROPERTY_NEAR_FAR = 0xD2D1
PROPERTY_ZOOM = 0xD2DD
PROPERTY_MEDIA_FORMAT = 0xD2CA
PROPERTY_JPEG_QUALITY = 0xD252
PROPERTY_FILE_FORMAT = 0xD253
PROPERTY_FOCUS_MAGNIFY = 0xD254
PROPERTY_OPERATING_MODE = PROPERTY_DRIVE_MODE

SAVE_MEDIA_VALUES = {"host": 0x0001, "camera": 0x0010, "both": 0x0011}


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
    def key(self) -> Tuple[int, int]:
        return self.bus_number, self.device_address


@dataclass(frozen=True)
class Response:
    code: int
    session_id: int
    transaction_id: int
    params: Tuple[int, ...]


@dataclass(frozen=True)
class CaptureResult:
    response: Response
    object_handle: int
    path: Optional[Path]
    size: int


@dataclass(frozen=True)
class ObjectInfo:
    object_handle: int
    compressed_size: int
    filename: Optional[str]
    storage_id: Optional[int] = None
    format_code: Optional[int] = None
    protection_status: Optional[int] = None
    image_width: Optional[int] = None
    image_height: Optional[int] = None
    sequence_number: Optional[int] = None


@dataclass(frozen=True)
class StorageInfo:
    storage_type: int
    filesystem_type: int
    access_capabilities: int
    max_capacity: int
    free_space_in_bytes: int
    free_space_in_images: int


@dataclass(frozen=True)
class PtpDeviceInfo:
    standard_version: int
    vendor_extension_id: int
    vendor_extension_version: int
    vendor_extension_description: str
    functional_mode: int
    operations_supported: Tuple[int, ...]
    events_supported: Tuple[int, ...]
    device_properties_supported: Tuple[int, ...]
    capture_formats: Tuple[int, ...]
    image_formats: Tuple[int, ...]
    manufacturer: str
    model: str
    device_version: str
    serial_number: str


def _response(native_response: Any) -> Response:
    count = min(native_response.param_count, 5)
    return Response(native_response.code, native_response.session_id,
                    native_response.transaction_id,
                    tuple(native_response.params[:count]))


def _u16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 2], "little")


def _u32(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 4], "little")


def _ptp_string(data: bytes, offset: int) -> Tuple[str, int]:
    if offset >= len(data):
        raise ValueError("PTP string starts outside the dataset")
    count = data[offset]
    end = offset + 1 + count * 2
    if end > len(data):
        raise ValueError("truncated PTP string")
    return data[offset + 1:end].decode("utf-16-le", errors="replace").rstrip("\0"), end


def _uint_array(data: bytes) -> Tuple[int, ...]:
    if len(data) < 4:
        raise ValueError("PTP array is missing its count")
    count = _u32(data, 0)
    end = 4 + count * 4
    if end > len(data):
        raise ValueError("truncated PTP uint32 array")
    return tuple(_u32(data, 4 + index * 4) for index in range(count))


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

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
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
        self.receive(SDIO_CONNECT, [1, 0, 0])
        self.receive(SDIO_CONNECT, [2, 0, 0])
        version = 0
        while version != 0x012C:
            data, _ = self.receive(SDIO_GET_EXT_DEVICE_INFO, [0x012C])
            if len(data) >= 2:
                version = int.from_bytes(data[:2], "little")
        self.receive(SDIO_CONNECT, [3, 0, 0])
        self._authenticated = True

    def send(self, opcode: int, params: Sequence[int] = (), data: bytes = b"") -> Response:
        self._require_connection()
        return _response(self._backend.send(self._handle, opcode, params, data))

    def receive(self, opcode: int, params: Sequence[int] = ()) -> Tuple[bytes, Response]:
        self._require_connection()
        data, response = self._backend.receive(self._handle, opcode, params)
        return data, _response(response)

    def get_device_info(self) -> PtpDeviceInfo:
        data, _ = self.receive(PTP_GET_DEVICE_INFO)
        offset = 0
        standard_version = _u16(data, offset); offset += 2
        vendor_extension_id = _u32(data, offset); offset += 4
        vendor_extension_version = _u16(data, offset); offset += 2
        vendor_description, offset = _ptp_string(data, offset)
        functional_mode = _u16(data, offset); offset += 2

        def read_u16_array() -> Tuple[int, ...]:
            nonlocal offset
            count = _u32(data, offset); offset += 4
            values = tuple(_u16(data, offset + index * 2) for index in range(count))
            offset += count * 2
            return values

        operations = read_u16_array()
        events = read_u16_array()
        properties = read_u16_array()
        formats = read_u16_array()
        image_formats = read_u16_array()
        manufacturer, offset = _ptp_string(data, offset)
        model, offset = _ptp_string(data, offset)
        device_version, offset = _ptp_string(data, offset)
        serial_number, _ = _ptp_string(data, offset)
        return PtpDeviceInfo(standard_version, vendor_extension_id,
                             vendor_extension_version, vendor_description,
                             functional_mode, operations, events, properties,
                             formats, image_formats, manufacturer, model, device_version,
                             serial_number)

    def get_storage_ids(self) -> Tuple[int, ...]:
        return _uint_array(self.receive(PTP_GET_STORAGE_IDS)[0])

    def get_storage_info(self, storage_id: int) -> StorageInfo:
        data, _ = self.receive(PTP_GET_STORAGE_INFO, [storage_id])
        if len(data) < 16:
            raise ValueError("incomplete storage-info dataset")
        return StorageInfo(_u16(data, 0), _u16(data, 2), _u16(data, 4),
                           _u32(data, 6), _u32(data, 10), _u16(data, 14))

    def get_num_objects(self, storage_id: int = 0xFFFFFFFF,
                        object_format: int = 0,
                        parent: int = 0xFFFFFFFF) -> int:
        response = self.receive(PTP_GET_NUM_OBJECTS,
                                [storage_id, object_format, parent])[1]
        return response.params[0] if response.params else 0

    def get_object_handles(self, storage_id: int = 0xFFFFFFFF,
                           object_format: int = 0,
                           parent: int = 0xFFFFFFFF) -> Tuple[int, ...]:
        return _uint_array(self.receive(PTP_GET_OBJECT_HANDLES,
                                        [storage_id, object_format, parent])[0])

    def list_media_files(self, storage_id: int = 0xFFFFFFFF,
                         object_format: int = 0,
                         parent: int = 0xFFFFFFFF) -> list[ObjectInfo]:
        """List camera objects with their filenames and sizes."""
        return [self.get_object_info(handle) for handle in
                self.get_object_handles(storage_id, object_format, parent)]

    def download_objects(self, objects: Iterable[Union[int, ObjectInfo]],
                         output_dir: Union[str, Path] = ".") -> list[Path]:
        """Download object handles or ``ObjectInfo`` values into a directory."""
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for item in objects:
            info = item if isinstance(item, ObjectInfo) else self.get_object_info(item)
            path = directory / self._safe_camera_filename(info.filename, info.object_handle)
            path.write_bytes(self.get_object(info.object_handle))
            paths.append(path)
        return paths

    def download_all_images(self, output_dir: Union[str, Path] = ".",
                            storage_id: int = 0xFFFFFFFF) -> list[Path]:
        objects = [item for item in self.list_media_files(storage_id)
                   if (item.filename or "").lower().endswith(
                       (".jpg", ".jpeg", ".arw", ".raw", ".dng"))]
        return self.download_objects(objects, output_dir)

    def download_raw_files(self, output_dir: Union[str, Path] = ".",
                           storage_id: int = 0xFFFFFFFF) -> list[Path]:
        objects = [item for item in self.list_media_files(storage_id)
                   if (item.filename or "").lower().endswith(
                       (".arw", ".raw", ".dng"))]
        return self.download_objects(objects, output_dir)

    def download_movie_files(self, output_dir: Union[str, Path] = ".",
                             storage_id: int = 0xFFFFFFFF) -> list[Path]:
        objects = [item for item in self.list_media_files(storage_id)
                   if (item.filename or "").lower().endswith(
                       (".mp4", ".mts", ".m2ts", ".avi", ".mov"))]
        return self.download_objects(objects, output_dir)

    def delete_object(self, handle: int) -> Response:
        return self.send(PTP_DELETE_OBJECT, [handle])

    def set_contents_transfer_mode(self, mode: int, param2: int = 0,
                                   param3: int = 0) -> Response:
        return self.send(SDIO_SET_CONTENTS_TRANSFER_MODE, [mode, param2, param3])

    def get_object(self, handle: int) -> bytes:
        return self.receive(PTP_GET_OBJECT, [handle])[0]

    def get_object_info(self, handle: int) -> ObjectInfo:
        data, _ = self.receive(PTP_GET_OBJECT_INFO, [handle])
        if len(data) < 12:
            raise RuntimeError(f"incomplete object-info dataset for 0x{handle:08X}")
        filename = None
        for filename_offset in (56, 52):
            if len(data) > filename_offset:
                with contextlib.suppress(ValueError):
                    filename, _ = _ptp_string(data, filename_offset)
                    if filename:
                        break
        return ObjectInfo(handle, _u32(data, 8), filename,
                          _u32(data, 0) if len(data) >= 4 else None,
                          _u16(data, 4) if len(data) >= 6 else None,
                          _u16(data, 6) if len(data) >= 8 else None,
                          _u32(data, 22) if len(data) >= 26 else None,
                          _u32(data, 26) if len(data) >= 30 else None,
                          _u32(data, 52) if len(data) >= 56 else None)

    def get_live_view(self) -> bytes:
        return self.get_object(LIVE_VIEW_OBJECT_HANDLE)

    def get_live_view_frame(self) -> bytes:
        payload = self.get_live_view()
        if len(payload) < 8:
            raise ValueError("live-view payload is shorter than its header")
        offset, size = _u32(payload, 0), _u32(payload, 4)
        if offset < 8 or size == 0 or offset + size > len(payload):
            raise ValueError("invalid live-view image offset or size")
        return payload[offset:offset + size]

    def get_all_properties_raw(self) -> bytes:
        self._ensure_authenticated()
        return self.receive(SDIO_GET_ALL_PROPERTIES)[0]

    def get_properties(self) -> Dict[int, DevicePropertyInfo]:
        return parse_device_properties(self.get_all_properties_raw())

    def get_property(self, property_code: int) -> DevicePropertyInfo:
        try:
            return self.get_properties()[property_code]
        except KeyError as exc:
            raise KeyError(f"camera did not return property 0x{property_code:04X}") from exc

    def set_property_raw(self, property_code: int, value: bytes) -> Response:
        self._ensure_authenticated()
        return self.send(SDIO_SET_PROPERTY, [property_code], value)

    def set_property(self, property_code: int, value: Any) -> Response:
        info = self.get_property(property_code)
        if not info.writable:
            raise ValueError(f"property 0x{property_code:04X} is read-only")
        return self.set_property_raw(property_code, encode_property_value(info, value))

    def control_device(self, property_code: int, value: int, size: int = 4) -> Response:
        self._ensure_authenticated()
        if size not in (1, 2, 4):
            raise ValueError("control_device data size must be 1, 2, or 4")
        return self.send(SDIO_CONTROL_DEVICE, [property_code],
                         int(value).to_bytes(size, "little"))

    def _set_integer_property(self, property_code: int, value: int,
                              size: int = 4) -> Response:
        return self.set_property_raw(property_code,
                                     int(value).to_bytes(size, "little"))

    def get_iso(self) -> Optional[int]:
        return self.get_property(PROPERTY_ISO).current_value

    def set_iso(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_ISO, value, 4)

    def set_shutter_speed(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_SHUTTER_SPEED, value, 4)

    def set_aperture(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_FNUMBER, value, 2)

    def set_exposure_compensation(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_EXPOSURE_COMPENSATION, value, 2)

    def set_exposure_mode(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_EXPOSURE_MODE, value, 4)

    def set_focus_mode(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_FOCUS_MODE, value, 2)

    def set_focus_area(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_FOCUS_AREA, value, 2)

    def set_drive_mode(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_DRIVE_MODE, value, 4)

    def set_image_size(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_IMAGE_SIZE, value, 2)

    def set_aspect_ratio(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_ASPECT_RATIO, value, 2)

    def set_file_format(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_FILE_FORMAT, value, 2)

    def set_jpeg_quality(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_JPEG_QUALITY, value, 2)

    def set_movie_format(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_MOVIE_FORMAT, value, 2)

    def set_movie_quality(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_MOVIE_QUALITY, value, 4)

    def set_save_media(self, value: Union[str, int]) -> Response:
        return self._set_integer_property(PROPERTY_SAVE_MEDIA,
                                          self._save_media_value(value), 2)

    def set_white_balance(self, value: int) -> Response:
        return self._set_integer_property(PROPERTY_WHITE_BALANCE, value, 2)

    def set_color_temperature(self, value: int) -> Response:
        return self.control_device(PROPERTY_COLOR_TEMPERATURE, value, 2)

    def set_zoom(self, value: int) -> Response:
        return self.control_device(PROPERTY_ZOOM, value, 4)

    def zoom_wide(self) -> Response:
        return self.control_device(PROPERTY_ZOOM, 0xFF, 4)

    def zoom_tele(self) -> Response:
        return self.control_device(PROPERTY_ZOOM, 0x01, 4)

    def zoom_stop(self) -> Response:
        return self.control_device(PROPERTY_ZOOM, 0x00, 4)

    def set_focus_position(self, x: int, y: int) -> Response:
        value = ((int(x) & 0xFFFF) << 16) | (int(y) & 0xFFFF)
        return self.control_device(PROPERTY_FOCUS_AREA_POSITION, value, 4)

    def focus_near(self, step: int = 1) -> Response:
        value = {1: 0xFFFF, 2: 0xFFFD, 3: 0xFFF9}.get(step, step)
        return self.control_device(PROPERTY_NEAR_FAR, value, 4)

    def focus_far(self, step: int = 1) -> Response:
        value = {1: 0x0001, 2: 0x0007, 3: 0x0007}.get(step, step)
        return self.control_device(PROPERTY_NEAR_FAR, value, 4)

    def press_s1(self, pressed: bool = True) -> Response:
        return self.control_device(PROPERTY_S1_BUTTON, 0x0002 if pressed else 0x0001, 2)

    def press_s2(self, pressed: bool = True) -> Response:
        return self.control_device(PROPERTY_S2_BUTTON, 0x0002 if pressed else 0x0001, 2)

    def set_ae_lock(self, locked: bool) -> Response:
        return self.control_device(PROPERTY_AE_LOCK, 0x0002 if locked else 0x0001, 4)

    def set_af_lock(self, locked: bool) -> Response:
        return self.control_device(PROPERTY_AF_LOCK, 0x0002 if locked else 0x0001, 4)

    def set_awb_lock(self, locked: bool) -> Response:
        return self.control_device(PROPERTY_AWB_LOCK, 0x0002 if locked else 0x0001, 4)

    def normal(self, enabled: bool = True) -> Response:
        return self.control_device(PROPERTY_NORMAL, 0x0002 if enabled else 0x0001, 4)

    def start_movie_recording(self) -> Response:
        return self.control_device(PROPERTY_MOVIE_REC, 0x0002, 4)

    def stop_movie_recording(self) -> Response:
        return self.control_device(PROPERTY_MOVIE_REC, 0x0001, 4)

    def format_media(self) -> Tuple[Response, Response]:
        """Format camera media; this is destructive and cannot be undone."""
        return (self.control_device(PROPERTY_MEDIA_FORMAT, 0x0002, 4),
                self.control_device(PROPERTY_MEDIA_FORMAT, 0x0001, 4))

    def reset(self) -> None:
        self._require_connection()
        self._backend.reset(self._handle)
        self._session_open = False
        self._authenticated = False

    def clear_halt(self) -> None:
        self._require_connection()
        self._backend.clear_halt(self._handle)

    def capture(self) -> Response:
        self.press_s1(True); time.sleep(1.5)
        self.press_s2(True); time.sleep(1.5)
        response = self.press_s2(False); time.sleep(1.5)
        self.press_s1(False)
        return response

    def wait_event(self) -> Response:
        self._require_connection()
        return _response(self._backend.wait_event(self._handle))

    def capture_still(self, output_path: Optional[Union[str, Path]] = None,
                      *, timeout: float = 30.0,
                      save_media: Union[str, int] = "both") -> CaptureResult:
        self._require_session()
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        self._prepare_still_capture(self._save_media_value(save_media))
        response = self.capture()
        object_handle = self._wait_for_object_added(timeout)
        object_info, image = self._download_captured_object(object_handle, timeout)
        output = self._resolve_output_path(output_path, object_info)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(image)
        return CaptureResult(response, object_handle, output, len(image))

    def capture_to(self, path: Union[str, Path],
                   object_handle: int = STILL_OBJECT_HANDLE) -> Path:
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
                raise ValueError(f"save_media must be one of: {', '.join(SAVE_MEDIA_VALUES)}") from exc
        if save_media in SAVE_MEDIA_VALUES.values():
            return save_media
        raise ValueError("save_media must be 0x0001, 0x0010, or 0x0011")

    def _wait_for_object_added(self, timeout: float) -> int:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            event = self.wait_event()
            if event.code == EVENT_OBJECT_ADDED:
                if not event.params:
                    raise RuntimeError("object-added event has no object handle")
                return event.params[0]
        raise TimeoutError("timed out waiting for the captured image")

    @staticmethod
    def _safe_camera_filename(filename: Optional[str], handle: int) -> str:
        if filename:
            safe_name = filename.replace("\\", "/").rsplit("/", 1)[-1]
            if safe_name not in ("", ".", ".."):
                return safe_name
        return f"capture_{handle:08X}.jpg"

    def _resolve_output_path(self, output_path: Optional[Union[str, Path]],
                             object_info: ObjectInfo) -> Path:
        filename = self._safe_camera_filename(object_info.filename, object_info.object_handle)
        if output_path is None:
            return Path.cwd() / filename
        raw_path = str(output_path)
        candidate = Path(output_path)
        is_directory = ((candidate.exists() and candidate.is_dir()) or
                        raw_path.endswith(("/", "\\")) or candidate.suffix == "")
        return candidate / filename if is_directory else candidate

    def _download_captured_object(self, handle: int, timeout: float) -> Tuple[ObjectInfo, bytes]:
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
        raise TimeoutError(f"captured object 0x{handle:08X} was empty after {timeout:.1f}s (advertised size: {last_info.compressed_size} bytes)")

    def _require_session(self) -> None:
        self._require_connection()
        if not self._session_open:
            raise RuntimeError("open a PTP session before capturing")

    def _ensure_authenticated(self) -> None:
        if self._session_open and not self._authenticated:
            self.authenticate()

    def _require_connection(self) -> None:
        if self._handle is None:
            raise RuntimeError("camera is not connected")


class HotplugMonitor:
    def __init__(self, stop: threading.Event, thread: threading.Thread):
        self._stop = stop
        self._thread = thread

    def stop(self, timeout: Optional[float] = None) -> None:
        self._stop.set()
        self._thread.join(timeout)

    @property
    def running(self) -> bool:
        return self._thread.is_alive()


class CameraManager:
    """Enumerate and manage any number of cameras independently."""

    def __init__(self, backend: Optional[NativeBackend] = None):
        self._backend = backend or NativeBackend()

    def enumerate(self) -> list[CameraInfo]:
        return [CameraInfo(**device_info(item)) for item in self._backend.enumerate()]

    def connect(self, info: CameraInfo) -> Camera:
        try:
            handle = self._backend.open(info.bus_number, info.device_address)
        except Exception:
            report_connection(info, "failure")
            raise
        report_connection(info, "success")
        return Camera(self._backend, info, handle)

    def register_hotplug_callback(self, callback: Callable[[str, CameraInfo], None],
                                  *, interval: float = 1.0) -> HotplugMonitor:
        if interval <= 0:
            raise ValueError("interval must be greater than zero")
        stop = threading.Event()
        previous = {item.key: item for item in self.enumerate()}

        def watch() -> None:
            nonlocal previous
            while not stop.wait(interval):
                try:
                    current = {item.key: item for item in self.enumerate()}
                    for key, item in current.items():
                        if key not in previous:
                            callback("arrived", item)
                    for key, item in previous.items():
                        if key not in current:
                            callback("removed", item)
                    previous = current
                except Exception:
                    continue

        thread = threading.Thread(target=watch, name="sony-camera-ptp-hotplug", daemon=True)
        thread.start()
        return HotplugMonitor(stop, thread)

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
