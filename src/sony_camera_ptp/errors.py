from typing import Optional


class CameraError(RuntimeError):
    """Base exception for camera operations."""


class NativeBackendUnavailableError(CameraError):
    """Raised when the compiled C bridge is not installed or loadable."""


class CameraNotFoundError(CameraError):
    """Raised when a requested USB camera is not present."""


class PtpError(CameraError):
    """Raised when a PTP transaction fails."""

    def __init__(self, message: str, code: Optional[int] = None):
        super().__init__(message)
        self.code = code
