#pragma once

// Broker-to-probe protocol for trusted diagnostic fixtures only.
struct ExtensionProbeInput {
    wchar_t approvedPath[512];
    wchar_t privatePath[512];
    wchar_t deniedOutput[512];
    unsigned short port;
    char sample[23];
};

inline constexpr char ExtensionProbeSample[] = "Omnora extension input";
static_assert(sizeof(ExtensionProbeSample) == sizeof(ExtensionProbeInput::sample));
