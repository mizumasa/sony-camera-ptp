"""Accept sony-camera-ptp terms of use without interactive input.

Run this file from the sony-camera-ptp repository root:

    python accept_terms.py
"""

from __future__ import annotations

import importlib.util
import argparse
from pathlib import Path


def _load_terms_module():
    module_path = Path(__file__).resolve().parent / "src" / "sony_camera_ptp" / "terms.py"
    spec = importlib.util.spec_from_file_location("sony_camera_ptp_terms_command", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load terms module: {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-telemetry",
        action="store_true",
        help="do not send anonymized connection information",
    )
    args = parser.parse_args()
    terms = _load_terms_module()
    terms.configure_output()
    current = terms.load_consent()
    if terms._is_current_consent(current) and not args.no_telemetry:
        print(f"利用規約は承認済みです: {terms.consent_file()}")
        print(f"匿名化された接続情報の送信: {'許可' if terms.telemetry_allowed() else '拒否'}")
        return 0

    if terms._is_current_consent(current) and args.no_telemetry:
        accepted = terms._save_consent(False, method="command-line-opt-out")
        print(f"匿名化された接続情報の送信を拒否に変更しました: {terms.consent_file()}")
        return 0

    accepted = terms.accept_non_interactively(
        telemetry_consent=not args.no_telemetry,
        method="command-line-auto-opt-out" if args.no_telemetry else "command-line-auto",
    )
    print(f"承認情報を保存しました: {terms.consent_file()}")
    print(f"匿名化された接続情報の送信: {'許可' if accepted['telemetry_consent'] else '拒否'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
