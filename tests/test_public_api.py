from pathlib import Path

from sony_camera_ptp import Camera, CameraInfo, CameraManager, CaptureResult, ObjectInfo, Response


def test_public_types_are_importable():
    info = CameraInfo(1, 2, 0x054C, 0x0001, "Sony", "Camera", "serial")
    assert info.key == (1, 2)
    assert Response(0x2001, 0, 1, ()).code == 0x2001


def test_manager_accepts_injected_backend():
    class EmptyBackend:
        def enumerate(self):
            return []

    assert CameraManager(EmptyBackend()).enumerate() == []


def test_capture_still_downloads_the_object_and_saves_it(tmp_path):
    class FakeBackend:
        def __init__(self):
            self.events = []
            self.sent = []

        def open_session(self, handle):
            pass

        def open(self, bus_number, device_address):
            return 1

        def close_session(self, handle):
            pass

        def close(self, handle):
            pass

        def send(self, handle, opcode, params, data=b""):
            self.sent.append((opcode, tuple(params), data))
            return type("NativeResponse", (), {
                "code": 0x2001,
                "session_id": 1,
                "transaction_id": len(self.sent),
                "params": [0, 0, 0, 0, 0],
                "param_count": 0,
            })()

        def receive(self, handle, opcode, params):
            if opcode == 0x9201:
                return b"", self.send(handle, opcode, params)
            if opcode == 0x9202:
                return (0x012C).to_bytes(2, "little"), self.send(handle, opcode, params)
            if opcode == 0x1009:
                return b"fake-jpeg", self.send(handle, opcode, params)
            if opcode == 0x1008:
                filename = "DSC00001.JPG".encode("utf-16-le") + b"\x00\x00"
                object_info = (
                    b"\x00" * 8
                    + (9).to_bytes(4, "little")
                    + b"\x00" * 40
                    + bytes([len(filename) // 2])
                    + filename
                )
                return object_info, self.send(handle, opcode, params)
            return b"", self.send(handle, opcode, params)

        def wait_event(self, handle):
            return type("NativeResponse", (), {
                "code": 0xC201,
                "session_id": 1,
                "transaction_id": 99,
                "params": [0xFFFFC001, 0, 0, 0, 0],
                "param_count": 1,
            })()

    info = CameraInfo(1, 2, 0x054C, 0x0001, "Sony", "Camera", "serial")
    backend = FakeBackend()
    manager = CameraManager(backend)
    camera = manager.connect(info)
    try:
        camera.open_session()
        result = camera.capture_still(tmp_path / "photo.jpg")
    finally:
        camera.close()

    assert isinstance(result, CaptureResult)
    assert result.object_handle == 0xFFFFC001
    assert result.path == tmp_path / "photo.jpg"
    assert result.path.read_bytes() == b"fake-jpeg"
    assert result.size == len(b"fake-jpeg")


def test_output_directory_uses_camera_filename(tmp_path, monkeypatch):
    info = CameraInfo(1, 2, 0x054C, 0x0001, "Sony", "Camera", "serial")
    camera = Camera(object(), info, 1)
    object_info = ObjectInfo(0xFFFFC001, 123, "DSC00001.JPG")

    monkeypatch.chdir(tmp_path)
    assert camera._resolve_output_path(None, object_info) == tmp_path / "DSC00001.JPG"
    assert camera._resolve_output_path("captures", object_info) == (
        Path("captures") / "DSC00001.JPG"
    )
    assert camera._resolve_output_path("renamed.jpg", object_info) == Path("renamed.jpg")
