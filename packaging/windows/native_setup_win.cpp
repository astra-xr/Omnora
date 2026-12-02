#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>

#include <array>
#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace fs = std::filesystem;
int runInstallTransaction(const std::wstring &, const fs::path &, const std::wstring &);

namespace {
constexpr char archiveTag[] = "OMNORAZ1";
constexpr char inventoryTag[] = "Omnora managed files 1";
constexpr wchar_t product[] = L"万象（Omnora）";
constexpr wchar_t uninstallKey[] = L"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\FormaBox";
constexpr wchar_t inventoryName[] = L".omnora-native-files";
constexpr wchar_t sideBySideName[] = L".omnora-native-local";

struct Handle {
    HANDLE value = nullptr;
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
};

void require(bool success, const char *message) {
    if (!success) throw std::runtime_error(message);
}

fs::path knownFolder(const KNOWNFOLDERID &id, DWORD flags = 0) {
    PWSTR raw = nullptr;
    require(SUCCEEDED(SHGetKnownFolderPath(id, flags, nullptr, &raw)), "Cannot locate Windows user folder");
    const fs::path result(raw);
    CoTaskMemFree(raw);
    return result;
}

fs::path modulePath() {
    std::wstring path(32768, L'\0');
    auto length = GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size()));
    require(length && length < path.size(), "Cannot locate setup executable");
    path.resize(length);
    return fs::path(path);
}

std::wstring quote(const fs::path &path) {
    auto text = path.native();
    require(text.find(L'"') == std::wstring::npos, "Invalid setup argument");
    const auto last = text.find_last_not_of(L'\\');
    text.append(text.size() - (last == std::wstring::npos ? 0 : last + 1), L'\\');
    return L"\"" + text + L"\"";
}

DWORD process(const fs::path &program, const std::wstring &arguments, bool wait = true) {
    auto command = quote(program) + L" " + arguments;
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION child{};
    require(CreateProcessW(program.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW,
                           nullptr, program.parent_path().c_str(), &startup, &child), "Cannot start a setup process");
    Handle running{child.hProcess}, thread{child.hThread};
    if (!wait) return 0;
    DWORD result = 1;
    require(WaitForSingleObject(running.value, INFINITE) == WAIT_OBJECT_0 &&
            GetExitCodeProcess(running.value, &result), "Cannot read setup process result");
    return result;
}

std::wstring registeredValue(const wchar_t *entry) {
    std::wstring data(32768, L'\0');
    DWORD bytes = static_cast<DWORD>(data.size() * sizeof(wchar_t));
    if (RegGetValueW(HKEY_CURRENT_USER, uninstallKey, entry, RRF_RT_REG_SZ, nullptr, data.data(), &bytes) != ERROR_SUCCESS)
        return {};
    data.resize(bytes / sizeof(wchar_t) - 1);
    return data;
}

bool matchesLocation(const fs::path &path, const std::wstring &registered) {
    return !registered.empty() && CompareStringOrdinal(path.c_str(), -1, registered.c_str(), -1, TRUE) == CSTR_EQUAL;
}

struct ComApartment {
    ComApartment() {
        require(SUCCEEDED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED)), "Cannot initialize Windows shortcuts");
    }
    ~ComApartment() { CoUninitialize(); }
};

struct ReleaseCom {
    void operator()(IUnknown *object) const { object->Release(); }
};

struct Shortcut {
    fs::path file;
    const wchar_t *arguments;
};

std::array<Shortcut, 8> userShortcuts() {
    const auto programs = knownFolder(FOLDERID_Programs, KF_FLAG_DONT_VERIFY);
    const auto desktop = knownFolder(FOLDERID_Desktop, KF_FLAG_DONT_VERIFY);
    const auto sendTo = knownFolder(FOLDERID_SendTo, KF_FLAG_DONT_VERIFY);
    const std::wstring name = std::wstring(product) + L".lnk";
    return {{
        {programs / name, L""},
        {desktop / name, L""},
        {sendTo / name, L"--send-to"},
        {sendTo / L"万象 - Office 转 PDF.lnk", L"--quick-office --send-to"},
        {sendTo / L"万象 - 图片压缩到 100 KiB.lnk", L"--quick-photo --send-to"},
        {sendTo / L"万象 - 合并 PDF.lnk", L"--quick-pdf --send-to"},
        {sendTo / L"万象 - 图片转 WebP.lnk", L"--quick-webp --send-to"},
        {sendTo / L"万象 - 选择预设.lnk", L"--quick-presets --send-to"},
    }};
}

std::unique_ptr<IShellLinkW, ReleaseCom> shellLink() {
    IShellLinkW *link = nullptr;
    require(SUCCEEDED(CoCreateInstance(CLSID_ShellLink, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&link))),
            "Cannot initialize a Windows shortcut");
    return std::unique_ptr<IShellLinkW, ReleaseCom>(link);
}

std::unique_ptr<IPersistFile, ReleaseCom> linkFile(IShellLinkW *link) {
    IPersistFile *file = nullptr;
    require(SUCCEEDED(link->QueryInterface(IID_PPV_ARGS(&file))), "Cannot open a Windows shortcut");
    return std::unique_ptr<IPersistFile, ReleaseCom>(file);
}

bool isOmnoraShortcut(const Shortcut &shortcut, const fs::path &app) {
    const auto attributes = GetFileAttributesW(shortcut.file.c_str());
    if (attributes == INVALID_FILE_ATTRIBUTES || attributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))
        return false;
    const auto link = shellLink();
    const auto file = linkFile(link.get());
    wchar_t target[32768]{}, arguments[256]{};
    return SUCCEEDED(file->Load(shortcut.file.c_str(), STGM_READ)) &&
           SUCCEEDED(link->GetPath(target, static_cast<int>(std::size(target)), nullptr, SLGP_RAWPATH)) &&
           matchesLocation(app, target) &&
           SUCCEEDED(link->GetArguments(arguments, static_cast<int>(std::size(arguments)))) &&
           std::wstring_view(arguments) == shortcut.arguments;
}

void addShortcuts(const fs::path &root, std::span<const Shortcut> shortcuts, std::vector<fs::path> &created) {
    const ComApartment com;
    const auto app = root / "Omnora.exe";
    const auto stagedLink = root / ".omnora-setup" / "shortcut.lnk";
    created.reserve(shortcuts.size());
    for (const auto &shortcut : shortcuts) {
        if (isOmnoraShortcut(shortcut, app)) continue;
        fs::create_directories(shortcut.file.parent_path());
        {
            const auto link = shellLink();
            require(SUCCEEDED(link->SetPath(app.c_str())) && SUCCEEDED(link->SetArguments(shortcut.arguments)) &&
                    SUCCEEDED(link->SetWorkingDirectory(root.c_str())), "Cannot configure a Windows shortcut");
            const auto file = linkFile(link.get());
            require(SUCCEEDED(file->Save(stagedLink.c_str(), FALSE)), "Cannot save a Windows shortcut");
        }
        auto destination = shortcut.file;
        require(CopyFileW(stagedLink.c_str(), destination.c_str(), TRUE), "Cannot install a Windows shortcut");
        created.push_back(std::move(destination));
        fs::remove(stagedLink);
    }
}

void removeShortcuts(const fs::path &app, std::span<const Shortcut> shortcuts) {
    const ComApartment com;
    for (const auto &shortcut : shortcuts) {
        if (isOmnoraShortcut(shortcut, app)) fs::remove(shortcut.file);
    }
}

void checkLocation(const fs::path &root) {
    require(root.is_absolute() && root != root.root_path() && !root.native().starts_with(L"\\\\"),
            "Choose a local installation directory");
    auto path = root.root_path();
    for (const auto &part : root.relative_path()) {
        path /= part;
        const auto attributes = GetFileAttributesW(path.c_str());
        require(attributes == INVALID_FILE_ATTRIBUTES || !(attributes & FILE_ATTRIBUTE_REPARSE_POINT),
                "Setup cannot use a linked directory");
    }
}

bool managed(const fs::path &path) {
    const auto attributes = GetFileAttributesW((path / inventoryName).c_str());
    if (attributes == INVALID_FILE_ATTRIBUTES || attributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))
        return false;
    std::ifstream file(path / inventoryName, std::ios::binary);
    std::string header;
    return std::getline(file, header) && header == inventoryTag;
}

void extractBytes(std::ifstream &input, const fs::path &path, std::uint64_t count) {
    std::ofstream output(path, std::ios::binary | std::ios::trunc);
    require(bool(output), "Cannot create a setup file");
    std::array<char, 64 * 1024> buffer{};
    while (count) {
        const auto chunk = static_cast<std::streamsize>((std::min)(count, std::uint64_t(buffer.size())));
        input.read(buffer.data(), chunk);
        output.write(buffer.data(), chunk);
        require(bool(input) && bool(output), "Cannot write the setup payload");
        count -= static_cast<std::uint64_t>(chunk);
    }
    output.close();
    require(bool(output), "Cannot finish writing the setup payload");
}

void unpack(const fs::path &staging, bool localOnly) {
    const auto setup = modulePath();
    const auto bytes = fs::file_size(setup);
    require(bytes > 16, "The setup payload is missing");
    std::ifstream input(setup, std::ios::binary);
    input.seekg(static_cast<std::streamoff>(bytes - 16));
    char tag[8]{};
    std::uint64_t archived = 0;
    input.read(tag, sizeof(tag));
    input.read(reinterpret_cast<char *>(&archived), sizeof(archived));
    require(bool(input) && std::string_view(tag, sizeof(tag)) == archiveTag && archived > 0 &&
            archived < bytes - 16, "The setup archive is invalid");
    const auto stubSize = bytes - 16 - archived;
    const auto archive = staging / "setup.zip";
    const auto payload = staging / "payload";
    input.seekg(static_cast<std::streamoff>(stubSize));
    extractBytes(input, archive, archived);
    const auto tar = fs::path(knownFolder(FOLDERID_System)) / "tar.exe";
    require(process(tar, L"-xf " + quote(archive) + L" -C " + quote(payload)) == 0, "Cannot unpack the setup archive");
    fs::remove(archive);
    for (const auto &entry : fs::recursive_directory_iterator(payload)) {
        const auto attributes = GetFileAttributesW(entry.path().c_str());
        require(attributes != INVALID_FILE_ATTRIBUTES && !(attributes & FILE_ATTRIBUTE_REPARSE_POINT),
                "The setup archive contains an unsupported file");
    }
    input.seekg(0);
    extractBytes(input, payload / "Uninstall.exe", stubSize);
    if (localOnly) {
        std::ofstream marker(payload / sideBySideName, std::ios::binary);
        marker.write("local", 5);
        marker.close();
        require(bool(marker), "Cannot write the local installation marker");
    }
    std::ofstream files(payload / inventoryName, std::ios::binary);
    files << inventoryTag << '\n';
    for (const auto &entry : fs::recursive_directory_iterator(payload)) {
        if (!entry.is_regular_file() || entry.path() == payload / inventoryName) continue;
        const auto relative = entry.path().lexically_relative(payload).generic_u8string();
        files.write(reinterpret_cast<const char *>(relative.data()), static_cast<std::streamsize>(relative.size()));
        files.put('\n');
    }
    files.close();
    require(bool(files), "Cannot write the setup inventory");
}

std::wstring version() {
    constexpr std::string_view value = OMNORA_VERSION;
    return std::wstring(value.begin(), value.end());
}

std::array<unsigned, 3> versionParts(const std::wstring &text) {
    if (text.empty()) return {};
    std::array<unsigned, 3> result{};
    wchar_t trailing = 0;
    require(swscanf_s(text.c_str(), L"%u.%u.%u%lc", &result[0], &result[1], &result[2], &trailing, 1u) == 3,
            "Cannot verify the installed Omnora version");
    return result;
}

void registerApp(const fs::path &root) {
    const auto put = [](const wchar_t *name, const std::wstring &text) {
        require(RegSetKeyValueW(HKEY_CURRENT_USER, uninstallKey, name, REG_SZ, text.c_str(),
                              static_cast<DWORD>((text.size() + 1) * sizeof(wchar_t))) == ERROR_SUCCESS,
                "Cannot register Omnora in Windows");
    };
    put(L"InstallLocation", root.native());
    put(L"DisplayName", product);
    put(L"DisplayVersion", version());
    put(L"Publisher", L"Omnora contributors");
    put(L"DisplayIcon", (root / "Omnora.exe").native());
    put(L"UninstallString", quote(root / "Uninstall.exe"));
    put(L"QuietUninstallString", quote(root / "Uninstall.exe") + L" --quiet");
}

int install(const fs::path &root, bool localOnly, bool quiet) {
    checkLocation(root);
    const auto registered = registeredValue(L"InstallLocation");
    require(!localOnly || !matchesLocation(root, registered), "Choose a separate folder for side-by-side installation");
    const auto previous = localOnly ? std::wstring{} : registered;
    require(previous.empty() || matchesLocation(root, previous), "Select the existing Omnora installation for an upgrade");
    const auto oldVersion = previous.empty() ? std::wstring{} : registeredValue(L"DisplayVersion");
    require(versionParts(oldVersion) <= versionParts(version()), "A newer Omnora installation is already registered");
    const bool recovering = fs::is_regular_file(root / ".omnora-setup" / "owner");
    require(recovering || !fs::exists(root) || fs::is_empty(root) || managed(root) ||
            (matchesLocation(root, previous) && fs::is_regular_file(root / "Uninstall.exe")),
            "Choose an empty folder or an existing Omnora installation");
    if (!quiet) {
        const auto message = L"将万象 " + version() + L" 安装到\n\n" + root.native() + L"\n\n继续安装？";
        if (MessageBoxW(nullptr, message.c_str(), product, MB_OKCANCEL | MB_ICONQUESTION) != IDOK)
            return 2;
    }

    require(runInstallTransaction(L"prepare", root, oldVersion) == 0, "Cannot prepare the setup transaction");
    std::vector<fs::path> shortcuts;
    try {
        unpack(root / ".omnora-setup", localOnly);
        require(runInstallTransaction(L"apply", root, L"") == 0, "Cannot switch the installed files");
        require(process(root / "Omnora.exe", L"--verify-install") == 0, "The installed application did not pass its start check");
        if (!localOnly) {
            addShortcuts(root, userShortcuts(), shortcuts);
            registerApp(root);
        }
        require(runInstallTransaction(L"accept", root, L"") == 0, "Cannot commit the setup transaction");
    } catch (...) {
        for (const auto &shortcut : shortcuts) DeleteFileW(shortcut.c_str());
        if (runInstallTransaction(L"recover", root, L"") != 0)
            throw std::runtime_error("Setup failed and could not recover automatically");
        throw;
    }
    if (!quiet)
        MessageBoxW(nullptr, L"万象安装完成。", product, MB_OK | MB_ICONINFORMATION);
    return 0;
}

void removeApp(const fs::path &root) {
    checkLocation(root);
    require(managed(root), "The directory does not contain a managed Omnora installation");
    const bool localOnly = fs::is_regular_file(root / sideBySideName);
    std::ifstream file(root / inventoryName, std::ios::binary);
    std::string line;
    std::getline(file, line);
    std::vector<fs::path> paths;
    while (std::getline(file, line)) {
        const fs::path relative(std::u8string(line.begin(), line.end()));
        require(!relative.empty() && !relative.has_root_path() && paths.size() < 50000,
                "The setup inventory contains an invalid path");
        for (const auto &part : relative)
            require(part != L"." && part != L".." && part.native().find(L':') == std::wstring::npos,
                    "The setup inventory contains an invalid path");
        checkLocation(root / relative);
        require(!fs::is_directory(root / relative), "An installed file was replaced with a directory");
        paths.push_back(root / relative);
    }
    file.close();
    const bool registered = !localOnly && matchesLocation(root, registeredValue(L"InstallLocation"));
    if (registered) removeShortcuts(root / "Omnora.exe", userShortcuts());
    for (const auto &path : paths) {
        if (path.filename() != sideBySideName) fs::remove(path);
    }
    if (registered)
        RegDeleteTreeW(HKEY_CURRENT_USER, uninstallKey);
    fs::remove(root / sideBySideName);
    fs::remove(root / inventoryName);
    for (const auto &path : paths) {
        for (auto parent = path.parent_path(); parent != root; parent = parent.parent_path())
            RemoveDirectoryW(parent.c_str());
    }
    RemoveDirectoryW(root.c_str());
}

int startUninstall(const fs::path &root, bool quiet) {
    if (!quiet && MessageBoxW(nullptr, L"卸载万象并保留个人资料？", product, MB_OKCANCEL | MB_ICONQUESTION) != IDOK)
        return 2;
    wchar_t directory[MAX_PATH]{}, worker[MAX_PATH]{};
    const auto length = GetTempPathW(MAX_PATH, directory);
    require(length && length < MAX_PATH && GetTempFileNameW(directory, L"omn", 0, worker) &&
            CopyFileW(modulePath().c_str(), worker, FALSE), "Cannot start the uninstall helper");
    return static_cast<int>(process(worker, L"--purge " + quote(root) + L" --wait " +
                                    std::to_wstring(GetCurrentProcessId()) + (quiet ? L" --quiet" : L""), false));
}
} // namespace

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    int count = 0;
    auto raw = CommandLineToArgvW(GetCommandLineW(), &count);
    if (!raw) return 1;
    const std::vector<std::wstring> arguments(raw, raw + count);
    LocalFree(raw);
    bool quiet = false, localOnly = false, removing = false;
    fs::path root;
    DWORD waitPid = 0;
    try {
        for (std::size_t i = 1; i < arguments.size(); ++i) {
            const auto &option = arguments[i];
            if (option == L"--quiet") quiet = true;
            else if (option == L"--side-by-side") localOnly = true;
            else if ((option == L"--directory" || option == L"--purge") && i + 1 < arguments.size()) {
                removing = option == L"--purge";
                root = fs::path(arguments[++i]).lexically_normal();
            } else if (option == L"--wait" && i + 1 < arguments.size()) {
                waitPid = std::stoul(arguments[++i]);
            } else {
                throw std::runtime_error("Unrecognized setup argument");
            }
        }
        if (removing && waitPid) {
            Handle parent{OpenProcess(SYNCHRONIZE, FALSE, waitPid)};
            require(!parent.value || WaitForSingleObject(parent.value, 30000) == WAIT_OBJECT_0, "Uninstall helper timed out");
        }
        Handle mutex{CreateMutexW(nullptr, TRUE, L"Local\\Omnora.Setup")};
        require(mutex.value && GetLastError() != ERROR_ALREADY_EXISTS, "Another Omnora setup is active");
        if (removing) {
            removeApp(root);
            if (!quiet) MessageBoxW(nullptr, L"万象已卸载，个人资料已保留。", product, MB_OK | MB_ICONINFORMATION);
            return 0;
        }
        const auto self = modulePath();
        if (CompareStringOrdinal(self.filename().c_str(), -1, L"Uninstall.exe", -1, TRUE) == CSTR_EQUAL)
            return startUninstall(self.parent_path(), quiet);
        require(!localOnly || !root.empty(), "A side-by-side setup requires an explicit directory");
        if (root.empty()) {
            const auto previous = registeredValue(L"InstallLocation");
            root = previous.empty() ? knownFolder(FOLDERID_LocalAppData) / L"Programs\\Omnora" : fs::path(previous);
        }
        return install(root, localOnly, quiet);
    } catch (const std::exception &error) {
        if (!quiet) MessageBoxA(nullptr, error.what(), "Omnora Setup", MB_OK | MB_ICONERROR);
        else OutputDebugStringA(error.what());
        return 1;
    }
}

