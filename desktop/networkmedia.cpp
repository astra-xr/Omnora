#include "networkmedia.h"
#include "mediascratch.h"
#include <QCoreApplication>
#include <QDesktopServices>
#include <QDir>
#include <QJsonArray>
#include <QJsonDocument>
#include <QRegularExpression>

QString NetworkMedia::executable()
{
#ifdef Q_OS_WIN
    return QCoreApplication::applicationDirPath() + "/OmnoraNetworkMedia.exe";
#else
    return QCoreApplication::applicationDirPath() + "/OmnoraNetworkMedia";
#endif
}

NetworkMedia::NetworkMedia()
{
    connect(&process, &QProcess::readyReadStandardError, this, [this] { process.readAllStandardError(); });
    connect(&process, &QProcess::readyReadStandardOutput, this, [this] {
        buffer += process.readAllStandardOutput();
        while (!buffer.isEmpty()) {
            auto end = buffer.indexOf('\n');
            if ((end < 0 ? buffer.size() : end) > 1024*1024) { process.killTree(); return; }
            if (end < 0) return;
            const auto doc = QJsonDocument::fromJson(buffer.left(end));
            buffer.remove(0, end+1);
            if (!doc.isObject()) { process.killTree(); return; }
            receive(doc.object());
        }
    });
    connect(&process, &QProcess::finished, this, &NetworkMedia::disconnected);
    connect(&process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError err) {
        if (err == QProcess::FailedToStart) disconnected();
    });
}
NetworkMedia::~NetworkMedia()
{
    process.disconnect(this);
    if (process.state() != QProcess::NotRunning) {
        process.closeWriteChannel();
        if (!process.waitForFinished(1500)) process.stop();
    }
    releaseMediaScratch(std::move(scratch));
}
void NetworkMedia::disconnected()
{
    releaseMediaScratch(std::move(scratch));
    buffer.clear();
    m_action.clear();
    m_live = false;
    m_items.clear();
    m_note.clear();
    seq = 0;
    emit searchChanged();
    emit pendingChanged();
    emit failed(tr("网络媒体引擎未启动或已退出，请检查程序目录中的 OmnoraNetworkMedia。"));
}
void NetworkMedia::send(QString op, QJsonObject payload)
{
    if (pending()) { emit failed(tr("上一项操作尚未完成，请稍候。")); return; }
    m_action = op;
    emit pendingChanged();
    if (process.state() == QProcess::NotRunning) {
        scratch = std::make_unique<QTemporaryDir>();
        if (!scratch->isValid()) {
            m_action.clear();
            emit pendingChanged();
            emit failed(tr("无法建立网络媒体临时目录，请检查磁盘空间和权限。"));
            return;
        }
        auto env = QProcessEnvironment::systemEnvironment();
        for (const auto *key : {"TMP", "TEMP", "TMPDIR"}) env.insert(key, scratch->path());
        process.setProcessEnvironment(env);
        process.setProgram(executable());
        process.setArguments({"--session"});
        process.startManaged();
    }
    if (!pending()) return;
    payload["op"] = op;
    if (process.write(QJsonDocument(payload).toJson(QJsonDocument::Compact) + '\n') < 0)
        process.killTree();
}
void NetworkMedia::receive(const QJsonObject &reply)
{
    if (reply.contains("search")) {
        const auto state = reply["search"].toObject();
        const int generation = state["Seq"].toInt();
        if (seq != generation) { seq = generation; emit newSearch(); }
        m_items = state["Items"].toArray().toVariantList();
        m_note = state["Note"].toString();
        m_live = state["Live"].toBool();
        emit searchChanged();
    } else if (reply.contains("thumbnail")) {
        const auto data = reply["thumbnail"].toString();
        if (reply["seq"].toInt() == seq && data.startsWith("data:image/jpeg;base64,"))
            emit coverReady(reply["id"].toString(), data);
    } else if (pending() && reply["op"].toString() == m_action) {
        m_action.clear();
        emit pendingChanged();
        if (reply.contains("error")) emit failed(reply["error"].toString());
        else if (reply.contains("links")) emit linksReady(reply["links"].toArray().toVariantList());
        else if (reply.contains("browsers")) {
            m_browsers = reply["browsers"].toString();
            if (m_browsers.isEmpty()) m_browsers = tr("未发现 Edge、Chrome 或 Chromium");
            emit browsersChanged();
        }
    }
}
void NetworkMedia::detect() { send("detect"); }
void NetworkMedia::parse(const QString &text)
{
    if (text.size() > 100000 || text.toUcs4().size() > 50000) { emit failed(tr("每批最多 5 万字符。")); return; }
    send("parse", {{"text", text}});
}
void NetworkMedia::importTxt(const QUrl &file)
{
    if (!file.isLocalFile() || !file.host().isEmpty()) { emit failed(tr("请选择本机 TXT 文件。")); return; }
    send("import", {{"path", file.toLocalFile()}});
}
void NetworkMedia::search(const QString &text) { send("search", {{"text", text.left(256)}}); }
void NetworkMedia::more() { send("more"); }
void NetworkMedia::stop() { if (m_live) send("stop"); }
void NetworkMedia::selectHits(const QStringList &ids)
{
    send("selected", {{"seq",seq},{"ids",QJsonArray::fromStringList(ids)}});
}
void NetworkMedia::original(const QString &id)
{
    static const QRegularExpression valid("^[0-9]{8,22}$");
    if (valid.match(id).hasMatch() && !QDesktopServices::openUrl(QUrl("https://www.douyin.com/video/" + id)))
        emit failed(tr("无法打开作品页，请检查默认浏览器。"));
}
