# Native bridge

`sony_camera_bridge.cpp` exposes a small C ABI so the Python layer does not depend on C++ name mangling or vendor SDK class layout.

The bridge uses libusb-1.0 and PTP containers. The required public error values are
defined in `sony_camera_types.h`, so building this project does not require the
`CameraRemoteCommand-2.02.00` directory.

## Build

From this directory:

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
```

On macOS or Linux, install libusb with the system package manager. On Windows, provide a libusb development installation and set `LIBUSB_ROOT` if CMake cannot find it.

Then either place the resulting shared library beside `sony_camera_ptp/_native.py`, or set:

```text
SONY_CAMERA_NATIVE_LIBRARY=/absolute/path/to/sony_camera_bridge.dll|dylib|so
```

For production pip wheels, build one native wheel artifact per supported platform/architecture and include the corresponding shared library in the wheel.
