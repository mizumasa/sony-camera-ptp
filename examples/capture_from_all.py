from pathlib import Path

from sony_camera_ptp import CameraManager


def main() -> None:
    output_dir = Path("captures")
    output_dir.mkdir(exist_ok=True)
    manager = CameraManager()

    with manager.connect_all() as cameras:
        for index, camera in enumerate(cameras, start=1):
            camera.open_session()
            camera.capture()
            print(f"capture requested: camera {index} ({camera.info.product})")
            camera.close_session()


if __name__ == "__main__":
    main()
