"""Capture one still image from the first detected Sony camera."""

from __future__ import annotations

import argparse
from pathlib import Path

from sony_camera_ptp import CameraError, CameraManager


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="local output file or directory; omitted means the current directory",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="seconds to wait for the camera image-added event (default: 30)",
    )
    parser.add_argument(
        "--save-media",
        choices=("host", "camera", "both"),
        default="both",
        help="save destination: host, camera, or both (default: both)",
    )
    args = parser.parse_args()

    manager = CameraManager()
    devices = manager.enumerate()
    if not devices:
        raise SystemExit("カメラが見つかりませんでした")

    info = devices[0]
    print(f"接続: {info.manufacturer} {info.product} [{info.serial_number}]")

    try:
        with manager.connect(info) as camera:
            camera.open_session()
            try:
                result = camera.capture_still(
                    args.output,
                    timeout=args.timeout,
                    save_media=args.save_media,
                )
                print(
                    f"撮影完了: {result.path} ({result.size} bytes, "
                    f"object=0x{result.object_handle:08X})"
                )
            finally:
                camera.close_session()
    except CameraError as exc:
        raise SystemExit(f"撮影エラー: {exc}") from exc


if __name__ == "__main__":
    main()
