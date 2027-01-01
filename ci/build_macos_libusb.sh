#!/usr/bin/env bash
set -euo pipefail

work_dir="${GITHUB_WORKSPACE:-${RUNNER_TEMP:-/tmp}}/.ci-libusb-universal2"
source_dir="${work_dir}/src"
rm -rf "${work_dir}"
mkdir -p "${work_dir}"

git clone --depth 1 https://github.com/libusb/libusb-cmake.git "${source_dir}"

for arch in arm64 x86_64; do
  cmake -S "${source_dir}" -B "${work_dir}/build-${arch}" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_OSX_ARCHITECTURES="${arch}" \
    -DCMAKE_OSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-11.0}" \
    -DCMAKE_INSTALL_PREFIX="${work_dir}/${arch}" \
    -DLIBUSB_BUILD_SHARED_LIBS=ON \
    -DLIBUSB_BUILD_TESTING=OFF
  cmake --build "${work_dir}/build-${arch}" --config Release --target install
done

mkdir -p "${work_dir}/universal2/include" "${work_dir}/universal2/lib"
cp -R "${work_dir}/arm64/include/libusb-1.0" "${work_dir}/universal2/include/"
arm64_libusb="$(find "${work_dir}/arm64/lib" -maxdepth 1 -type f -name 'libusb-1.0*.dylib' | head -n 1)"
x86_64_libusb="$(find "${work_dir}/x86_64/lib" -maxdepth 1 -type f -name 'libusb-1.0*.dylib' | head -n 1)"
test -n "${arm64_libusb}" && test -n "${x86_64_libusb}"
lipo -create \
  "${arm64_libusb}" \
  "${x86_64_libusb}" \
  -output "${work_dir}/universal2/lib/libusb-1.0.dylib"
install_name_tool -id "@rpath/libusb-1.0.dylib" \
  "${work_dir}/universal2/lib/libusb-1.0.dylib"

echo "Universal libusb prefix: ${work_dir}/universal2"
