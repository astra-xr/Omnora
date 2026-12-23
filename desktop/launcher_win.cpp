#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include <filesystem>
#include <string>

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR arguments, int)
{
    std::wstring module(32768, L'\0');
    const auto length = GetModuleFileNameW(nullptr, module.data(), static_cast<DWORD>(module.size()));
    if (length == 0 || length >= module.size()) {
        MessageBoxW(nullptr, L"无法确定万象启动器所在的目录。", L"万象", MB_OK | MB_ICONERROR);
        return 1;
    }
    module.resize(length);

    auto directory = std::filesystem::path(module).parent_path() / OMNORA_LAUNCHER_DIR;
    directory.make_preferred();
    const auto executable = directory / L"Omnora.exe";
    for (const auto *name : {L"Omnora.exe", L"OmnoraNetworkMedia.exe"}) {
        const auto file = directory / name;
        const auto attributes = GetFileAttributesW(file.c_str());
        if (attributes == INVALID_FILE_ATTRIBUTES || (attributes & FILE_ATTRIBUTE_DIRECTORY)) {
            const auto message = L"找不到万象所需的程序文件：\n" + file.native() +
                                 L"\n\n请检查启动器的位置，并恢复该目录中的完整程序。";
            MessageBoxW(nullptr, message.c_str(), L"万象", MB_OK | MB_ICONERROR);
            return 1;
        }
    }

    auto command = L"\"" + executable.native() + L"\" " + arguments;
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process{};
    if (!CreateProcessW(executable.c_str(), command.data(), nullptr, nullptr, FALSE, 0,
                        nullptr, directory.c_str(), &startup, &process)) {
        const auto message = L"万象无法启动。Windows 错误代码：" + std::to_wstring(GetLastError());
        MessageBoxW(nullptr, message.c_str(), L"万象", MB_OK | MB_ICONERROR);
        return 1;
    }

    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD exitCode = 1;
    GetExitCodeProcess(process.hProcess, &exitCode);
    CloseHandle(process.hProcess);
    return static_cast<int>(exitCode);
}
