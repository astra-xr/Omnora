#include "workspaces.h"
#include <QCoreApplication>
#include <QDir>
#include <QFileInfo>
#include <QProcess>
#ifdef Q_OS_WIN
#include <qt_windows.h>
#endif

namespace {
struct Module { const char *id, *name, *title, *brand, *glyph, *keywords; };
constexpr Module modules[] = {
    // The media page already owns its navigation, help and command entry.
    {"shiguang", "OmnoraNetworkMedia", nullptr, "拾光", "video", nullptr},
    {"feidu", "Feidu", QT_TRANSLATE_NOOP("Workspaces", "局域网互传"), "飞渡", "folder",
     "手机传文件 共享文件夹 文件互传 局域网传输 配对 续传 断点续传 内容去重 目录打包 WiFi LAN transfer"},
    {"lueying", "Lueying", QT_TRANSLATE_NOOP("Workspaces", "截图与录屏"), "掠影", "image",
     "屏幕录制 截屏 标注 拼长图 截帧 批量截帧 隐私遮挡 视频选段 GIF capture screenshot recording"},
    {"zhaixing", "Zhaixing", QT_TRANSLATE_NOOP("Workspaces", "网页采集"), "摘星", "code",
     "正文提取 表格 离线保存 数据整理 字段提取 跨页搜索 网页摘录 HTML RSS CSV Excel web clipper"}
};

#ifdef Q_OS_WIN
bool marker(const QString &name)
{
    const auto full = name == "OmnoraNetworkMedia" ? QStringLiteral("Local\\ShiguangDesktopV2")
                                                   : QStringLiteral("Local\\Omnora.Workspace.") + name;
    HANDLE handle = OpenMutexW(SYNCHRONIZE, FALSE, reinterpret_cast<LPCWSTR>(full.utf16()));
    if (!handle) return false;
    CloseHandle(handle);
    return true;
}
#endif
}

Workspaces::Workspaces(bool probe) : verifying(probe)
{
    if (probe) probeDir = std::make_unique<QTemporaryDir>();
    timer.setInterval(350);
    connect(&timer, &QTimer::timeout, this, &Workspaces::poll);
    poll();
}

Workspaces::~Workspaces()
{
#ifdef Q_OS_WIN
    // Browsers may still be recording or editing. Never terminate a child.
    for (auto instance : instances) CloseHandle(instance.handle);
#endif
}

QVariantList Workspaces::entries() const
{
    QVariantList result;
#ifdef Q_OS_WIN
    for (const auto &m : modules) {
        if (!m.title) continue;
        const auto title = tr(m.title);
        result.append(QVariantMap{{"id", m.id}, {"name", m.name}, {"brand", m.brand},
            {"title", title}, {"label", title + " · " + m.brand}, {"icon", m.glyph},
            {"glyph", m.glyph}, {"keywords", m.keywords}, {"kind", "workWindow"},
            {"category", tr("专业工作台")}, {"version", "0.9.0"}});
    }
#endif
    return result;
}

QString Workspaces::executable(const QString &base, const QString &id)
{
    for (const auto &m : modules) {
        if (id != m.id) continue;
        const QFileInfo dir(id == "shiguang" ? base : QDir(base).filePath("modules"));
        const QFileInfo file(QDir(dir.absoluteFilePath()).filePath(QString::fromLatin1(m.name) + ".exe"));
        if (!dir.isDir() || dir.isSymLink() || dir.isJunction() || !file.isFile() ||
            file.isSymLink() || !file.size() || file.canonicalPath() != dir.canonicalFilePath()) return {};
        return file.absoluteFilePath();
    }
    return {};
}

bool Workspaces::hasMediaEncoder() const
{
    const auto file = QFileInfo(QDir(QCoreApplication::applicationDirPath()).filePath("engines/ffmpeg/ffmpeg.exe"));
    return file.isFile() && !file.isSymLink();
}

QString Workspaces::failure(int code)
{
    switch (code) {
    case 11: return tr("无法监听本机回环地址。请检查本机网络与防护软件的限制后重试。");
    case 12: return tr("未能打开浏览器。请安装或修复 Edge、Chrome 或 Chromium 后重试。");
    case 13: return tr("工作窗口在 60 秒内没有连接。请检查浏览器是否允许访问本机地址。");
    case 14: return tr("本机服务连接中断。请检查系统网络状态后重试。");
    case 15: return tr("无法检查已有窗口。请使用当前 Windows 账户重新打开万象。");
    default: return tr("工作窗口意外退出（代码 %1）。请检查磁盘和内存，再重新打开。未保存的内容可能无法恢复。").arg(code);
    }
}

void Workspaces::update(const QString &id, const QString &phase, const QString &error)
{
    QVariantMap next{{"phase", phase}, {"error", error}};
    if (status.value(id).toMap() == next) return;
    status.insert(id, next);
    emit changed();
}

bool Workspaces::launch(const QString &id, bool dark)
{
#ifdef Q_OS_WIN
    for (const auto &m : modules) {
        if (id != m.id) continue;
        if (instances.contains(id)) return false;
        if (marker(m.name)) {
            update(id, "other");
            timer.start();
            return false;
        }
        const auto path = executable(QCoreApplication::applicationDirPath(), id);
        if (path.isEmpty()) {
            update(id, "error", tr("缺少或无法安全打开 %1.exe。请用万象完整安装包修复后重试。").arg(m.name));
            return false;
        }
        QProcess process;
        auto env = QProcessEnvironment::systemEnvironment();
        env.remove("LOCAL_TEST");
        env.remove("BILIGLOW_DEV");
        if (id == "shiguang") {
            env.insert("OMNORA_SHIGUANG", "1");
            if (verifying) {
                if (!probeDir || !probeDir->isValid()) return false;
                for (auto key : {"APPDATA", "LOCALAPPDATA", "USERPROFILE"})
                    env.insert(key, QDir::toNativeSeparators(probeDir->path()));
            }
        }
        env.remove("OMNORA_UI_PROBE");
        if (verifying) env.insert("OMNORA_UI_PROBE", "1");
        env.insert("OMNORA_THEME", dark ? "dark" : "light");
        process.setProcessEnvironment(env);
        process.setProgram(path);
        process.setWorkingDirectory(QFileInfo(path).absolutePath());
        process.setStandardOutputFile(QProcess::nullDevice());
        process.setStandardErrorFile(QProcess::nullDevice());
        qint64 pid = 0;
        if (!process.startDetached(&pid)) {
            update(id, "error", tr("Windows 未能启动 %1。请检查文件权限和应用控制记录，或修复安装。").arg(m.name));
            return false;
        }
        HANDLE handle = OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, FALSE, DWORD(pid));
        if (!handle) {
            update(id, "error", tr("无法确认 %1 的运行状态。请先检查已有窗口，再尝试重开。").arg(m.name));
            return false;
        }
        instances.insert(id, {handle, pid});
        update(id, "opening");
        timer.start();
        return true;
    }
#endif
    return false;
}

void Workspaces::poll()
{
#ifdef Q_OS_WIN
    bool active = false;
    for (const auto &m : modules) {
        const auto id = QString::fromLatin1(m.id);
        const auto phase = status.value(id).toMap().value("phase").toString();
        if (!instances.contains(id)) {
            if (marker(m.name)) {
                active = true;
                update(id, "other");
            } else if (phase == "other") update(id, "idle");
            continue;
        }
        const auto instance = instances.value(id);
        if (WaitForSingleObject(instance.handle, 0) == WAIT_TIMEOUT) {
            active = true;
            if (phase == "opening" && marker("Ready." + QString::number(instance.pid))) update(id, "running");
            continue;
        }
        DWORD code = 1;
        GetExitCodeProcess(instance.handle, &code);
        CloseHandle(instance.handle);
        instances.remove(id);
        if (code == 10) {
            active = true;
            update(id, "other");
        } else if (code == 0) {
            update(id, "idle");
        } else update(id, "error", failure(int(code)));
    }
    if (!active) timer.stop();
    else if (!timer.isActive()) timer.start();
#endif
}
