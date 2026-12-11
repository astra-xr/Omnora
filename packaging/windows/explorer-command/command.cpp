#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <shobjidl.h>
#include <shlwapi.h>
#include <atomic>
#include <memory>
#include <new>
#include "commandline.h"

namespace {
constexpr CLSID commandId{0xb0c04d0a, 0x5dad, 0x4613, {0x96, 0x71, 0x83, 0xc8, 0xa9, 0x85, 0xbe, 0xf4}};
constexpr DWORD maxSelections = 100;
constexpr std::size_t maxCommandLength = 32766;
std::atomic_ulong references{0};
HMODULE self = nullptr;

struct ComString { void operator()(wchar_t* value) const { CoTaskMemFree(value); } };

template<class Interface>
class Object : public Interface {
    std::atomic_ulong m_references{1};
protected:
    Object() { ++references; }
    virtual ~Object() { --references; }
public:
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void** result) override {
        if (!result) return E_POINTER;
        *result = nullptr;
        if (id != IID_IUnknown && id != __uuidof(Interface)) return E_NOINTERFACE;
        *result = static_cast<Interface*>(this);
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return ++m_references; }
    ULONG STDMETHODCALLTYPE Release() override {
        const auto count = --m_references;
        if (!count) delete this;
        return count;
    }
};

class Command final : public Object<IExplorerCommand> {
public:
    STDMETHODIMP GetTitle(IShellItemArray*, PWSTR* title) override {
        return title ? SHStrDupW(L"使用万象打开", title) : E_POINTER;
    }
    STDMETHODIMP GetIcon(IShellItemArray*, PWSTR* value) override {
        if (!value) return E_POINTER;
        *value = nullptr;
        return E_NOTIMPL;
    }
    STDMETHODIMP GetToolTip(IShellItemArray*, PWSTR* value) override { return GetIcon(nullptr, value); }
    STDMETHODIMP EnumSubCommands(IEnumExplorerCommand** value) override {
        if (!value) return E_POINTER;
        *value = nullptr;
        return E_NOTIMPL;
    }
    STDMETHODIMP GetCanonicalName(GUID* value) override {
        if (!value) return E_POINTER;
        *value = commandId;
        return S_OK;
    }
    STDMETHODIMP GetFlags(EXPCMDFLAGS* flags) override {
        if (!flags) return E_POINTER;
        *flags = ECF_DEFAULT;
        return S_OK;
    }
    STDMETHODIMP GetState(IShellItemArray* items, BOOL, EXPCMDSTATE* state) override {
        if (!state) return E_POINTER;
        *state = ECS_HIDDEN;
        DWORD count = 0;
        SFGAOF attributes = 0;
        if (items && SUCCEEDED(items->GetCount(&count)) && count && count <= maxSelections &&
            SUCCEEDED(items->GetAttributes(SIATTRIBFLAGS_AND, SFGAO_FILESYSTEM, &attributes)) &&
            (attributes & SFGAO_FILESYSTEM))
            *state = ECS_ENABLED;
        return S_OK;
    }
    STDMETHODIMP Invoke(IShellItemArray* items, IBindCtx*) override {
        if (!items) return E_INVALIDARG;
        try {
            DWORD count = 0;
            if (FAILED(items->GetCount(&count)) || !count || count > maxSelections) return E_INVALIDARG;
            std::wstring path(32768, L'\0');
            const auto size = GetModuleFileNameW(self, path.data(), static_cast<DWORD>(path.size()));
            if (!size || size >= path.size()) return E_FAIL;
            path.resize(size);
            const auto separator = path.find_last_of(L"\\/");
            if (separator == std::wstring::npos) return E_FAIL;
            const auto workdir = path.substr(0, separator + 1);
            const auto executable = workdir + L"Omnora.exe";
            auto args = quoteWindowsArgument(executable) + L" --send-to";
            if (args.size() > maxCommandLength) return E_INVALIDARG;

            for (DWORD index = 0; index < count; ++index) {
                IShellItem* item = nullptr;
                const auto found = items->GetItemAt(index, &item);
                if (FAILED(found) || !item) return E_INVALIDARG;
                PWSTR raw = nullptr;
                const auto named = item->GetDisplayName(SIGDN_FILESYSPATH, &raw);
                item->Release();
                const std::unique_ptr<wchar_t, ComString> selected(raw);
                if (FAILED(named) || !raw || !*raw) return E_INVALIDARG;
                args += L' ';
                args += quoteWindowsArgument(selected.get());
                if (args.size() > maxCommandLength) return E_INVALIDARG;
            }

            STARTUPINFOW startup{};
            startup.cb = sizeof(startup);
            PROCESS_INFORMATION process{};
            if (!CreateProcessW(executable.c_str(), args.data(), nullptr, nullptr, FALSE, 0, nullptr,
                                workdir.c_str(), &startup, &process))
                return HRESULT_FROM_WIN32(GetLastError());
            CloseHandle(process.hThread);
            CloseHandle(process.hProcess);
            return S_OK;
        } catch (const std::bad_alloc&) { return E_OUTOFMEMORY; }
    }
};

class Factory final : public Object<IClassFactory> {
public:
    STDMETHODIMP CreateInstance(IUnknown* outer, REFIID id, void** result) override {
        if (!result) return E_POINTER;
        *result = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        auto* command = new (std::nothrow) Command;
        if (!command) return E_OUTOFMEMORY;
        const auto status = command->QueryInterface(id, result);
        command->Release();
        return status;
    }
    STDMETHODIMP LockServer(BOOL lock) override {
        if (lock) ++references;
        else --references;
        return S_OK;
    }
};
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD event, LPVOID) {
    if (event == DLL_PROCESS_ATTACH) self = instance;
    return TRUE;
}

STDAPI DllGetClassObject(REFCLSID clsid, REFIID id, void** result) {
    if (!result) return E_POINTER;
    *result = nullptr;
    if (clsid != commandId) return CLASS_E_CLASSNOTAVAILABLE;
    auto* factory = new (std::nothrow) Factory;
    if (!factory) return E_OUTOFMEMORY;
    const auto status = factory->QueryInterface(id, result);
    factory->Release();
    return status;
}

STDAPI DllCanUnloadNow() { return references.load() ? S_FALSE : S_OK; }
