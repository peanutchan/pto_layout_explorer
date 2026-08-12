#ifdef _WIN32
#define TL_EXPORT __declspec(dllexport)
#else
#define TL_EXPORT
#endif

#define ERROR_BUF_SIZE 1024
static char error_buf[ERROR_BUF_SIZE];

extern "C" TL_EXPORT const char* get_last_error() {
    return error_buf;
}

extern "C" TL_EXPORT int init() {
    error_buf[0] = '\0';
    return 0;
}

#ifndef AICORE
#define AICORE [aicore]
#endif
extern "C" __global__ AICORE void vmi_dynamic_quant_pertoken_bf16_4x32_kernel(
    __gm__ void *, __gm__ void *, __gm__ void *);

extern "C" TL_EXPORT int call(void * src_gm, void * scale_gm, void * out_gm, void *stream) {
  vmi_dynamic_quant_pertoken_bf16_4x32_kernel<<<(1 * 1 * 1), 66560, stream>>>(
      (__gm__ void *)src_gm, (__gm__ void *)scale_gm, (__gm__ void *)out_gm);
  return 0;
}
