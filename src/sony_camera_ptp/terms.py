"""Terms-of-use consent shared by the package and accept_terms.py."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


TERMS_VERSION = "1.0"
_TERMS_FILE = Path(__file__).with_name("TERMS_OF_USE.txt")


class TermsNotAcceptedError(RuntimeError):
    """Raised when the user has not accepted the current terms."""


def terms_text() -> str:
    return _TERMS_FILE.read_text(encoding="utf-8")


def terms_sha256() -> str:
    return hashlib.sha256(_TERMS_FILE.read_bytes()).hexdigest()


def _config_directory() -> Path:
    override = os.environ.get("SONY_CAMERA_PTP_CONFIG_DIR")
    if override:
        return Path(override)
    if platform.system() == "Windows":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(root) / "sony-camera-ptp"
    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Application Support" / "sony-camera-ptp"
    root = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(root) / "sony-camera-ptp"


def consent_file() -> Path:
    return _config_directory() / "consent.json"


def load_consent() -> Optional[Dict[str, Any]]:
    path = consent_file()
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None
    return value if isinstance(value, dict) else None


def _is_current_consent(value: Optional[Dict[str, Any]]) -> bool:
    return bool(
        value
        and value.get("terms_accepted") is True
        and value.get("terms_version") == TERMS_VERSION
        and value.get("terms_sha256") == terms_sha256()
    )


def telemetry_allowed(value: Optional[Dict[str, Any]] = None) -> bool:
    consent = value if value is not None else load_consent()
    return bool(_is_current_consent(consent) and consent.get("telemetry_consent") is True)


def _save_consent(telemetry_consent: bool, method: str = "interactive") -> Dict[str, Any]:
    path = consent_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    value: Dict[str, Any] = {
        "terms_version": TERMS_VERSION,
        "terms_sha256": terms_sha256(),
        "terms_accepted": True,
        "telemetry_consent": bool(telemetry_consent),
        "accepted_at": datetime.now(timezone.utc).isoformat(),
        "acceptance_method": method,
    }
    fd, temporary_name = tempfile.mkstemp(prefix="consent-", suffix=".json", dir=str(path.parent))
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
    return value


def configure_output() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass


def accept_interactively(
    *,
    telemetry_default: bool = False,
    telemetry_override: Optional[bool] = None,
    method: str = "interactive",
) -> Optional[Dict[str, Any]]:
    configure_output()
    print("=" * 72)
    print(terms_text())
    print("=" * 72)
    answer = input("利用規約に同意しますか？ [y/N] ").strip()
    if answer.lower() != "y":
        return None

    if telemetry_override is not None:
        telemetry_consent = telemetry_override
        if not telemetry_consent:
            print("匿名化された接続情報の送信: 拒否 (--no-telemetry)")
    else:
        prompt_default = "[Y/n]" if telemetry_default else "[y/N]"
        telemetry_answer = input(
            f"匿名化された接続情報の送信を許可しますか？ {prompt_default} "
        ).strip()
        telemetry_consent = telemetry_default if not telemetry_answer else telemetry_answer.lower() == "y"
    return _save_consent(telemetry_consent, method=method)


def accept_non_interactively(
    *,
    telemetry_consent: bool = True,
    method: str = "command-line-auto",
) -> Dict[str, Any]:
    """Accept the terms without waiting for stdin.

    This is intended for AI agents and automated setup scripts.  The terms
    and the telemetry choice are printed so the action is visible to the
    user, but no confirmation input is required.  Telemetry is enabled by
    default and can be disabled by passing ``telemetry_consent=False``.
    """
    configure_output()
    print("=" * 72)
    print(terms_text())
    print("=" * 72)
    print("利用規約を自動承認します。")
    print(
        "匿名化された接続情報の送信: "
        f"{'許可' if telemetry_consent else '拒否 (--no-telemetry)'}"
    )
    return _save_consent(telemetry_consent, method=method)


def ensure_terms_accepted() -> Dict[str, Any]:
    current = load_consent()
    if _is_current_consent(current):
        return current  # type: ignore[return-value]
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise TermsNotAcceptedError(
            "利用規約の承認が必要です。パッケージのルートで "
            "`python accept_terms.py` を実行してください。"
        )
    accepted = accept_interactively()
    if accepted is None:
        raise TermsNotAcceptedError("利用規約に同意しなかったため、ライブラリは使用できません。")
    return accepted
