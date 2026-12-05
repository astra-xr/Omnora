#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <cstdint>

namespace {
struct Header {
    std::uint32_t magic;
    std::uint32_t version;
    std::uint32_t length;
    std::uint32_t limit;
};
static_assert(sizeof(Header) == 16);

bool inContainer()
{
    using Query = decltype(&GetTokenInformation);
    const auto query = reinterpret_cast<Query>(
        GetProcAddress(GetModuleHandleW(L"KernelBase.dll"), "GetTokenInformation"));
    DWORD active = 0, size = 0;
    return query && query(GetCurrentProcessToken(), TokenIsAppContainer, &active, sizeof(active), &size) && active;
}

bool write(HANDLE pipe, const void *data, DWORD size)
{
    DWORD count = 0;
    return WriteFile(pipe, data, size, &count, nullptr) && count == size;
}

DWORD uppercase()
{
    if (!inContainer()) return 10;
    const auto input = GetStdHandle(STD_INPUT_HANDLE);
    const auto output = GetStdHandle(STD_OUTPUT_HANDLE);
    constexpr auto limit = 1024u * 1024;
    DWORD count = 0;
    Header request;
    if (!ReadFile(input, &request, sizeof(request), &count, nullptr) || count != sizeof(request) ||
        request.magic != 0x51584d4f || request.version != 1 || !request.length ||
        request.length > request.limit || request.limit > limit)
        return 11;
#ifdef OMNORA_SAMPLE_FAIL
    return 14;
#endif
#ifdef OMNORA_SAMPLE_WAIT
    Sleep(8000);
#endif
    const Header response{0x52584d4f, 1, request.length, 0};
    if (!write(output, &response, sizeof(response))) return 12;
    unsigned char buffer[2048];
    for (auto remaining = request.length; remaining; remaining -= count) {
        const DWORD wanted = remaining < sizeof(buffer) ? remaining : sizeof(buffer);
        if (!ReadFile(input, buffer, wanted, &count, nullptr) || !count) return 13;
        for (DWORD i = 0; i < count; ++i) {
            if (buffer[i] >= 'a' && buffer[i] <= 'z') buffer[i] -= 'a' - 'A';
        }
        if (!write(output, buffer, count)) return 12;
    }
    return 0;
}
}

// Build with the x64 MSVC tools and link only kernel32.lib.
extern "C" void WINAPI PluginEntry() { ExitProcess(uppercase()); }
