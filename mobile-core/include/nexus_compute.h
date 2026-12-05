#ifndef NEXUS_COMPUTE_H
#define NEXUS_COMPUTE_H
#include <stdint.h>
#include <stddef.h>
/* 0 success, 1 invalid expression, 2 bridge error. Output unchanged on error. */
int32_t nexus_compute_evaluate(const uint8_t *input, size_t len, int64_t *output);
/* UTF-8 JSON array, positive byte count or -1. No trust enrollment. */
int32_t nexus_discover_peers(const uint8_t *input, size_t len, uint8_t *output, size_t capacity);
int32_t nexus_inspect_capsule(const uint8_t *input, size_t len, uint8_t *output, size_t capacity);
int32_t nexus_check_update(const uint8_t *input, size_t len, uint8_t *output, size_t capacity);
int32_t nexus_signed_library(const uint8_t *input, size_t len, uint8_t *output, size_t capacity);
#endif
