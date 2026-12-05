#pragma once

#include <cstdint>

inline constexpr std::uint32_t ExtensionRequestMagic = 0x51584d4f; // OMXQ
inline constexpr std::uint32_t ExtensionResponseMagic = 0x52584d4f; // OMXR
inline constexpr std::uint32_t ExtensionStreamApi = 1;
inline constexpr std::uint32_t ExtensionMaxInput = 1024 * 1024;
inline constexpr std::uint32_t ExtensionMaxOutput = 1024 * 1024;
inline constexpr std::uint32_t ExtensionProbeQuota = 4096;

// Each wire header contains four little-endian 32-bit fields.
struct ExtensionRequest {
    std::uint32_t magic;
    std::uint32_t api;
    std::uint32_t inputBytes;
    std::uint32_t outputQuota;
};

struct ExtensionResponse {
    std::uint32_t magic;
    std::uint32_t api;
    std::uint32_t artifactBytes;
    std::uint32_t reserved;
};

static_assert(sizeof(ExtensionRequest) == 16 && sizeof(ExtensionResponse) == 16);

enum class ExtensionProbeMode : std::uint32_t {
    permissions, wrongApi, declaredOverrun, streamedOverrun, truncated, trailingBytes, wrongContent, failed, timedOut,
    outputCollision,
};

// The diagnostic payload is internal to the bundled probe.
struct ExtensionProbeInput {
    ExtensionProbeMode mode;
    wchar_t approvedPath[512];
    wchar_t privatePath[512];
    wchar_t deniedOutput[512];
    unsigned short port;
    char sample[23];
};

inline constexpr char ExtensionProbeSample[] = "Omnora extension input";
static_assert(sizeof(ExtensionProbeSample) == sizeof(ExtensionProbeInput::sample));
static_assert(sizeof(ExtensionProbeInput) <= ExtensionMaxInput);
