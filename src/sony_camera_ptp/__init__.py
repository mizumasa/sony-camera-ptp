"""Public API for the cross-platform Sony camera wrapper."""

from .terms import TermsNotAcceptedError, ensure_terms_accepted

ensure_terms_accepted()

from .camera import (
    Camera,
    CameraInfo,
    CameraManager,
    CaptureResult,
    DevicePropertyInfo,
    HotplugMonitor,
    ObjectInfo,
    PtpDeviceInfo,
    Response,
    StorageInfo,
)
from .errors import (
    CameraError,
    CameraNotFoundError,
    NativeBackendUnavailableError,
    PtpError,
)

__all__ = [
    "Camera",
    "CameraError",
    "CameraInfo",
    "CameraManager",
    "CameraNotFoundError",
    "CaptureResult",
    "DevicePropertyInfo",
    "HotplugMonitor",
    "ObjectInfo",
    "NativeBackendUnavailableError",
    "PtpDeviceInfo",
    "PtpError",
    "Response",
    "StorageInfo",
    "TermsNotAcceptedError",
]
