"""Opt-in, best-effort connection telemetry."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import platform
import secrets
import tempfile
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Dict, Optional

from .terms import consent_file, telemetry_allowed


_STATE_FILE_NAME = "telemetry_state.json"
_DEFAULT_TIMEOUT = 3.0


def _package_version() -> str:
    try:
        return version("sony-camera-ptp")
    except PackageNotFoundError:
        return "0.0.0+source"


def _state_file() -> Path:
    return consent_file().parent / _STATE_FILE_NAME


def _load_state() -> Dict[str, Any]:
    try:
        value = json.loads(_state_file().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return value if isinstance(value, dict) else {}


def _save_state(value: Dict[str, Any]) -> None:
    path = _state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix="telemetry-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        try:
            os.chmod(temporary_name, 0o600)
        except OSError:
            pass
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def _device_hash(info: Any, state: Dict[str, Any]) -> str:
    secret = state.get("local_secret")
    if not isinstance(secret, str) or not secret:
        secret = secrets.token_hex(32)
        state["local_secret"] = secret
    identity = "|".join(
        (
            str(getattr(info, "vendor_id", "")),
            str(getattr(info, "product_id", "")),
            str(getattr(info, "manufacturer", "")),
            str(getattr(info, "product", "")),
            str(getattr(info, "serial_number", "")),
        )
    )
    return hmac.new(bytes.fromhex(secret), identity.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def _event_payload(info: Any, result: str, device_id_hash: str) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "event_id": str(uuid.uuid4()),
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "package_version": _package_version(),
        "camera_model": str(getattr(info, "product", ""))[:128],
        "os_name": platform.system()[:64],
        "python_version": platform.python_version()[:32],
        "device_id_hash": device_id_hash,
        "connection_result": result,
    }


def report_connection(info: Any, result: str = "success") -> bool:
    """Send one first-connection event when telemetry is explicitly enabled.

    Network failures are intentionally swallowed so telemetry never prevents
    camera control. Returns ``True`` only when the event was accepted by the
    configured endpoint.
    """
    if not telemetry_allowed():
        return False
    endpoint = os.environ.get("SONY_CAMERA_PTP_TELEMETRY_URL", "").strip()
    if not endpoint:
        return False

    state = _load_state()
    device_id_hash = _device_hash(info, state)
    reported = state.setdefault("reported_device_ids", [])
    if not isinstance(reported, list):
        reported = []
        state["reported_device_ids"] = reported
    if device_id_hash in reported:
        return False

    payload = _event_payload(info, result, device_id_hash)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=_DEFAULT_TIMEOUT) as response:
            if not 200 <= response.status < 300:
                return False
    except (OSError, urllib.error.URLError, ValueError):
        if os.environ.get("SONY_CAMERA_PTP_TELEMETRY_DEBUG"):
            print("sony-camera-ptp: telemetry upload failed", flush=True)
        return False

    reported.append(device_id_hash)
    _save_state(state)
    return True
