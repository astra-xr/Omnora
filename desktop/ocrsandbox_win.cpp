#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <windows.h>
#include <tlhelp32.h>
#include <aclapi.h>
#include <userenv.h>
#include <objbase.h>
#include <cstdio>
#include <cstdlib>
#include <cwchar>
#include <string>
#include <vector>

namespace {

struct Handle {
    HANDLE value = nullptr;
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
};

// Do not leave the broker and its isolated engine alive if a CLI worker
// disappears. Retain a wait-only reference to the launching process.
bool observeParent(Handle &owner)
{
    HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snapshot == INVALID_HANDLE_VALUE)
        return false;
    Handle list{snapshot};
    PROCESSENTRY32W entry{};
    entry.dwSize = sizeof(entry);
    const auto self = GetCurrentProcessId();
    for (BOOL more = Process32FirstW(snapshot, &entry); more; more = Process32NextW(snapshot, &entry)) {
        if (entry.th32ProcessID != self)
            continue;
        owner.value = OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, FALSE, entry.th32ParentProcessID);
        FILETIME parentStart{}, selfStart{}, end{}, kernel{}, user{};
        return owner.value && GetProcessTimes(owner.value, &parentStart, &end, &kernel, &user)
            && GetProcessTimes(GetCurrentProcess(), &selfStart, &end, &kernel, &user)
            && CompareFileTime(&parentStart, &selfStart) <= 0
            && WaitForSingleObject(owner.value, 0) == WAIT_TIMEOUT;
    }
    return false;
}

int fail(const wchar_t *operation, unsigned long error)
{
    std::fwprintf(stderr, L"Omnora engine sandbox: %ls (0x%08lX)\n", operation, error);
    return 125;
}

struct Container {
    wchar_t name[64]{};
    PSID sid = nullptr;

    HRESULT initialize()
    {
        GUID id;
        const HRESULT result = CoCreateGuid(&id);
        if (FAILED(result))
            return result;
        wchar_t text[39]{};
        StringFromGUID2(id, text, 39);
        std::swprintf(name, 64, L"Omnora.OCR.%.*ls", 36, text + 1);
        return CreateAppContainerProfile(name, L"Omnora OCR", L"Isolated OCR engine", nullptr, 0, &sid);
    }

    ~Container()
    {
        if (sid) {
            FreeSid(sid);
            DeleteAppContainerProfile(name);
        }
    }
};

DWORD grantAccess(std::wstring &directory, PSID sid, DWORD permissions)
{
    const DWORD attrs = GetFileAttributesW(directory.c_str());
    if (attrs == INVALID_FILE_ATTRIBUTES || !(attrs & FILE_ATTRIBUTE_DIRECTORY)
        || (attrs & FILE_ATTRIBUTE_REPARSE_POINT))
        return ERROR_INVALID_PARAMETER;
    PACL original = nullptr;
    PSECURITY_DESCRIPTOR descriptor = nullptr;
    DWORD error = GetNamedSecurityInfoW(directory.c_str(), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
                                        nullptr, nullptr, &original, nullptr, &descriptor);
    if (error != ERROR_SUCCESS)
        return error;

    EXPLICIT_ACCESSW entry{};
    entry.grfAccessPermissions = permissions;
    entry.grfAccessMode = GRANT_ACCESS;
    entry.grfInheritance = SUB_CONTAINERS_AND_OBJECTS_INHERIT;
    BuildTrusteeWithSidW(&entry.Trustee, sid);
    PACL updated = nullptr;
    error = SetEntriesInAclW(1, &entry, original, &updated);
    if (error == ERROR_SUCCESS)
        error = SetNamedSecurityInfoW(directory.data(), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
                                      nullptr, nullptr, updated, nullptr);
    LocalFree(updated);
    LocalFree(descriptor);
    return error;
}

// Serialize the worker's argument array for CreateProcessW, including media
// metadata with embedded quotes and trailing backslashes. No command shell.
std::wstring commandLine(const std::wstring &program, int argc, wchar_t **argv)
{
    std::wstring command = L"\"" + program + L"\"";
    for (int index = 1; index < argc; ++index) {
        command += L" \"";
        size_t slashes = 0;
        for (const wchar_t ch : std::wstring(argv[index])) {
            if (ch == L'\\') {
                ++slashes;
                continue;
            }
            command.append(ch == L'"' ? slashes * 2 + 1 : slashes, L'\\');
            slashes = 0;
            command.push_back(ch);
        }
        command.append(slashes * 2, L'\\');
        command.push_back(L'"');
    }
    return command;
}

int probe(const wchar_t *marker, const wchar_t *port, bool media)
{
    Handle token;
    DWORD container = 0, size = 0;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token.value)
        || !GetTokenInformation(token.value, TokenIsAppContainer, &container, sizeof(container), &size)
        || !container)
        return 1;

    Handle outside{CreateFileW(marker, GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr)};
    if (outside.value != INVALID_HANDLE_VALUE || GetLastError() != ERROR_ACCESS_DENIED)
        return 2;

    Handle local{CreateFileW(L"probe-write.txt", GENERIC_WRITE, 0, nullptr, CREATE_NEW, 0, nullptr)};
    if (local.value != INVALID_HANDLE_VALUE || GetLastError() != ERROR_ACCESS_DENIED)
        return 3;
    if (media) {
        Handle output{CreateFileW(L"out\\result.txt", GENERIC_WRITE, 0, nullptr, CREATE_NEW, 0, nullptr)};
        if (output.value == INVALID_HANDLE_VALUE)
            return 7;
    }
    std::puts("OCR token, private file denial and read-only access verified.");
    std::fflush(stdout);

    WSADATA data{};
    if (WSAStartup(MAKEWORD(2, 2), &data))
        return 4;
    const SOCKET connection = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (connection == INVALID_SOCKET)
        return WSAGetLastError() == WSAEACCES ? 0 : 5;
    u_long nonblocking = 1;
    if (ioctlsocket(connection, FIONBIO, &nonblocking))
        return 5;
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    address.sin_port = htons(static_cast<unsigned short>(wcstoul(port, nullptr, 10)));
    const int result = connect(connection, reinterpret_cast<sockaddr *>(&address), sizeof(address));
    const int error = WSAGetLastError();
    bool blocked = result == SOCKET_ERROR && error == WSAEACCES;
    if (result == SOCKET_ERROR && error == WSAEWOULDBLOCK) {
        fd_set ready, failed;
        FD_ZERO(&ready);
        FD_ZERO(&failed);
        FD_SET(connection, &ready);
        FD_SET(connection, &failed);
        timeval timeout{3, 0};
        const int wait = select(0, nullptr, &ready, &failed, &timeout);
        // WFP can deny or silently filter the connection, depending on policy.
        blocked = wait == 0 || (wait > 0 && FD_ISSET(connection, &failed));
    }
    closesocket(connection);
    WSACleanup();
    return blocked ? 0 : 6;
}

} // namespace

int wmain(int argc, wchar_t **argv)
{
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX);
    if (argc == 4 && std::wstring(argv[1]) == L"--probe-child")
        return probe(argv[2], argv[3], false);
    if (argc == 4 && std::wstring(argv[1]) == L"--media-probe-child")
        return probe(argv[2], argv[3], true);

    // The broker receives a private, freshly staged runtime from the worker.
    // It never applies ACLs to the installation directory or to user input.
    const std::wstring mode = argc > 1 ? argv[1] : L"";
    const bool mediaProbe = argc == 4 && mode == L"--media-probe";
    const bool officeProbe = argc == 4 && mode == L"--office-probe";
    const bool parserProbe = argc == 4 && mode == L"--parser-probe";
    const bool office = officeProbe || mode == L"--office";
    const bool parser = parserProbe || mode == L"--parser";
    const bool selfTest = officeProbe || parserProbe || mediaProbe || (argc == 4 && mode == L"--probe");
    const bool media = mediaProbe || mode == L"--whisper" || mode == L"--ffmpeg";
    const bool fileOutput = media || office || parser;
    std::wstring directory(32768, L'\0');
    const DWORD length = GetCurrentDirectoryW(static_cast<DWORD>(directory.size()), directory.data());
    if (!length || length >= directory.size())
        return fail(L"workspace", GetLastError());
    directory.resize(length);
    const std::wstring program = directory + (selfTest ? L"\\probe.exe" :
        (office || parser) ? L"\\runtime\\python.exe" :
        mode == L"--whisper" ? L"\\whisper-cli.exe" : mode == L"--ffmpeg" ? L"\\ffmpeg.exe" : L"\\tesseract.exe");
    const auto slash = directory.find_last_of(L'\\');
    if (slash == std::wstring::npos ||
        !directory.substr(slash + 1).starts_with(office ? L"omnora-office-" : parser ? L"omnora-parser-" :
                                                media ? L"omnora-media-" : L"omnora-ocr-"))
        return fail(L"private workspace required", ERROR_INVALID_PARAMETER);
    if (selfTest)
        argv[1] = const_cast<wchar_t *>(fileOutput ? L"--media-probe-child" : L"--probe-child");
    else if (fileOutput) {
        if ((office || parser) && (argc != 10 || std::wstring(argv[2]) != L"-I" ||
            std::wstring(argv[3]) != L"-B" || std::wstring(argv[4]) != L"-X" ||
            std::wstring(argv[5]) != L"utf8" || std::wstring(argv[6]) != L"-m" ||
            std::wstring(argv[7]) != (office ? L"formabox.office_kit" : L"formabox.office_guard")))
            return fail(L"unsupported document operation", ERROR_INVALID_PARAMETER);
        ++argv;
        --argc;
    }
    auto command = commandLine(program, argc, argv);
    if (command.empty())
        return fail(L"arguments", ERROR_INVALID_PARAMETER);

    Handle owner;
    if (!observeParent(owner))
        return fail(L"observe worker lifetime", ERROR_PROCESS_ABORTED);
    Container container;
    const auto result = container.initialize();
    if (FAILED(result))
        return fail(L"create AppContainer profile", result);
    const DWORD access = grantAccess(directory, container.sid, FILE_GENERIC_READ | FILE_GENERIC_EXECUTE);
    if (access)
        return fail(L"grant read-only runtime access", access);
    if (fileOutput) {
        std::wstring output = directory + L"\\out";
        // Only the output subdirectory is writable. Never grant write
        // access to the runtime, staged model, input or the user's destination.
        const DWORD write = grantAccess(output, container.sid,
            FILE_GENERIC_READ | FILE_GENERIC_WRITE | FILE_TRAVERSE | (office ? FILE_DELETE_CHILD | DELETE : 0));
        if (write)
            return fail(L"grant staged output access", write);
    }

    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(startup);
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    const DWORD streams[] = {STD_INPUT_HANDLE, STD_OUTPUT_HANDLE, STD_ERROR_HANDLE};
    Handle copies[3];
    HANDLE inherited[3]{};
    for (int index = 0; index < 3; ++index) {
        if (!DuplicateHandle(GetCurrentProcess(), GetStdHandle(streams[index]), GetCurrentProcess(),
                             &copies[index].value, 0, TRUE, DUPLICATE_SAME_ACCESS))
            return fail(L"duplicate standard streams", GetLastError());
        inherited[index] = copies[index].value;
    }
    startup.StartupInfo.hStdInput = inherited[0];
    startup.StartupInfo.hStdOutput = inherited[1];
    startup.StartupInfo.hStdError = inherited[2];
    Handle job{CreateJobObjectW(nullptr, nullptr)};
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
    limits.BasicLimitInformation.LimitFlags =
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_ACTIVE_PROCESS | JOB_OBJECT_LIMIT_PROCESS_MEMORY;
    limits.BasicLimitInformation.ActiveProcessLimit = 1;
    limits.ProcessMemoryLimit = 1536ULL * 1024 * 1024;
    if (!job.value || !SetInformationJobObject(job.value, JobObjectExtendedLimitInformation, &limits, sizeof(limits)))
        return fail(L"configure OCR limits", GetLastError());
    SECURITY_CAPABILITIES capabilities{};
    capabilities.AppContainerSid = container.sid; // No network capabilities.
    SIZE_T bytes = 0;
    InitializeProcThreadAttributeList(nullptr, 3, 0, &bytes);
    std::vector<unsigned char> attributes(bytes);
    startup.lpAttributeList = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(attributes.data());
    if (!InitializeProcThreadAttributeList(startup.lpAttributeList, 3, 0, &bytes))
        return fail(L"initialize attributes", GetLastError());
    wchar_t system[MAX_PATH]{};
    const UINT systemLength = GetWindowsDirectoryW(system, MAX_PATH);
    if (!systemLength || systemLength >= MAX_PATH) {
        const DWORD systemError = GetLastError();
        DeleteProcThreadAttributeList(startup.lpAttributeList);
        return fail(L"locate Windows", systemError);
    }
    std::wstring environment;
    // CreateProcess uses LOCALAPPDATA to resolve the AppContainer profile.
    const DWORD localSize = GetEnvironmentVariableW(L"LOCALAPPDATA", nullptr, 0);
    std::wstring localData(localSize, L'\0');
    const DWORD localLength = GetEnvironmentVariableW(L"LOCALAPPDATA", localData.data(), localSize);
    if (!localLength || localLength >= localSize) {
        const DWORD localError = GetLastError();
        DeleteProcThreadAttributeList(startup.lpAttributeList);
        return fail(L"locate local application data", localError);
    }
    localData.resize(localLength);
    const std::wstring temp = office || parser ? directory + L"\\out" : directory;
    for (const auto &variable : {L"LOCALAPPDATA=" + localData,
                                L"PATH=" + std::wstring(system) + L"\\System32",
                                L"SystemRoot=" + std::wstring(system),
                                L"TEMP=" + temp, L"TMP=" + temp}) {
        environment += variable;
        environment.push_back(L'\0');
    }
    const bool configured = UpdateProcThreadAttribute(startup.lpAttributeList, 0,
        PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES, &capabilities, sizeof(capabilities), nullptr, nullptr)
        && UpdateProcThreadAttribute(startup.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                     inherited, sizeof(inherited), nullptr, nullptr)
        && UpdateProcThreadAttribute(startup.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_JOB_LIST,
                                     &job.value, sizeof(job.value), nullptr, nullptr);
    PROCESS_INFORMATION child{};
    const bool started = configured && CreateProcessW(program.c_str(), command.data(), nullptr, nullptr,
        TRUE, EXTENDED_STARTUPINFO_PRESENT | CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT,
        environment.data(), directory.c_str(),
        &startup.StartupInfo, &child);
    const DWORD error = GetLastError();
    DeleteProcThreadAttributeList(startup.lpAttributeList);
    if (!started)
        return fail(L"launch isolated engine", error);
    Handle process{child.hProcess};
    Handle thread{child.hThread};
    DWORD status = 0;
    HANDLE watched[] = {process.value, owner.value};
    const DWORD finished = WaitForMultipleObjects(2, watched, FALSE, INFINITE);
    if (finished == WAIT_OBJECT_0 + 1) {
        if (TerminateJobObject(job.value, ERROR_PROCESS_ABORTED))
            WaitForSingleObject(process.value, 5000);
        return fail(L"worker exited before engine", ERROR_PROCESS_ABORTED);
    }
    if (finished != WAIT_OBJECT_0 || !GetExitCodeProcess(process.value, &status))
        return fail(L"wait for isolated engine", GetLastError());
    return static_cast<int>(status);
}
