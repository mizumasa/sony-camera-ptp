#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef _WIN32
#  define SC_API __declspec(dllexport)
#else
#  define SC_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct sc_device_info {
  int32_t bus_number;
  int32_t device_address;
  uint16_t vendor_id;
  uint16_t product_id;
  char manufacturer[64];
  char product[128];
  char serial_number[128];
} sc_device_info;

typedef struct sc_response {
  uint16_t code;
  uint32_t session_id;
  uint32_t transaction_id;
  uint32_t params[5];
  uint8_t param_count;
} sc_response;

SC_API size_t sc_enumerate(sc_device_info* output, size_t capacity);
SC_API void* sc_open(int32_t bus_number, int32_t device_address);
SC_API int sc_close(void* camera);
SC_API int sc_open_session(void* camera);
SC_API int sc_close_session(void* camera);
SC_API int sc_send(void* camera, uint16_t opcode, const uint32_t* params,
                   uint8_t param_count, const void* data, uint32_t data_size,
                   sc_response* response);
SC_API int sc_receive(void* camera, uint16_t opcode, const uint32_t* params,
                      uint8_t param_count, void** data, uint32_t* data_size,
                      sc_response* response);
SC_API int sc_wait_event(void* camera, sc_response* event);
SC_API int sc_reset(void* camera);
SC_API int sc_clear_halt(void* camera);
SC_API void sc_free_data(void* data);
SC_API const char* sc_last_error(void);

#ifdef __cplusplus
}
#endif
