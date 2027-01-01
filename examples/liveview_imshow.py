"""Show the first detected camera's live view in an OpenCV window."""

from __future__ import annotations

import struct
import sys
import time

from sony_camera_ptp import CameraError, CameraManager


LIVEVIEW_OBJECT_HANDLE = 0xFFFFC002
LIVEVIEW_STARTUP_DELAY_SECONDS = 2.0


def _extract_jpeg(liveview_payload: bytes) -> bytes:
    """Extract the JPEG from the SDK LiveViewImage payload."""
    if len(liveview_payload) < 8:
        raise ValueError("live-view payload is too short")
    offset, size = struct.unpack_from("<II", liveview_payload, 0)
    end = offset + size
    if 8 <= offset < len(liveview_payload) and end <= len(liveview_payload):
        jpeg = liveview_payload[offset:end]
        if jpeg.startswith(b"\xff\xd8"):
            return jpeg

    # Some cameras occasionally return a short/empty frame while the next
    # live-view frame is being prepared. Recover if JPEG markers are present.
    start = liveview_payload.find(b"\xff\xd8")
    finish = liveview_payload.rfind(b"\xff\xd9")
    if start >= 0 and finish > start:
        return liveview_payload[start:finish + 2]
    raise ValueError("invalid live-view image offset or size")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        import cv2
        import numpy as np
    except ImportError:
        print("OpenCVが必要です: python -m pip install .[liveview]")
        return 2

    manager = CameraManager()
    devices = manager.enumerate()
    if not devices:
        print("カメラが見つかりませんでした。")
        return 1

    camera = None
    window_name = "Sony Live View"
    try:
        info = devices[0]
        print(f"接続: {info.manufacturer} {info.product} [{info.serial_number}]")
        camera = manager.connect(info)
        camera.open_session()
        camera.authenticate()
        # Required by the SDK's live-view sample before requesting frames.
        camera.set_property_raw(0xD25A, b"\x01")  # position key: Host
        camera.set_property_raw(0x5013, (1).to_bytes(4, "little"))  # Still mode
        time.sleep(LIVEVIEW_STARTUP_DELAY_SECONDS)
        print("ライブビュー表示中です。終了: Ctrl+C または q / Esc")

        while True:
            payload = camera.get_object(LIVEVIEW_OBJECT_HANDLE)
            try:
                jpeg = _extract_jpeg(payload)
            except ValueError:
                time.sleep(0.05)
                continue
            image = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                continue
            cv2.imshow(window_name, image)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
    except KeyboardInterrupt:
        print("\nCtrl+Cを受信しました。切断します。")
    except (CameraError, ValueError) as exc:
        print(f"エラー: {exc}")
        return 1
    finally:
        if camera is not None:
            camera.close()
            print("切断しました。")
        try:
            cv2.destroyAllWindows()
        except UnboundLocalError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
