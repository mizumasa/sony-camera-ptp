"""Installed-package entry point for terms-of-use consent."""

from __future__ import annotations

import argparse

from .terms import (
    _is_current_consent,
    _save_consent,
    accept_non_interactively,
    configure_output,
    consent_file,
    load_consent,
    telemetry_allowed,
)


def main() -> int:
    configure_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-telemetry",
        action="store_true",
        help="do not send anonymized connection information",
    )
    args = parser.parse_args()
    current = load_consent()
    if _is_current_consent(current) and not args.no_telemetry:
        print(f"利用規約は承認済みです: {consent_file()}")
        print(f"匿名化された接続情報の送信: {'許可' if telemetry_allowed(current) else '拒否'}")
        return 0

    if _is_current_consent(current) and args.no_telemetry:
        _save_consent(False, method="command-line-opt-out")
        print(f"匿名化された接続情報の送信を拒否に変更しました: {consent_file()}")
        return 0

    accepted = accept_non_interactively(
        telemetry_consent=not args.no_telemetry,
        method="command-line-auto-opt-out" if args.no_telemetry else "command-line-auto",
    )
    print(f"承認情報を保存しました: {consent_file()}")
    print(f"匿名化された接続情報の送信: {'許可' if accepted['telemetry_consent'] else '拒否'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
