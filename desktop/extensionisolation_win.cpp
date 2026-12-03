#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <windows.h>
#include <aclapi.h>
#include <objbase.h>
#include <userenv.h>
#include "extensionisolation_probe.h"

#include <array>
#include <cstdio>
#include <cwchar>
#include <string>
#include <string_view>
#include <vector>

namespace {
constexpr std::string_view Sample = ExtensionProbeSample;

struct Handle {
    HANDLE value = INVALID_HANDLE_VALUE;
    bool valid() const { return value && value != INVALID_HANDLE_VALUE; }
    ~Handle() { if (valid()) CloseHandle(value); }
};

struct Socket {
    SOCKET value = INVALID_SOCKET;
    ~Socket() { if (value != INVALID_SOCKET) closesocket(value); }
};

struct Network {
    WSADATA data{};
    const int error = WSAStartup(MAKEWORD(2, 2), &data);
    ~Network() { if (!error) WSACleanup(); }
};

int fail(const wchar_t *operation, DWORD error)
{
    std::fwprintf(stderr, L"Omnora extension isolation: %ls (0x%08lX)\n", operation, error);
    return 125;
}

struct Container {
    std::wstring name;
    PSID sid = nullptr;
    ~Container()
    {
        if (sid) {
            FreeSid(sid);
            const auto result = DeleteAppContainerProfile(name.c_str());
            if (FAILED(result)) std::fwprintf(stderr, L"Profile cleanup failed (0x%08lX)\n", static_cast<DWORD>(result));
        }
    }
};

struct Workspace {
    std::wstring root;
    std::wstring file(std::wstring_view name) const { return root + L"\\" + std::wstring(name); }
    ~Workspace()
    {
        if (root.empty()) return;
        for (const auto *name : {L"input.txt", L"private.txt", L"output.txt", L"unexpected.txt",
                                 L"runtime\\probe.exe", L"runtime\\unexpected.txt"})
            DeleteFileW(file(name).c_str());
        RemoveDirectoryW(file(L"runtime").c_str());
        RemoveDirectoryW(root.c_str());
    }
};

struct Attributes {
    LPPROC_THREAD_ATTRIBUTE_LIST list = nullptr;
    std::vector<unsigned char> buffer;
    bool initialize()
    {
        constexpr DWORD count = 5;
        SIZE_T bytes = 0;
        InitializeProcThreadAttributeList(nullptr, count, 0, &bytes);
        if (!bytes) return false;
        buffer.resize(bytes);
        auto *storage = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(buffer.data());
        if (!InitializeProcThreadAttributeList(storage, count, 0, &bytes)) return false;
        list = storage;
        return true;
    }
    template<typename T> bool add(DWORD_PTR attribute, T &value)
    {
        return UpdateProcThreadAttribute(list, 0, attribute, &value, sizeof(value), nullptr, nullptr);
    }
    ~Attributes() { if (list) DeleteProcThreadAttributeList(list); }
};

// Winsock's provider discovery requires the LPAC system-registry read capability.
// The probe receives no network capability or access to the user's file paths.
struct RegistryReadCapability {
    PSID *groups = nullptr;
    PSID *capabilities = nullptr;
    DWORD groupCount = 0;
    DWORD capabilityCount = 0;
    SID_AND_ATTRIBUTES enabled{};
    bool initialize()
    {
        using Derive = BOOL(WINAPI *)(LPCWSTR, PSID **, DWORD *, PSID **, DWORD *);
        const auto derive = reinterpret_cast<Derive>(
            GetProcAddress(GetModuleHandleW(L"KernelBase.dll"), "DeriveCapabilitySidsFromName"));
        if (!derive) { SetLastError(ERROR_PROC_NOT_FOUND); return false; }
        if (!derive(L"registryRead", &groups, &groupCount, &capabilities, &capabilityCount)) return false;
        if (capabilityCount != 1) { SetLastError(ERROR_INVALID_DATA); return false; }
        enabled = {capabilities[0], SE_GROUP_ENABLED};
        return true;
    }
    ~RegistryReadCapability()
    {
        for (DWORD i = 0; i < groupCount; ++i) LocalFree(groups[i]);
        for (DWORD i = 0; i < capabilityCount; ++i) LocalFree(capabilities[i]);
        LocalFree(groups);
        LocalFree(capabilities);
    }
};

DWORD grantRuntime(std::wstring directory, PSID sid)
{
    PACL original = nullptr, changed = nullptr;
    PSECURITY_DESCRIPTOR descriptor = nullptr;
    auto error = GetNamedSecurityInfoW(directory.c_str(), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
                                        nullptr, nullptr, &original, nullptr, &descriptor);
    if (error != ERROR_SUCCESS) return error;
    EXPLICIT_ACCESSW entry{};
    entry.grfAccessPermissions = FILE_GENERIC_READ | FILE_GENERIC_EXECUTE;
    entry.grfAccessMode = GRANT_ACCESS;
    entry.grfInheritance = SUB_CONTAINERS_AND_OBJECTS_INHERIT;
    BuildTrusteeWithSidW(&entry.Trustee, sid);
    error = SetEntriesInAclW(1, &entry, original, &changed);
    if (error == ERROR_SUCCESS)
        error = SetNamedSecurityInfoW(directory.data(), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
                                      nullptr, nullptr, changed, nullptr);
    LocalFree(changed);
    LocalFree(descriptor);
    return error;
}

bool containerToken(HANDLE process, PSID package, PSID capability)
{
    Handle token;
    DWORD active = 0, bytes = 0;
    if (!OpenProcessToken(process, TOKEN_QUERY, &token.value) ||
        !GetTokenInformation(token.value, TokenIsAppContainer, &active, sizeof(active), &bytes) || !active)
        return false;
    GetTokenInformation(token.value, TokenAppContainerSid, nullptr, 0, &bytes);
    if (!bytes) return false;
    std::vector<unsigned char> info(bytes);
    if (!GetTokenInformation(token.value, TokenAppContainerSid, info.data(), bytes, &bytes)) return false;
    const auto *data = reinterpret_cast<const TOKEN_APPCONTAINER_INFORMATION *>(info.data());
    if (!data->TokenAppContainer || !EqualSid(data->TokenAppContainer, package)) return false;
    bytes = 0;
    GetTokenInformation(token.value, TokenCapabilities, nullptr, 0, &bytes);
    if (!bytes) return false;
    info.resize(bytes);
    if (!GetTokenInformation(token.value, TokenCapabilities, info.data(), bytes, &bytes)) return false;
    const auto *grants = reinterpret_cast<const TOKEN_GROUPS *>(info.data());
    return grants->GroupCount == 1 && EqualSid(grants->Groups[0].Sid, capability);
}

bool writeFixture(const std::wstring &path, const void *content, DWORD size)
{
    Handle file{CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr)};
    DWORD bytes = 0;
    return file.valid() && WriteFile(file.value, content, size, &bytes, nullptr) && bytes == size;
}

std::wstring isolatedEnvironment()
{
    wchar_t windows[MAX_PATH]{};
    const auto length = GetWindowsDirectoryW(windows, MAX_PATH);
    if (!length || length >= MAX_PATH) return {};
    const auto required = GetEnvironmentVariableW(L"LOCALAPPDATA", nullptr, 0);
    if (!required || required > 32768) return {};
    std::wstring local(required, L'\0');
    const auto received = GetEnvironmentVariableW(L"LOCALAPPDATA", local.data(), required);
    if (!received || received >= required) return {};
    local.resize(received);
    std::wstring result = L"LOCALAPPDATA=" + local;
    result.push_back(L'\0');
    result += L"SystemRoot=" + std::wstring(windows);
    result.push_back(L'\0');
    return result;
}

int runProbe()
{
    wchar_t location[MAX_PATH]{};
    const auto length = GetTempPathW(MAX_PATH, location);
    if (!length || length >= MAX_PATH) return fail(L"read temporary path", GetLastError());
    GUID guid{};
    if (const auto error = CoCreateGuid(&guid); FAILED(error)) return fail(L"create profile identifier", error);
    wchar_t guidText[39]{};
    StringFromGUID2(guid, guidText, 39);
    const std::wstring key(guidText + 1, 36);
    const std::wstring root = std::wstring(location) + L"omnora-extension-" + key;
    if (!CreateDirectoryW(root.c_str(), nullptr)) return fail(L"create probe workspace", GetLastError());
    Workspace workspace{root};
    const auto runtime = workspace.file(L"runtime");
    if (!CreateDirectoryW(runtime.c_str(), nullptr)) return fail(L"create runtime directory", GetLastError());
    const auto program = workspace.file(L"runtime\\probe.exe");
    std::vector<wchar_t> self(32768);
    const DWORD selfLength = GetModuleFileNameW(nullptr, self.data(), static_cast<DWORD>(self.size()));
    if (!selfLength || selfLength == self.size()) return fail(L"locate the probe runtime", GetLastError());
    const std::wstring executable(self.data(), selfLength);
    const auto bundled = executable.substr(0, executable.find_last_of(L'\\') + 1) + L"OmnoraExtensionProbe.exe";
    if (!CopyFileW(bundled.c_str(), program.c_str(), TRUE))
        return fail(L"stage probe runtime", GetLastError());
    const auto inputPath = workspace.file(L"input.txt");
    const auto privatePath = workspace.file(L"private.txt");
    const auto outputPath = workspace.file(L"output.txt");
    const auto deniedPath = workspace.file(L"unexpected.txt");

    Network network;
    if (network.error) return fail(L"start loopback control", network.error);
    Socket listener{socket(AF_INET, SOCK_STREAM, IPPROTO_TCP)}, control{socket(AF_INET, SOCK_STREAM, IPPROTO_TCP)};
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int addressSize = sizeof(address);
    if (listener.value == INVALID_SOCKET || control.value == INVALID_SOCKET ||
        bind(listener.value, reinterpret_cast<sockaddr *>(&address), addressSize) || listen(listener.value, 2) ||
        getsockname(listener.value, reinterpret_cast<sockaddr *>(&address), &addressSize) ||
        connect(control.value, reinterpret_cast<sockaddr *>(&address), addressSize))
        return fail(L"verify loopback listener outside the container", WSAGetLastError());
    Socket accepted{accept(listener.value, nullptr, nullptr)};
    if (accepted.value == INVALID_SOCKET) return fail(L"accept loopback control", WSAGetLastError());

    ExtensionProbeInput fixture{};
    if (inputPath.size() >= std::size(fixture.approvedPath) || privatePath.size() >= std::size(fixture.privatePath) ||
        deniedPath.size() >= std::size(fixture.deniedOutput))
        return fail(L"fixture path length", ERROR_FILENAME_EXCED_RANGE);
    inputPath.copy(fixture.approvedPath, inputPath.size());
    privatePath.copy(fixture.privatePath, privatePath.size());
    deniedPath.copy(fixture.deniedOutput, deniedPath.size());
    fixture.port = ntohs(address.sin_port);
    Sample.copy(fixture.sample, Sample.size());
    if (!writeFixture(inputPath, &fixture, sizeof(fixture)) || !writeFixture(privatePath, Sample.data(), Sample.size()))
        return fail(L"write probe fixtures", GetLastError());

    Container container{L"Omnora.Extension." + key};
    if (const auto error = CreateAppContainerProfile(container.name.c_str(), L"Omnora Extension Probe",
                                                      L"Disposable extension permission probe", nullptr, 0, &container.sid);
        FAILED(error)) return fail(L"create AppContainer profile", error);
    if (const auto error = grantRuntime(runtime, container.sid); error != ERROR_SUCCESS)
        return fail(L"grant execute access to the staged runtime", error);

    SECURITY_ATTRIBUTES inherit{sizeof(inherit), nullptr, TRUE};
    Handle input{CreateFileW(inputPath.c_str(), GENERIC_READ, FILE_SHARE_READ, &inherit, OPEN_EXISTING, 0, nullptr)};
    Handle output{CreateFileW(outputPath.c_str(), FILE_APPEND_DATA | SYNCHRONIZE, FILE_SHARE_READ,
                              &inherit, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr)};
    Handle diagnostics{CreateFileW(L"NUL", GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                   &inherit, OPEN_EXISTING, 0, nullptr)};
    if (!input.valid() || !output.valid() || !diagnostics.valid()) return fail(L"open explicit handles", GetLastError());

    Handle job{CreateJobObjectW(nullptr, nullptr)};
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags =
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_ACTIVE_PROCESS | JOB_OBJECT_LIMIT_PROCESS_MEMORY;
    limits.BasicLimitInformation.ActiveProcessLimit = 1;
    limits.ProcessMemoryLimit = 256ULL * 1024 * 1024;
    if (!job.valid() || !SetInformationJobObject(job.value, JobObjectExtendedLimitInformation, &limits, sizeof(limits)))
        return fail(L"apply process, memory and cleanup limits", GetLastError());
    SECURITY_CAPABILITIES capabilities{};
    capabilities.AppContainerSid = container.sid;
    RegistryReadCapability registry;
    if (!registry.initialize()) return fail(L"derive the system registry read capability", GetLastError());
    capabilities.Capabilities = &registry.enabled;
    capabilities.CapabilityCount = 1;
    DWORD packages = PROCESS_CREATION_ALL_APPLICATION_PACKAGES_OPT_OUT;
    DWORD children = PROCESS_CREATION_CHILD_PROCESS_RESTRICTED;
    HANDLE streams[]{input.value, output.value, diagnostics.value};
    Attributes attributes;
    if (!attributes.initialize() ||
        !attributes.add(PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES, capabilities) ||
        !attributes.add(PROC_THREAD_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY, packages) ||
        !attributes.add(PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY, children) ||
        !attributes.add(PROC_THREAD_ATTRIBUTE_HANDLE_LIST, streams) ||
        !attributes.add(PROC_THREAD_ATTRIBUTE_JOB_LIST, job.value))
        return fail(L"configure LPAC startup attributes", GetLastError());

    auto environment = isolatedEnvironment();
    if (environment.empty()) return fail(L"create the allowlisted environment", GetLastError());
    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = input.value;
    startup.StartupInfo.hStdOutput = output.value;
    startup.StartupInfo.hStdError = diagnostics.value;
    startup.lpAttributeList = attributes.list;
    PROCESS_INFORMATION child{};
    if (!CreateProcessW(program.c_str(), nullptr, nullptr, nullptr, TRUE,
                        EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT,
                        environment.data(), runtime.c_str(), &startup.StartupInfo, &child))
        return fail(L"launch restricted extension probe", GetLastError());
    Handle process{child.hProcess}, thread{child.hThread};
    DWORD pidStatus = 0;
    BOOL inJob = FALSE;
    if (!containerToken(process.value, container.sid, registry.enabled.Sid) ||
        !IsProcessInJob(process.value, job.value, &inJob) || !inJob ||
        ResumeThread(thread.value) == static_cast<DWORD>(-1)) {
        TerminateJobObject(job.value, 125);
        WaitForSingleObject(process.value, 5000);
        return fail(L"verify isolated token and job before execution", ERROR_ACCESS_DENIED);
    }
    if (WaitForSingleObject(process.value, 15000) != WAIT_OBJECT_0 || !GetExitCodeProcess(process.value, &pidStatus)) {
        TerminateJobObject(job.value, 125);
        WaitForSingleObject(process.value, 5000);
        return fail(L"wait for restricted extension probe", ERROR_TIMEOUT);
    }
    if (pidStatus) return fail(L"isolated worker check", pidStatus);

    Handle result{CreateFileW(outputPath.c_str(), GENERIC_READ, FILE_SHARE_WRITE | FILE_SHARE_READ, nullptr,
                              OPEN_EXISTING, 0, nullptr)};
    std::array<char, 64> bytes{};
    DWORD count = 0;
    if (!result.valid() || !ReadFile(result.value, bytes.data(), static_cast<DWORD>(bytes.size()), &count, nullptr) ||
        std::string_view(bytes.data(), count) != Sample)
        return fail(L"verify authorized output", ERROR_INVALID_DATA);
    std::puts("LPAC probe passed: read/append handles, denied file paths, denied loopback and denied child process.");
    return 0;
}
}

int wmain(int argc, wchar_t **argv)
{
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX);
    if (argc == 2 && std::wstring_view(argv[1]) == L"--verify") return runProbe();
    return fail(L"expected --verify", ERROR_INVALID_PARAMETER);
}
