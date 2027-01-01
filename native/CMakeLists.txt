cmake_minimum_required(VERSION 3.18)
project(sony_camera_bridge LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(Threads REQUIRED)

set(LIBUSB_PREFIX_HINTS
  "$ENV{LIBUSB_ROOT}"
  "$ENV{LIBUSB_1_0_ROOT}"
  "$ENV{CONDA_PREFIX}/Library"
  "$ENV{CONDA_PREFIX}")

if (DEFINED ENV{LIBUSB_ROOT} AND NOT "$ENV{LIBUSB_ROOT}" STREQUAL "")
  unset(LIBUSB_INCLUDE_DIR CACHE)
  unset(LIBUSB_LIBRARY CACHE)
  set(LIBUSB_ROOT_PATH "$ENV{LIBUSB_ROOT}")
  if (APPLE AND EXISTS "${LIBUSB_ROOT_PATH}/universal2")
    set(LIBUSB_ROOT_PATH "${LIBUSB_ROOT_PATH}/universal2")
  endif()
  if (APPLE AND
      EXISTS "${LIBUSB_ROOT_PATH}/include/libusb-1.0/libusb.h" AND
      EXISTS "${LIBUSB_ROOT_PATH}/lib/libusb-1.0.dylib")
    set(LIBUSB_INCLUDE_DIR
      "${LIBUSB_ROOT_PATH}/include" CACHE PATH "libusb include directory" FORCE)
    set(LIBUSB_LIBRARY
      "${LIBUSB_ROOT_PATH}/lib/libusb-1.0.dylib"
      CACHE FILEPATH "libusb library" FORCE)
  else()
    find_path(LIBUSB_INCLUDE_DIR
      NAMES libusb-1.0/libusb.h
      PATHS "${LIBUSB_ROOT_PATH}"
      PATH_SUFFIXES include Library/include
      NO_DEFAULT_PATH)
    find_library(LIBUSB_LIBRARY
      NAMES usb-1.0 libusb-1.0
      PATHS "${LIBUSB_ROOT_PATH}"
      PATH_SUFFIXES lib lib64 Library/lib Library/lib64
      NO_DEFAULT_PATH)
  endif()
else()
  find_path(LIBUSB_INCLUDE_DIR
    NAMES libusb-1.0/libusb.h
    HINTS ${LIBUSB_PREFIX_HINTS}
    PATH_SUFFIXES include Library/include)
  find_library(LIBUSB_LIBRARY
    NAMES usb-1.0 libusb-1.0
    HINTS ${LIBUSB_PREFIX_HINTS}
    PATH_SUFFIXES lib lib64 Library/lib Library/lib64)
endif()

if (NOT LIBUSB_INCLUDE_DIR OR NOT LIBUSB_LIBRARY)
  message(FATAL_ERROR
    "libusb-1.0 was not found. Install it and set LIBUSB_ROOT if necessary.")
endif()

add_library(sony_camera_bridge SHARED sony_camera_bridge.cpp)
target_include_directories(sony_camera_bridge PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}"
  "${LIBUSB_INCLUDE_DIR}")
target_link_libraries(sony_camera_bridge PRIVATE ${LIBUSB_LIBRARY} Threads::Threads)

if (MSVC)
  target_compile_definitions(sony_camera_bridge PRIVATE _CRT_SECURE_NO_WARNINGS)
endif()

set_target_properties(sony_camera_bridge PROPERTIES
  OUTPUT_NAME "sony_camera_bridge"
  POSITION_INDEPENDENT_CODE ON)

install(TARGETS sony_camera_bridge
  RUNTIME DESTINATION sony_camera_ptp
  LIBRARY DESTINATION sony_camera_ptp
  ARCHIVE DESTINATION sony_camera_ptp)
