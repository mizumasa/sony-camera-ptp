"""Print the ISO value of the first detected camera every 0.5 seconds."""

from __future__ import annotations

import struct
import sys
import time
from datetime import datetime

from sony_camera_ptp import CameraError, CameraManager


ISO_PROPERTY_CODE = 0xD21E


def _skip_property_form(data: bytes, offset: int, value_size: int) -> int:
    form_flag = data[offset]
    offset += 1
    if form_flag == 0x00:
        return offset
    if form_flag == 0x01:
        return offset + value_size * 3
    if form_flag == 0x02:
        count = struct.unpack_from("<H", data, offset)[0]
        offset += 2 + count * value_size
        count = struct.unpack_from("<H", data, offset)[0]
        return offset + 2 + count * value_size
    raise ValueError(f"unsupported property form flag: 0x{form_flag:02X}")


def _read_iso(raw: bytes) -> int:
    """Extract ISO CurrentValue from SDK SDIDevicePropInfoDatasetArray bytes."""
    if len(raw) < 8:
        raise ValueError("property response is too short")

    count = struct.unpack_from("<Q", raw, 0)[0]
    offset = 8
    integer_sizes = {
        0x0001: 1, 0x0002: 1,
        0x0003: 2, 0x0004: 2,
        0x0005: 4, 0x0006: 4,
        0x0007: 8, 0x0008: 8,
        0x0009: 8, 0x000A: 8,
    }

    for _ in range(count):
        if offset + 6 > len(raw):
            raise ValueError("truncated property dataset")
        property_code, data_type = struct.unpack_from("<HH", raw, offset)
        offset += 6  # code, type, GetSet, IsEnable

        if data_type in integer_sizes:
            value_size = integer_sizes[data_type]
            if offset + value_size * 2 > len(raw):
                raise ValueError("truncated integer property dataset")
            current_offset = offset + value_size
            current = int.from_bytes(raw[current_offset:current_offset + value_size], "little")
            offset += value_size * 2
            if property_code == ISO_PROPERTY_CODE:
                return current
            offset = _skip_property_form(raw, offset, value_size)
            continue

        if 0x4001 <= data_type <= 0x400A:
            element_type = data_type - 0x4000
            value_size = integer_sizes[element_type]
            default_count = struct.unpack_from("<I", raw, offset)[0]
            offset += 4 + default_count * value_size
            current_count = struct.unpack_from("<I", raw, offset)[0]
            offset += 4 + current_count * value_size
            if offset >= len(raw):
                raise ValueError("truncated array property dataset")
            offset = _skip_property_form(raw, offset, value_size)
            continue

        if data_type == 0xFFFF:
            default_length = raw[offset]
            offset += 1 + default_length * 2
            current_length = raw[offset]
            offset += 1 + current_length * 2
            if offset >= len(raw):
                raise ValueError("truncated string property dataset")
            offset = _skip_property_form(raw, offset, 1)
            continue

        raise ValueError(f"unsupported property data type: 0x{data_type:04X}")

    raise LookupError(f"ISO property 0x{ISO_PROPERTY_CODE:04X} was not returned")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    manager = CameraManager()
    devices = manager.enumerate()
    if not devices:
        print("カメラが見つかりませんでした。")
        return 1

    camera = None
    try:
        info = devices[0]
        print(f"接続: {info.manufacturer} {info.product} [{info.serial_number}]")
        camera = manager.connect(info)
        camera.open_session()
        camera.authenticate()

        print("ISO監視中です。終了するにはCtrl+Cを押してください。")
        while True:
            iso = _read_iso(camera.get_all_properties_raw())
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"{timestamp} ISO: {iso} (0x{iso:08X})", flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nCtrl+Cを受信しました。切断します。")
    except (CameraError, LookupError, ValueError) as exc:
        print(f"エラー: {exc}")
        return 1
    finally:
        if camera is not None:
            camera.close()
            print("切断しました。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
