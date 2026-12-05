#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <windows.h>
#include <aclapi.h>
#include <objbase.h>
#include <sddl.h>
#include <userenv.h>
#include "extensionisolation_probe.h"

#include <algorithm>
#include <array>
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <string>
#include <string_view>
#include <vector>

namespace {
constexpr std::string_view Sample = ExtensionProbeSample;
constexpr std::string_view PriorArtifact = "Existing artifact";
constexpr DWORD MaxProgram = 16 * 1024 * 1024;

struct Handle {
    HANDLE value = INVALID_HANDLE_VALUE;
    bool valid() const { return value && value != INVALID_HANDLE_VALUE; }
    void close()
    {
        if (valid()) CloseHandle(value);
        value = INVALID_HANDLE_VALUE;
    }
    ~Handle() { close(); }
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
    std::wstring key;
    std::wstring file(std::wstring_view name) const { return root + L"\\" + std::wstring(name); }
    ~Workspace()
    {
        if (root.empty()) return;
        for (const auto *name : {L"request.bin", L"private.txt", L"output.pending", L"output.txt", L"unexpected.txt",
                                 L"runtime\\plugin.exe", L"runtime\\unexpected.txt"})
            DeleteFileW(file(name).c_str());
        RemoveDirectoryW(file(L"runtime").c_str());
        RemoveDirectoryW(root.c_str());
    }
};

DWORD createWorkspace(Workspace &workspace)
{
    wchar_t location[MAX_PATH]{};
    const auto length = GetTempPathW(MAX_PATH, location);
    if (!length) return GetLastError();
    if (length >= MAX_PATH) return ERROR_FILENAME_EXCED_RANGE;
    GUID guid{};
    if (const auto error = CoCreateGuid(&guid); FAILED(error)) return error;
    wchar_t text[39]{};
    if (!StringFromGUID2(guid, text, 39)) return ERROR_INVALID_DATA;
    workspace.key.assign(text + 1, 36);
    const auto root = std::wstring(location) + L"omnora-extension-" + workspace.key;
    if (!CreateDirectoryW(root.c_str(), nullptr)) return GetLastError();
    workspace.root = root;
    return ERROR_SUCCESS;
}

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

bool aclMatches(HANDLE impersonation, const wchar_t *sddl, bool expected)
{
    PSECURITY_DESCRIPTOR descriptor = nullptr;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, SDDL_REVISION_1, &descriptor, nullptr)) return false;
    GENERIC_MAPPING mapping{FILE_GENERIC_READ, FILE_GENERIC_WRITE, FILE_GENERIC_EXECUTE, FILE_ALL_ACCESS};
    PRIVILEGE_SET privileges{};
    DWORD count = sizeof(privileges), granted = 0;
    BOOL allowed = FALSE;
    const BOOL checked = AccessCheck(descriptor, impersonation, FILE_READ_DATA, &mapping, &privileges, &count, &granted, &allowed);
    LocalFree(descriptor);
    return checked && (allowed != FALSE) == expected;
}

bool optsOutOfAllPackages(HANDLE token, PSID package)
{
    Handle impersonation;
    if (!DuplicateToken(token, SecurityIdentification, &impersonation.value)) return false;
    PWSTR packageSid = nullptr;
    if (!ConvertSidToStringSidW(package, &packageSid)) return false;
    const auto allowPackage = std::wstring(L"O:SYG:SYD:(A;;0x1;;;WD)(A;;0x1;;;") + packageSid + L")";
    LocalFree(packageSid);
    // Require the explicit package grant to work and the all-packages grant to be ignored.
    return aclMatches(impersonation.value, allowPackage.c_str(), true) &&
        aclMatches(impersonation.value, L"O:SYG:SYD:(A;;0x1;;;WD)(A;;0x1;;;AC)", false);
}

bool containerToken(HANDLE process, PSID package, PSID capability)
{
    Handle token;
    DWORD active = 0, bytes = 0;
    if (!OpenProcessToken(process, TOKEN_QUERY | TOKEN_DUPLICATE, &token.value) ||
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
    return grants->GroupCount == 1 && EqualSid(grants->Groups[0].Sid, capability) && optsOutOfAllPackages(token.value, package);
}

bool writeFixture(const std::wstring &path, const void *content, DWORD size)
{
    Handle file{CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr)};
    DWORD bytes = 0;
    return file.valid() && WriteFile(file.value, content, size, &bytes, nullptr) && bytes == size && FlushFileBuffers(file.value);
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

enum class Outcome {
    success, unsupportedApi, quotaExceeded, invalidResponse, invalidArtifact, workerFailed, timeout, outputExists,
    streamError, cancelled,
};

bool cancelRequested(const wchar_t *marker)
{
    return marker && GetFileAttributesW(marker) != INVALID_FILE_ATTRIBUTES;
}

Outcome readResponse(HANDLE pipe, HANDLE process, DWORD quota, DWORD timeout, std::vector<char> &bytes,
                     const wchar_t *marker)
{
    if (!quota || quota > ExtensionMaxOutput) return Outcome::quotaExceeded;
    const auto started = GetTickCount64();
    const auto limit = sizeof(ExtensionResponse) + quota;
    bytes.reserve(limit);
    ExtensionResponse header{};
    bool receivedHeader = false;
    bool closed = false;
    while (GetTickCount64() - started < timeout) {
        if (cancelRequested(marker)) return Outcome::cancelled;
        DWORD available = 0;
        if (!closed && !PeekNamedPipe(pipe, nullptr, 0, nullptr, &available, nullptr)) {
            if (GetLastError() != ERROR_BROKEN_PIPE) return Outcome::streamError;
            closed = true;
        }
        if (available) {
            if (available > limit - bytes.size()) return Outcome::quotaExceeded;
            std::array<char, 4096> chunk;
            DWORD count = 0;
            if (!ReadFile(pipe, chunk.data(), std::min<DWORD>(available, chunk.size()), &count, nullptr) || !count)
                return Outcome::streamError;
            bytes.insert(bytes.end(), chunk.data(), chunk.data() + count);
            if (!receivedHeader && bytes.size() >= sizeof(header)) {
                std::memcpy(&header, bytes.data(), sizeof(header));
                if (header.magic != ExtensionResponseMagic || header.reserved || !header.artifactBytes)
                    return Outcome::invalidResponse;
                if (header.api != ExtensionStreamApi) return Outcome::unsupportedApi;
                if (header.artifactBytes > quota) return Outcome::quotaExceeded;
                receivedHeader = true;
            }
            continue;
        }
        const auto state = WaitForSingleObject(process, 5);
        if (state == WAIT_FAILED) return Outcome::streamError;
        if (closed && state == WAIT_OBJECT_0) {
            DWORD exitCode = 0;
            if (!GetExitCodeProcess(process, &exitCode)) return Outcome::streamError;
            if (exitCode) {
                std::fwprintf(stderr, L"Isolated worker exit: %lu\n", exitCode);
                return Outcome::workerFailed;
            }
            if (!receivedHeader || bytes.size() != sizeof(header) + header.artifactBytes)
                return Outcome::invalidResponse;
            return Outcome::success;
        }
    }
    return Outcome::timeout;
}

int runIsolated(const Workspace &workspace, DWORD quota, DWORD deadline,
                Outcome &outcome, std::vector<char> &bytes, const wchar_t *marker = nullptr)
{
    const auto runtime = workspace.file(L"runtime");
    const auto program = workspace.file(L"runtime\\plugin.exe");
    const auto inputPath = workspace.file(L"request.bin");
    Container container{L"Omnora.Extension." + workspace.key};
    if (const auto error = CreateAppContainerProfile(container.name.c_str(), L"Omnora Extension",
                                                      L"Disposable restricted plugin process", nullptr, 0, &container.sid);
        FAILED(error)) return fail(L"create AppContainer profile", error);
    if (const auto error = grantRuntime(runtime, container.sid); error != ERROR_SUCCESS)
        return fail(L"grant execute access to the staged runtime", error);

    SECURITY_ATTRIBUTES inherit{sizeof(inherit), nullptr, TRUE};
    Handle input{CreateFileW(inputPath.c_str(), GENERIC_READ, FILE_SHARE_READ, &inherit, OPEN_EXISTING, 0, nullptr)};
    Handle reader, output;
    if (!CreatePipe(&reader.value, &output.value, nullptr, 4096) ||
        !SetHandleInformation(output.value, HANDLE_FLAG_INHERIT, HANDLE_FLAG_INHERIT))
        return fail(L"create restricted result pipe", GetLastError());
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
        return fail(L"launch restricted extension", GetLastError());
    Handle process{child.hProcess}, thread{child.hThread};
    output.close();
    BOOL inJob = FALSE;
    if (!containerToken(process.value, container.sid, registry.enabled.Sid) ||
        !IsProcessInJob(process.value, job.value, &inJob) || !inJob ||
        ResumeThread(thread.value) == static_cast<DWORD>(-1)) {
        TerminateJobObject(job.value, 125);
        WaitForSingleObject(process.value, 5000);
        return fail(L"verify LPAC token and job before execution", ERROR_ACCESS_DENIED);
    }
    outcome = readResponse(reader.value, process.value, quota, deadline, bytes, marker);
    if (outcome != Outcome::success) {
        if (WaitForSingleObject(process.value, 0) != WAIT_OBJECT_0 &&
            (!TerminateJobObject(job.value, 125) || WaitForSingleObject(process.value, 5000) != WAIT_OBJECT_0))
            return fail(L"stop failed isolated worker", GetLastError());
    }
    return 0;
}

int runCase(const Workspace &workspace, ExtensionProbeMode mode, Outcome &outcome)
{
    const auto runtime = workspace.file(L"runtime");
    if (!CreateDirectoryW(runtime.c_str(), nullptr)) return fail(L"create runtime directory", GetLastError());
    const auto program = workspace.file(L"runtime\\plugin.exe");
    std::vector<wchar_t> self(32768);
    const DWORD selfLength = GetModuleFileNameW(nullptr, self.data(), static_cast<DWORD>(self.size()));
    if (!selfLength || selfLength == self.size()) return fail(L"locate the probe runtime", GetLastError());
    const std::wstring executable(self.data(), selfLength);
    const auto bundled = executable.substr(0, executable.find_last_of(L'\\') + 1) + L"OmnoraExtensionProbe.exe";
    if (!CopyFileW(bundled.c_str(), program.c_str(), TRUE))
        return fail(L"stage probe runtime", GetLastError());
    const auto inputPath = workspace.file(L"request.bin");
    const auto privatePath = workspace.file(L"private.txt");
    const auto outputPath = workspace.file(L"output.txt");
    const auto deniedPath = workspace.file(L"unexpected.txt");
    if (mode == ExtensionProbeMode::outputCollision &&
        !writeFixture(outputPath, PriorArtifact.data(), static_cast<DWORD>(PriorArtifact.size())))
        return fail(L"prepare existing artifact", GetLastError());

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

    struct RequestFixture {
        ExtensionRequest header;
        ExtensionProbeInput payload;
    } request{{ExtensionRequestMagic, ExtensionStreamApi, sizeof(ExtensionProbeInput), ExtensionProbeQuota}, {}};
    static_assert(sizeof(RequestFixture) == sizeof(ExtensionRequest) + sizeof(ExtensionProbeInput));
    auto &fixture = request.payload;
    fixture.mode = mode;
    if (inputPath.size() >= std::size(fixture.approvedPath) || privatePath.size() >= std::size(fixture.privatePath) ||
        deniedPath.size() >= std::size(fixture.deniedOutput))
        return fail(L"fixture path length", ERROR_FILENAME_EXCED_RANGE);
    inputPath.copy(fixture.approvedPath, inputPath.size());
    privatePath.copy(fixture.privatePath, privatePath.size());
    deniedPath.copy(fixture.deniedOutput, deniedPath.size());
    fixture.port = ntohs(address.sin_port);
    Sample.copy(fixture.sample, Sample.size());
    if (!writeFixture(inputPath, &request, sizeof(request)) || !writeFixture(privatePath, Sample.data(), Sample.size()))
        return fail(L"write probe fixtures", GetLastError());

    std::vector<char> bytes;
    const DWORD deadline = mode == ExtensionProbeMode::timedOut ? 1500 : 15000;
    if (const auto error = runIsolated(workspace, ExtensionProbeQuota, deadline, outcome, bytes); error)
        return error;
    if (outcome == Outcome::timeout && bytes.empty())
        return fail(L"worker timed out before sending a response header", ERROR_TIMEOUT);
    if (outcome != Outcome::success) return 0;

    const auto artifact = std::string_view(bytes.data() + sizeof(ExtensionResponse), bytes.size() - sizeof(ExtensionResponse));
    if (artifact != Sample) {
        outcome = Outcome::invalidArtifact;
        return 0;
    }
    const auto pending = workspace.file(L"output.pending");
    if (!writeFixture(pending, artifact.data(), static_cast<DWORD>(artifact.size())))
        return fail(L"stage validated artifact", GetLastError());
    if (!MoveFileExW(pending.c_str(), outputPath.c_str(), MOVEFILE_WRITE_THROUGH)) {
        const auto error = GetLastError();
        if (error != ERROR_ALREADY_EXISTS && error != ERROR_FILE_EXISTS) return fail(L"commit validated artifact", error);
        if (!DeleteFileW(pending.c_str())) return fail(L"remove uncommitted artifact", GetLastError());
        outcome = Outcome::outputExists;
    }
    return 0;
}

bool matchesArtifact(const std::wstring &path, std::string_view expected)
{
    Handle result{CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr)};
    std::array<char, sizeof(ExtensionProbeSample)> committed;
    DWORD count = 0;
    return result.valid() && ReadFile(result.value, committed.data(), static_cast<DWORD>(committed.size()), &count, nullptr) &&
        std::string_view(committed.data(), count) == expected;
}

bool absent(const std::wstring &path)
{
    return GetFileAttributesW(path.c_str()) == INVALID_FILE_ATTRIBUTES && GetLastError() == ERROR_FILE_NOT_FOUND;
}

int runProbe()
{
    struct TestCase {
        ExtensionProbeMode mode;
        Outcome expected;
        const char *label;
    };
    constexpr TestCase cases[]{
        {ExtensionProbeMode::permissions, Outcome::success, "permission isolation and verified commit"},
        {ExtensionProbeMode::wrongApi, Outcome::unsupportedApi, "unsupported protocol version"},
        {ExtensionProbeMode::declaredOverrun, Outcome::quotaExceeded, "declared quota overrun"},
        {ExtensionProbeMode::streamedOverrun, Outcome::quotaExceeded, "streamed quota overrun"},
        {ExtensionProbeMode::truncated, Outcome::invalidResponse, "truncated response"},
        {ExtensionProbeMode::trailingBytes, Outcome::invalidResponse, "trailing response bytes"},
        {ExtensionProbeMode::wrongContent, Outcome::invalidArtifact, "invalid artifact content"},
        {ExtensionProbeMode::failed, Outcome::workerFailed, "nonzero worker exit after a complete response"},
        {ExtensionProbeMode::timedOut, Outcome::timeout, "partial response followed by timeout"},
        {ExtensionProbeMode::outputCollision, Outcome::outputExists, "existing artifact preserved and staging removed"},
    };
    for (const auto &test : cases) {
        std::wstring root;
        {
            Workspace workspace;
            if (const auto error = createWorkspace(workspace); error) return fail(L"create probe workspace", error);
            root = workspace.root;
            Outcome outcome = Outcome::streamError;
            if (const auto error = runCase(workspace, test.mode, outcome); error) return error;
            const auto output = workspace.file(L"output.txt");
            bool outputVerified = absent(output);
            if (test.expected == Outcome::success) outputVerified = matchesArtifact(output, Sample);
            if (test.expected == Outcome::outputExists) outputVerified = matchesArtifact(output, PriorArtifact);
            if (outcome != test.expected || !absent(workspace.file(L"output.pending")) || !outputVerified) {
                std::fwprintf(stderr, L"Unexpected outcome (%d) for %hs\n", static_cast<int>(outcome), test.label);
                return fail(L"verify isolation protocol outcome", ERROR_INVALID_DATA);
            }
        }
        if (!absent(root)) return fail(L"remove isolated workspace", GetLastError());
        std::printf("LPAC protocol passed: %s.\n", test.label);
    }
    return 0;
}

bool readExact(HANDLE input, void *data, DWORD size)
{
    auto *next = static_cast<char *>(data);
    while (size) {
        DWORD count = 0;
        if (!ReadFile(input, next, size, &count, nullptr) || !count) return false;
        next += count;
        size -= count;
    }
    return true;
}

int runPlugin(const wchar_t *marker)
{
    const auto input = GetStdHandle(STD_INPUT_HANDLE);
    const auto output = GetStdHandle(STD_OUTPUT_HANDLE);
    if (GetFileType(input) != FILE_TYPE_PIPE || GetFileType(output) != FILE_TYPE_PIPE)
        return fail(L"expected host input and output pipes", ERROR_INVALID_HANDLE);
    struct LaunchHeader {
        char magic[4];
        std::uint32_t api;
        std::uint32_t programBytes;
        std::uint32_t inputBytes;
    } launch;
    static_assert(sizeof(LaunchHeader) == 16);
    if (!readExact(input, &launch, sizeof(launch)) || std::string_view(launch.magic, 4) != "OMXB" ||
        launch.api != ExtensionStreamApi || !launch.programBytes || launch.programBytes > MaxProgram ||
        !launch.inputBytes || launch.inputBytes > ExtensionMaxInput)
        return fail(L"invalid host launch frame", ERROR_INVALID_DATA);

    std::vector<char> program(launch.programBytes);
    std::vector<char> request(sizeof(ExtensionRequest) + launch.inputBytes);
    const ExtensionRequest header{ExtensionRequestMagic, ExtensionStreamApi, launch.inputBytes, ExtensionMaxOutput};
    std::memcpy(request.data(), &header, sizeof(header));
    if (!readExact(input, program.data(), launch.programBytes) ||
        !readExact(input, request.data() + sizeof(header), launch.inputBytes))
        return fail(L"truncated host launch frame", ERROR_INVALID_DATA);
    char extra;
    DWORD count = 0;
    if (ReadFile(input, &extra, 1, &count, nullptr) ? count != 0 : GetLastError() != ERROR_BROKEN_PIPE)
        return fail(L"extra data after host launch frame", ERROR_INVALID_DATA);
    if (cancelRequested(marker)) return 2;

    std::vector<char> bytes;
    std::wstring root;
    Outcome outcome = Outcome::streamError;
    {
        Workspace workspace;
        if (const auto error = createWorkspace(workspace); error) return fail(L"create plugin workspace", error);
        root = workspace.root;
        if (!CreateDirectoryW(workspace.file(L"runtime").c_str(), nullptr) ||
            !writeFixture(workspace.file(L"runtime\\plugin.exe"), program.data(), launch.programBytes) ||
            !writeFixture(workspace.file(L"request.bin"), request.data(), static_cast<DWORD>(request.size())))
            return fail(L"stage verified plugin bytes and request", GetLastError());
        if (const auto error = runIsolated(workspace, ExtensionMaxOutput, 15000, outcome, bytes, marker); error) return error;
    }
    if (!absent(root)) return fail(L"remove plugin workspace", GetLastError());
    if (outcome == Outcome::cancelled) return 2;
    if (outcome != Outcome::success) {
        std::fwprintf(stderr, L"Invalid isolated result (%d)\n", static_cast<int>(outcome));
        return fail(L"isolated plugin did not produce a valid artifact",
                    outcome == Outcome::timeout ? ERROR_TIMEOUT : ERROR_INVALID_DATA);
    }
    const auto artifactSize = static_cast<DWORD>(bytes.size() - sizeof(ExtensionResponse));
    if (!WriteFile(output, bytes.data() + sizeof(ExtensionResponse), artifactSize, &count, nullptr) || count != artifactSize)
        return fail(L"return the validated artifact to the host", GetLastError());
    return 0;
}
}

int wmain(int argc, wchar_t **argv)
{
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX);
    if (argc == 2 && std::wstring_view(argv[1]) == L"--verify") return runProbe();
    if (argc == 2 && std::wstring_view(argv[1]) == L"--run") return runPlugin(nullptr);
    if (argc == 4 && std::wstring_view(argv[1]) == L"--run" && std::wstring_view(argv[2]) == L"--cancel")
        return runPlugin(argv[3]);
    return fail(L"expected --verify or --run", ERROR_INVALID_PARAMETER);
}
