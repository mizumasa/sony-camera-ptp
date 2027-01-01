#!/usr/bin/env bash
set -euo pipefail

work_dir="/tmp/sony-camera-ptp-libusb"
source_dir="${work_dir}/src"
rm -rf "${work_dir}"
mkdir -p "${work_dir}"

git clone --depth 1 https://github.com/libusb/libusb-cmake.git "${source_dir}"

cmake -S "${source_dir}" -B "${work_dir}/build" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="${work_dir}" \
  -DLIBUSB_BUILD_SHARED_LIBS=ON \
  -DLIBUSB_BUILD_TESTING=OFF \
  -DLIBUSB_ENABLE_UDEV=OFF
cmake --build "${work_dir}/build" --config Release --target install

echo "Linux libusb prefix: ${work_dir}"
