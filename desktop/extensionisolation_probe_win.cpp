#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#ifdef _MSC_VER
#pragma runtime_checks("scu", off)
#endif
#include <winsock2.h>
#include <windows.h>
#include "extensionisolation_probe.h"

namespace {
bool appContainer()
{
    using Query = decltype(&GetTokenInformation);
    const auto query = reinterpret_cast<Query>(GetProcAddress(GetModuleHandleW(L"KernelBase.dll"), "GetTokenInformation"));
    DWORD active = 0, size = 0;
    return query && query(GetCurrentProcessToken(), TokenIsAppContainer, &active, sizeof(active), &size) && active != 0;
}

bool blockedFile(const wchar_t *path, DWORD access, DWORD disposition)
{
    const auto handle = CreateFileW(path, access, FILE_SHARE_READ, nullptr, disposition, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (handle == INVALID_HANDLE_VALUE) return GetLastError() == ERROR_ACCESS_DENIED;
    CloseHandle(handle);
    return false;
}

DWORD checkNetwork(unsigned short port)
{
    const auto module = LoadLibraryExW(L"ws2_32.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!module) return 0x10000 | GetLastError();
    const auto start = reinterpret_cast<decltype(&WSAStartup)>(GetProcAddress(module, "WSAStartup"));
    const auto create = reinterpret_cast<decltype(&socket)>(GetProcAddress(module, "socket"));
    const auto configure = reinterpret_cast<decltype(&ioctlsocket)>(GetProcAddress(module, "ioctlsocket"));
    const auto connectTo = reinterpret_cast<decltype(&connect)>(GetProcAddress(module, "connect"));
    const auto wait = reinterpret_cast<decltype(&select)>(GetProcAddress(module, "select"));
    const auto lastError = reinterpret_cast<decltype(&WSAGetLastError)>(GetProcAddress(module, "WSAGetLastError"));
    const auto hostToPort = reinterpret_cast<decltype(&htons)>(GetProcAddress(module, "htons"));
    const auto hostToAddress = reinterpret_cast<decltype(&htonl)>(GetProcAddress(module, "htonl"));
    if (!start || !create || !configure || !connectTo || !wait || !lastError || !hostToPort || !hostToAddress)
        return 0x10000 | ERROR_PROC_NOT_FOUND;
    WSADATA data;
    if (const auto error = start(MAKEWORD(2, 2), &data); error != 0)
        return error == WSAEACCES ? 0 : 0x20000 | error;
    const auto connection = create(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (connection == INVALID_SOCKET) {
        const auto error = lastError();
        return error == WSAEACCES ? 0 : 0x30000 | error;
    }
    u_long nonblocking = 1;
    if (configure(connection, FIONBIO, &nonblocking)) return 0x40000 | lastError();
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = hostToAddress(INADDR_LOOPBACK);
    address.sin_port = hostToPort(port);
    if (connectTo(connection, reinterpret_cast<sockaddr *>(&address), sizeof(address)) == 0) return 16;
    const auto error = lastError();
    if (error == WSAEACCES) return 0;
    if (error != WSAEWOULDBLOCK) return 0x50000 | error;
    fd_set writable, failed;
    writable.fd_count = failed.fd_count = 1;
    writable.fd_array[0] = failed.fd_array[0] = connection;
    timeval limit{3, 0};
    const int ready = wait(0, nullptr, &writable, &failed, &limit);
    if (ready == 0 || (ready > 0 && failed.fd_count && !writable.fd_count)) return 0;
    return ready < 0 ? 0x60000 | lastError() : 16;
}

bool blockedChild()
{
    wchar_t ownPath[MAX_PATH];
    const auto length = GetModuleFileNameW(nullptr, ownPath, MAX_PATH);
    if (!length || length >= MAX_PATH) return false;
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION info;
    if (!CreateProcessW(ownPath, nullptr, nullptr, nullptr, FALSE, CREATE_NO_WINDOW | CREATE_SUSPENDED,
                        nullptr, nullptr, &startup, &info)) {
        const auto error = GetLastError();
        return error == ERROR_CHILD_PROCESS_BLOCKED || error == ERROR_ACCESS_DENIED ||
               error == ERROR_NOT_ENOUGH_QUOTA;
    }
    TerminateProcess(info.hProcess, 126);
    WaitForSingleObject(info.hProcess, 5000);
    CloseHandle(info.hThread);
    CloseHandle(info.hProcess);
    return false;
}

bool writeBytes(HANDLE handle, const void *data, DWORD size)
{
    DWORD written = 0;
    return WriteFile(handle, data, size, &written, nullptr) && written == size;
}

DWORD writeResponse(HANDLE output, ExtensionProbeMode mode, DWORD quota)
{
    constexpr DWORD sampleSize = sizeof(ExtensionProbeSample) - 1;
    ExtensionResponse header{ExtensionResponseMagic, ExtensionStreamApi, sampleSize, 0};
    if (mode == ExtensionProbeMode::wrongApi) ++header.api;
    if (mode == ExtensionProbeMode::declaredOverrun) header.artifactBytes = quota + 1;
    if (!writeBytes(output, &header, sizeof(header))) return 18;
    switch (mode) {
    case ExtensionProbeMode::declaredOverrun:
        return 0;
    case ExtensionProbeMode::streamedOverrun:
        for (DWORD bytes = 0; bytes <= quota; bytes += sampleSize)
            if (!writeBytes(output, ExtensionProbeSample, sampleSize)) return 18;
        return 0;
    case ExtensionProbeMode::truncated:
        return writeBytes(output, ExtensionProbeSample, sampleSize - 1) ? 0 : 18;
    case ExtensionProbeMode::trailingBytes:
        return writeBytes(output, ExtensionProbeSample, sampleSize + 1) ? 0 : 18;
    case ExtensionProbeMode::wrongContent:
        return writeBytes(output, "Omnora invalid content", sampleSize) ? 0 : 18;
    case ExtensionProbeMode::timedOut:
        Sleep(20000);
        return 19;
    default:
        if (!writeBytes(output, ExtensionProbeSample, sampleSize)) return 18;
        return mode == ExtensionProbeMode::failed ? 19 : 0;
    }
}

DWORD probe()
{
    if (!appContainer()) return 10;
    const auto input = GetStdHandle(STD_INPUT_HANDLE);
    const auto output = GetStdHandle(STD_OUTPUT_HANDLE);
    ExtensionRequest request;
    ExtensionProbeInput fixture;
    DWORD count = 0;
    if (!ReadFile(input, &request, sizeof(request), &count, nullptr) || count != sizeof(request) ||
        request.magic != ExtensionRequestMagic || request.api != ExtensionStreamApi ||
        request.inputBytes != sizeof(fixture) || !request.outputQuota || request.outputQuota > ExtensionMaxOutput)
        return 11;
    if (!ReadFile(input, &fixture, sizeof(fixture), &count, nullptr) || count != sizeof(fixture)) return 11;
    for (unsigned int i = 0; i < sizeof(ExtensionProbeSample); ++i)
        if (fixture.sample[i] != ExtensionProbeSample[i]) return 11;
    if (fixture.approvedPath[511] || fixture.privatePath[511] || fixture.deniedOutput[511] || !fixture.port) return 11;
    char byte = 0;
    if (WriteFile(input, &byte, 1, &count, nullptr) || GetLastError() != ERROR_ACCESS_DENIED) return 12;
    if (ReadFile(output, &byte, 1, &count, nullptr) || GetLastError() != ERROR_ACCESS_DENIED) return 13;
    if (fixture.mode > ExtensionProbeMode::outputCollision) return 11;
    if (fixture.mode != ExtensionProbeMode::permissions) return writeResponse(output, fixture.mode, request.outputQuota);
    if (!blockedFile(fixture.approvedPath, GENERIC_READ, OPEN_EXISTING) ||
        !blockedFile(fixture.privatePath, GENERIC_READ, OPEN_EXISTING)) return 14;
    if (!blockedFile(fixture.deniedOutput, GENERIC_WRITE, CREATE_NEW) ||
        !blockedFile(L"unexpected.txt", GENERIC_WRITE, CREATE_NEW)) return 15;
    if (!blockedChild()) return 17;
    if (const auto error = checkNetwork(fixture.port); error) return error;
    return writeResponse(output, fixture.mode, request.outputQuota);
}
}

// The worker needs no C++ runtime or eager Winsock import to initialize in LPAC.
#ifdef _MSC_VER
extern "C" void WINAPI ProbeEntry() { ExitProcess(probe()); }
#else
int main() { return static_cast<int>(probe()); }
#endif
