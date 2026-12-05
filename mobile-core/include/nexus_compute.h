#ifndef NEXUS_COMPUTE_H
#define NEXUS_COMPUTE_H
#include <stdint.h>
#include <stddef.h>
/* 0 success, 1 invalid expression, 2 bridge error. Output unchanged on error. */
int32_t nexus_compute_evaluate(const uint8_t *input, size_t len, int64_t *output);
#endif
