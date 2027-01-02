from sony_camera_ptp import Camera, CameraInfo, CameraManager
from sony_camera_ptp.properties import encode_property_value, parse_device_properties


def _native_response(code=0x2001, params=()):
    return type(
        "NativeResponse",
        (),
        {
            "code": code,
            "session_id": 1,
            "transaction_id": 1,
            "params": list(params) + [0] * (5 - len(params)),
            "param_count": len(params),
        },
    )()


def _ptp_string(value):
    value = value + "\0"
    return bytes([len(value)]) + value.encode("utf-16-le")


class FakeBackend:
    def __init__(self):
        self.sent = []
        self.enumerations = []

    def enumerate(self):
        return self.enumerations

    def open(self, bus, address):
        return 1

    def close(self, handle):
        pass

    def open_session(self, handle):
        pass

    def close_session(self, handle):
        pass

    def reset(self, handle):
        self.sent.append(("reset",))

    def clear_halt(self, handle):
        self.sent.append(("clear_halt",))

    def send(self, handle, opcode, params, data=b""):
        self.sent.append((opcode, tuple(params), data))
        return _native_response()

    def receive(self, handle, opcode, params):
        if opcode == 0x1004:
            data = (2).to_bytes(4, "little") + (0x10001).to_bytes(4, "little") + (0x10002).to_bytes(4, "little")
        elif opcode == 0x1005:
            data = (
                (2).to_bytes(2, "little") + (1).to_bytes(2, "little") +
                (0).to_bytes(2, "little") + (1000).to_bytes(4, "little") +
                (500).to_bytes(4, "little") + (10).to_bytes(2, "little")
            )
        elif opcode == 0x1007:
            data = (1).to_bytes(4, "little") + (0xFFFFC001).to_bytes(4, "little")
        elif opcode == 0x1008:
            data = (
                (0x10001).to_bytes(4, "little") + (0x3801).to_bytes(2, "little") +
                (0).to_bytes(2, "little") + (1234).to_bytes(4, "little") +
                b"\0" * 40 + _ptp_string("DSC00001.JPG")
            )
        elif opcode == 0x1009:
            data = b"fake"
        elif opcode == 0x9209:
            data = (
                (1).to_bytes(8, "little") + (0xD21E).to_bytes(2, "little") +
                (0x0006).to_bytes(2, "little") + b"\x01\x01" +
                (100).to_bytes(4, "little") + (200).to_bytes(4, "little") +
                b"\x02" + (2).to_bytes(2, "little") +
                (100).to_bytes(4, "little") + (200).to_bytes(4, "little") +
                (0).to_bytes(2, "little")
            )
        else:
            data = b""
        return data, _native_response(params=(4,) if opcode == 0x1006 else ())

    def wait_event(self, handle):
        return _native_response(0xC201, (0xFFFFC001,))


def test_property_dataset_is_parsed_and_encoded():
    payload = (
        (1).to_bytes(8, "little") + (0xD21E).to_bytes(2, "little") +
        (0x0006).to_bytes(2, "little") + b"\x01\x01" +
        (100).to_bytes(4, "little") + (200).to_bytes(4, "little") +
        b"\x02" + (2).to_bytes(2, "little") +
        (100).to_bytes(4, "little") + (200).to_bytes(4, "little") +
        (0).to_bytes(2, "little")
    )
    info = parse_device_properties(payload)[0xD21E]
    assert info.current_value == 200
    assert info.values == (100, 200)
    assert encode_property_value(info, 400) == (400).to_bytes(4, "little")


def test_standard_storage_and_property_api():
    backend = FakeBackend()
    info = CameraInfo(1, 2, 0x054C, 1, "Sony", "Camera", "serial")
    camera = Camera(backend, info, 1)
    assert camera.get_storage_ids() == (0x10001, 0x10002)
    assert camera.get_storage_info(0x10001).free_space_in_bytes == 500
    assert camera.get_num_objects(0x10001) == 4
    assert camera.get_object_handles(0x10001) == (0xFFFFC001,)
    assert camera.get_object_info(0xFFFFC001).filename == "DSC00001.JPG"
    assert camera.get_properties()[0xD21E].current_value == 200
    camera.set_iso(400)
    camera.start_movie_recording()
    camera.stop_movie_recording()
    camera.reset()
    camera.clear_halt()
    assert any(item[0] == 0x9207 for item in backend.sent)
    assert ("reset",) in backend.sent
    assert ("clear_halt",) in backend.sent


def test_media_listing_and_download(tmp_path):
    backend = FakeBackend()
    info = CameraInfo(1, 2, 0x054C, 1, "Sony", "Camera", "serial")
    camera = Camera(backend, info, 1)
    objects = camera.list_media_files(0x10001)
    assert objects[0].filename == "DSC00001.JPG"
    paths = camera.download_all_images(tmp_path, 0x10001)
    assert paths[0].read_bytes() == b"fake"


def test_hotplug_monitor_can_start_and_stop():
    backend = FakeBackend()
    manager = CameraManager(backend)
    monitor = manager.register_hotplug_callback(lambda event, info: None, interval=0.01)
    monitor.stop(timeout=1)
    assert not monitor.running
