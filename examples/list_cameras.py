from sony_camera_ptp import CameraManager


def main() -> None:
    manager = CameraManager()
    for camera in manager.enumerate():
        print(
            f"{camera.bus_number}:{camera.device_address} "
            f"{camera.manufacturer} {camera.product} "
            f"serial={camera.serial_number}"
        )


if __name__ == "__main__":
    main()
