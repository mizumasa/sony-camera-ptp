#include "sony_camera_bridge.h"

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#endif

#include <libusb-1.0/libusb.h>

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <iterator>
#include <mutex>
#include <new>
#include <string>
#include <vector>

#include "sony_camera_types.h"

namespace {

constexpr int kOk = SONY_CAMERA_OK;
constexpr int kInvalidParameter = SONY_CAMERA_ERROR_INVALID_PARAMETER;
constexpr int kUsbInit = SONY_CAMERA_ERROR_USB_INIT;
constexpr int kUsbNotFound = SONY_CAMERA_ERROR_USB_DEVICE_NOT_FOUND;
constexpr int kUsbOpen = SONY_CAMERA_ERROR_USB_OPEN;
constexpr int kUsbTimeout = SONY_CAMERA_ERROR_USB_TIMEOUT;
constexpr int kUsbHalted = SONY_CAMERA_ERROR_USB_ENDPOINT_HALTED;
constexpr int kUsbOverflow = SONY_CAMERA_ERROR_USB_OVERFLOW;
constexpr int kUsbDisconnected = SONY_CAMERA_ERROR_USB_DISCONNECTED;
constexpr int kUsbOther = SONY_CAMERA_ERROR_USB_OTHER;
constexpr int kPtpTransaction = SONY_CAMERA_PTP_ERROR_TRANSACTION;
constexpr uint16_t kPtpClass = 6;
constexpr uint32_t kHeaderSize = 12;
constexpr uint32_t kTransferTimeoutMs = 30000;
constexpr uint32_t kReadBufferSize = 10 * 1024 * 1024;

thread_local std::string g_last_error;

void set_error(const std::string& message) { g_last_error = message; }

int usb_error(int code) {
  switch (code) {
    case LIBUSB_ERROR_TIMEOUT: return kUsbTimeout;
    case LIBUSB_ERROR_PIPE: return kUsbHalted;
    case LIBUSB_ERROR_OVERFLOW: return kUsbOverflow;
    case LIBUSB_ERROR_NO_DEVICE: return kUsbDisconnected;
    default: return kUsbOther;
  }
}

int fail_usb(int code, const char* operation) {
  set_error(std::string(operation) + ": " + libusb_error_name(code));
  return code < 0 ? usb_error(code) : kUsbOther;
}

struct InterfaceInfo {
  int configuration = 0;
  int interface_number = -1;
  int alternate_setting = 0;
  unsigned char bulk_in = 0;
  unsigned char bulk_out = 0;
  unsigned char interrupt_in = 0;
};

bool find_ptp_interface(libusb_device* device, InterfaceInfo& result) {
  libusb_device_descriptor descriptor{};
  if (libusb_get_device_descriptor(device, &descriptor) != 0) return false;

  for (int config_index = 0; config_index < descriptor.bNumConfigurations;
       ++config_index) {
    libusb_config_descriptor* config = nullptr;
    if (libusb_get_config_descriptor(device, config_index, &config) != 0 ||
        config == nullptr) {
      continue;
    }
    for (int i = 0; i < config->bNumInterfaces; ++i) {
      const libusb_interface& iface = config->interface[i];
      for (int a = 0; a < iface.num_altsetting; ++a) {
        const libusb_interface_descriptor& alt = iface.altsetting[a];
        if (alt.bInterfaceClass != kPtpClass) continue;
        InterfaceInfo candidate;
        candidate.configuration = config->bConfigurationValue;
        candidate.interface_number = alt.bInterfaceNumber;
        candidate.alternate_setting = alt.bAlternateSetting;
        for (int e = 0; e < alt.bNumEndpoints; ++e) {
          const libusb_endpoint_descriptor& endpoint = alt.endpoint[e];
          const unsigned char type = endpoint.bmAttributes & LIBUSB_TRANSFER_TYPE_MASK;
          if (type == LIBUSB_TRANSFER_TYPE_BULK &&
              endpoint.bEndpointAddress & LIBUSB_ENDPOINT_IN) {
            candidate.bulk_in = endpoint.bEndpointAddress;
          } else if (type == LIBUSB_TRANSFER_TYPE_BULK) {
            candidate.bulk_out = endpoint.bEndpointAddress;
          } else if (type == LIBUSB_TRANSFER_TYPE_INTERRUPT &&
                     endpoint.bEndpointAddress & LIBUSB_ENDPOINT_IN) {
            candidate.interrupt_in = endpoint.bEndpointAddress;
          }
        }
        if (candidate.bulk_in && candidate.bulk_out) {
          result = candidate;
          libusb_free_config_descriptor(config);
          return true;
        }
      }
    }
    libusb_free_config_descriptor(config);
  }
  return false;
}

void copy_string(char* destination, size_t capacity, libusb_device_handle* handle,
                 uint8_t descriptor_index) {
  if (!destination || capacity == 0) return;
  destination[0] = '\0';
  if (!handle || descriptor_index == 0) return;
  std::vector<unsigned char> buffer(capacity, 0);
  int count = libusb_get_string_descriptor_ascii(
      handle, descriptor_index, buffer.data(), static_cast<int>(buffer.size() - 1));
  if (count > 0) {
    std::memcpy(destination, buffer.data(),
                std::min(static_cast<size_t>(count), capacity - 1));
    destination[capacity - 1] = '\0';
  }
}

struct CameraHandle {
  libusb_context* context = nullptr;
  libusb_device_handle* handle = nullptr;
  InterfaceInfo interface_info;
  uint32_t session_id = 0;
  uint32_t transaction_id = 0;
  std::mutex mutex;

  ~CameraHandle() {
    if (handle) {
      libusb_release_interface(handle, interface_info.interface_number);
      libusb_close(handle);
    }
    if (context) libusb_exit(context);
  }
};

int bulk_write(CameraHandle* camera, const void* data, uint32_t size) {
  int transferred = 0;
  int rc = libusb_bulk_transfer(
      camera->handle, camera->interface_info.bulk_out,
      const_cast<unsigned char*>(static_cast<const unsigned char*>(data)),
      static_cast<int>(size), &transferred, kTransferTimeoutMs);
  if (rc != 0) return fail_usb(rc, "bulk write");
  if (static_cast<uint32_t>(transferred) != size) {
    set_error("bulk write transferred fewer bytes than requested");
    return kUsbOther;
  }
  return kOk;
}

int bulk_read(CameraHandle* camera, unsigned char* data, uint32_t capacity,
              int* transferred) {
  int actual = 0;
  int rc = libusb_bulk_transfer(camera->handle, camera->interface_info.bulk_in,
                                data, static_cast<int>(capacity), &actual,
                                kTransferTimeoutMs);
  if (rc != 0) return fail_usb(rc, "bulk read");
  *transferred = actual;
  return kOk;
}

int read_response(CameraHandle* camera, sc_response* response) {
  std::vector<unsigned char> buffer(kReadBufferSize, 0);
  int actual = 0;
  int rc = bulk_read(camera, buffer.data(), static_cast<uint32_t>(buffer.size()), &actual);
  if (rc != kOk) return rc;
  if (actual < static_cast<int>(kHeaderSize)) {
    set_error("PTP response is shorter than its header");
    return kPtpTransaction;
  }
  uint16_t type = 0;
  uint16_t code = 0;
  uint32_t length = 0;
  uint32_t transaction_id = 0;
  std::memcpy(&type, buffer.data() + 4, 2);
  std::memcpy(&code, buffer.data() + 6, 2);
  std::memcpy(&length, buffer.data(), 4);
  std::memcpy(&transaction_id, buffer.data() + 8, 4);
  if (type != 0x0003 || length < kHeaderSize || length > static_cast<uint32_t>(actual)) {
    set_error("invalid PTP response container");
    return kPtpTransaction;
  }
  response->code = code;
  response->session_id = camera->session_id;
  response->transaction_id = transaction_id;
  const uint32_t count = std::min<uint32_t>((length - kHeaderSize) / 4, 5);
  response->param_count = static_cast<uint8_t>(count);
  std::fill(std::begin(response->params), std::end(response->params), 0);
  if (count) std::memcpy(response->params, buffer.data() + kHeaderSize, count * 4);
  return kOk;
}

int send_request(CameraHandle* camera, uint16_t opcode, const uint32_t* params,
                 uint8_t count) {
  std::vector<unsigned char> packet(kHeaderSize + count * sizeof(uint32_t), 0);
  uint32_t length = static_cast<uint32_t>(packet.size());
  uint16_t type = 0x0001;
  std::memcpy(packet.data(), &length, 4);
  std::memcpy(packet.data() + 4, &type, 2);
  std::memcpy(packet.data() + 6, &opcode, 2);
  std::memcpy(packet.data() + 8, &camera->transaction_id, 4);
  if (count) std::memcpy(packet.data() + kHeaderSize, params, count * 4);
  return bulk_write(camera, packet.data(), length);
}

int send_data(CameraHandle* camera, uint16_t opcode, const void* data, uint32_t size) {
  std::vector<unsigned char> packet(kHeaderSize + size, 0);
  uint32_t length = static_cast<uint32_t>(packet.size());
  uint16_t type = 0x0002;
  std::memcpy(packet.data(), &length, 4);
  std::memcpy(packet.data() + 4, &type, 2);
  std::memcpy(packet.data() + 6, &opcode, 2);
  std::memcpy(packet.data() + 8, &camera->transaction_id, 4);
  if (size) std::memcpy(packet.data() + kHeaderSize, data, size);
  return bulk_write(camera, packet.data(), length);
}

int read_data(CameraHandle* camera, void** output, uint32_t* output_size) {
  std::vector<unsigned char> first(kReadBufferSize, 0);
  int actual = 0;
  int rc = bulk_read(camera, first.data(), static_cast<uint32_t>(first.size()), &actual);
  if (rc != kOk) return rc;
  if (actual < static_cast<int>(kHeaderSize)) {
    set_error("PTP data is shorter than its header");
    return kPtpTransaction;
  }
  uint32_t length = 0;
  uint16_t type = 0;
  std::memcpy(&length, first.data(), 4);
  std::memcpy(&type, first.data() + 4, 2);
  if (type != 0x0002 || length < kHeaderSize) {
    set_error("invalid PTP data container");
    return kPtpTransaction;
  }
  const uint32_t payload_size = length - kHeaderSize;
  unsigned char* result = static_cast<unsigned char*>(std::malloc(payload_size ? payload_size : 1));
  if (!result) {
    set_error("could not allocate PTP response data");
    return kUsbOther;
  }
  uint32_t copied = static_cast<uint32_t>(std::max(0, actual - static_cast<int>(kHeaderSize)));
  copied = std::min(copied, payload_size);
  if (copied) std::memcpy(result, first.data() + kHeaderSize, copied);
  while (copied < payload_size) {
    std::vector<unsigned char> chunk(std::min<uint32_t>(kReadBufferSize, payload_size - copied));
    int count = 0;
    rc = bulk_read(camera, chunk.data(), static_cast<uint32_t>(chunk.size()), &count);
    if (rc != kOk) {
      std::free(result);
      return rc;
    }
    if (count <= 0) {
      std::free(result);
      set_error("empty PTP data transfer");
      return kPtpTransaction;
    }
    std::memcpy(result + copied, chunk.data(), std::min<uint32_t>(count, payload_size - copied));
    copied += std::min<uint32_t>(count, payload_size - copied);
  }
  *output = result;
  *output_size = payload_size;
  return kOk;
}

bool is_target(libusb_device* device, int32_t bus, int32_t address) {
  if (bus == 0 && address == 0) return true;
  return static_cast<int32_t>(libusb_get_bus_number(device)) == bus &&
         static_cast<int32_t>(libusb_get_device_address(device)) == address;
}

}  // namespace

extern "C" {

SC_API size_t sc_enumerate(sc_device_info* output, size_t capacity) {
  if (!output && capacity) {
    set_error("output is null");
    return 0;
  }
  libusb_context* context = nullptr;
  int rc = libusb_init(&context);
  if (rc != 0) {
    fail_usb(rc, "libusb init");
    return 0;
  }
  libusb_device** devices = nullptr;
  ssize_t count = libusb_get_device_list(context, &devices);
  if (count < 0) {
    fail_usb(static_cast<int>(count), "enumerate USB devices");
    libusb_exit(context);
    return 0;
  }
  size_t found = 0;
  for (ssize_t i = 0; i < count && found < capacity; ++i) {
    libusb_device* device = devices[i];
    InterfaceInfo interface_info;
    if (!find_ptp_interface(device, interface_info)) continue;
    libusb_device_descriptor descriptor{};
    if (libusb_get_device_descriptor(device, &descriptor) != 0) continue;
    sc_device_info& item = output[found++];
    std::memset(&item, 0, sizeof(item));
    item.bus_number = libusb_get_bus_number(device);
    item.device_address = libusb_get_device_address(device);
    item.vendor_id = descriptor.idVendor;
    item.product_id = descriptor.idProduct;
    libusb_device_handle* handle = nullptr;
    if (libusb_open(device, &handle) == 0) {
      copy_string(item.manufacturer, sizeof(item.manufacturer), handle, descriptor.iManufacturer);
      copy_string(item.product, sizeof(item.product), handle, descriptor.iProduct);
      copy_string(item.serial_number, sizeof(item.serial_number), handle, descriptor.iSerialNumber);
      libusb_close(handle);
    }
  }
  libusb_free_device_list(devices, 1);
  libusb_exit(context);
  return found;
}

SC_API void* sc_open(int32_t bus_number, int32_t device_address) {
  auto* camera = new (std::nothrow) CameraHandle();
  if (!camera) {
    set_error("could not allocate camera handle");
    return nullptr;
  }
  int rc = libusb_init(&camera->context);
  if (rc != 0) {
    fail_usb(rc, "libusb init");
    delete camera;
    return nullptr;
  }
  libusb_device** devices = nullptr;
  ssize_t count = libusb_get_device_list(camera->context, &devices);
  if (count < 0) {
    fail_usb(static_cast<int>(count), "enumerate USB devices");
    delete camera;
    return nullptr;
  }
  libusb_device* selected = nullptr;
  for (ssize_t i = 0; i < count; ++i) {
    if (!is_target(devices[i], bus_number, device_address)) continue;
    InterfaceInfo info;
    if (find_ptp_interface(devices[i], info)) {
      selected = devices[i];
      camera->interface_info = info;
      libusb_ref_device(selected);
      break;
    }
  }
  libusb_free_device_list(devices, 1);
  if (!selected) {
    set_error("no PTP camera found for the requested bus/address");
    delete camera;
    return nullptr;
  }
  rc = libusb_open(selected, &camera->handle);
  libusb_unref_device(selected);
  if (rc != 0) {
    fail_usb(rc, "open camera");
    delete camera;
    return nullptr;
  }
#if defined(LIBUSB_API_VERSION) && LIBUSB_API_VERSION >= 0x01000105
  libusb_set_auto_detach_kernel_driver(camera->handle, 1);
#endif
  rc = libusb_set_configuration(camera->handle, camera->interface_info.configuration);
  if (rc != 0 && rc != LIBUSB_ERROR_BUSY) {
    fail_usb(rc, "set USB configuration");
    delete camera;
    return nullptr;
  }
  rc = libusb_claim_interface(camera->handle, camera->interface_info.interface_number);
  if (rc != 0) {
    fail_usb(rc, "claim PTP interface");
    delete camera;
    return nullptr;
  }
  return camera;
}

SC_API int sc_close(void* opaque) {
  if (!opaque) return kInvalidParameter;
  delete static_cast<CameraHandle*>(opaque);
  return kOk;
}

SC_API int sc_send(void* opaque, uint16_t opcode, const uint32_t* params,
                   uint8_t param_count, const void* data, uint32_t data_size,
                   sc_response* response) {
  if (!opaque || !response || param_count > 5 || (data_size && !data)) {
    set_error("invalid sc_send arguments");
    return kInvalidParameter;
  }
  auto* camera = static_cast<CameraHandle*>(opaque);
  std::lock_guard<std::mutex> lock(camera->mutex);
  if (opcode == 0x1002) {
    camera->session_id = 0;
    camera->transaction_id = 0;
  }
  int rc = send_request(camera, opcode, params, param_count);
  if (rc == kOk && data_size) rc = send_data(camera, opcode, data, data_size);
  if (rc == kOk) rc = read_response(camera, response);
  if (rc == kOk) ++camera->transaction_id;
  return rc;
}

SC_API int sc_receive(void* opaque, uint16_t opcode, const uint32_t* params,
                      uint8_t param_count, void** data, uint32_t* data_size,
                      sc_response* response) {
  if (!opaque || !data || !data_size || !response || param_count > 5) {
    set_error("invalid sc_receive arguments");
    return kInvalidParameter;
  }
  *data = nullptr;
  *data_size = 0;
  auto* camera = static_cast<CameraHandle*>(opaque);
  std::lock_guard<std::mutex> lock(camera->mutex);
  int rc = send_request(camera, opcode, params, param_count);
  if (rc == kOk) rc = read_data(camera, data, data_size);
  if (rc == kOk) rc = read_response(camera, response);
  if (rc == kOk) ++camera->transaction_id;
  return rc;
}

SC_API int sc_open_session(void* opaque) {
  uint32_t params[1] = {1};
  sc_response response{};
  return sc_send(opaque, 0x1002, params, 1, nullptr, 0, &response);
}

SC_API int sc_close_session(void* opaque) {
  sc_response response{};
  return sc_send(opaque, 0x1003, nullptr, 0, nullptr, 0, &response);
}

SC_API int sc_wait_event(void* opaque, sc_response* event) {
  if (!opaque || !event) return kInvalidParameter;
  auto* camera = static_cast<CameraHandle*>(opaque);
  std::lock_guard<std::mutex> lock(camera->mutex);
  unsigned char buffer[1024] = {};
  int actual = 0;
  int rc = libusb_interrupt_transfer(camera->handle, camera->interface_info.interrupt_in,
                                     buffer, sizeof(buffer), &actual,
                                     kTransferTimeoutMs);
  if (rc != 0) return fail_usb(rc, "interrupt read");
  if (actual < static_cast<int>(kHeaderSize)) {
    set_error("PTP event is shorter than its header");
    return kPtpTransaction;
  }
  uint32_t length = 0;
  uint16_t type = 0;
  std::memcpy(&length, buffer, 4);
  std::memcpy(&type, buffer + 4, 2);
  if (type != 0x0004 || length > static_cast<uint32_t>(actual)) {
    set_error("invalid PTP event container");
    return kPtpTransaction;
  }
  std::memset(event, 0, sizeof(*event));
  std::memcpy(&event->code, buffer + 6, 2);
  std::memcpy(&event->transaction_id, buffer + 8, 4);
  event->session_id = camera->session_id;
  event->param_count = static_cast<uint8_t>(std::min<uint32_t>((length - kHeaderSize) / 4, 5));
  if (event->param_count) std::memcpy(event->params, buffer + kHeaderSize, event->param_count * 4);
  return kOk;
}

SC_API int sc_reset(void* opaque) {
  if (!opaque) return kInvalidParameter;
  auto* camera = static_cast<CameraHandle*>(opaque);
  int rc = libusb_reset_device(camera->handle);
  return rc == 0 ? kOk : fail_usb(rc, "reset camera");
}

SC_API int sc_clear_halt(void* opaque) {
  if (!opaque) return kInvalidParameter;
  auto* camera = static_cast<CameraHandle*>(opaque);
  int rc = libusb_clear_halt(camera->handle, camera->interface_info.bulk_in);
  if (rc == 0) rc = libusb_clear_halt(camera->handle, camera->interface_info.bulk_out);
  if (rc == 0 && camera->interface_info.interrupt_in)
    rc = libusb_clear_halt(camera->handle, camera->interface_info.interrupt_in);
  return rc == 0 ? kOk : fail_usb(rc, "clear USB halt");
}

SC_API void sc_free_data(void* data) { std::free(data); }

SC_API const char* sc_last_error(void) { return g_last_error.c_str(); }

}  // extern "C"
