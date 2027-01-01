from sony_camera_ptp import CameraInfo, CameraManager, Response


def test_public_types_are_importable():
    info = CameraInfo(1, 2, 0x054C, 0x0001, "Sony", "Camera", "serial")
    assert info.key == (1, 2)
    assert Response(0x2001, 0, 1, ()).code == 0x2001


def test_manager_accepts_injected_backend():
    class EmptyBackend:
        def enumerate(self):
            return []

    assert CameraManager(EmptyBackend()).enumerate() == []
