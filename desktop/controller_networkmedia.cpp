#include "controller.h"
#include <QCryptographicHash>
#include <QDir>
#include <QJsonArray>
#include <QRegularExpression>

namespace {
QString identity(const QString &link)
{
    return QString::fromLatin1(QCryptographicHash::hash(link.toUtf8(), QCryptographicHash::Sha256).toHex());
}
}

QVariantMap Controller::submitNetworkMedia(const QVariantList &entries, bool compat, QString output)
{
    output = QDir::fromNativeSeparators(output.trimmed());
    if (output.isEmpty() || !QDir::isAbsolutePath(output) || output.startsWith("//"))
        return {{"message", tr("请选择本机的保存目录。")}};
    output = QDir::cleanPath(output);
    if (entries.isEmpty() || entries.size() > 100)
        return {{"message", tr("每次请选择 1 至 100 个作品。")}};
    QSet<QString> seen;
    int active = mediaAdmissions.size();
    for (const auto &item : std::as_const(mediaAdmissions))
        seen.insert(identity(item.value("params").toObject().value("link").toString()));
    for (const auto &v : std::as_const(m_jobs)) {
        const auto row = v.toMap();
        if (!row.contains("mediaKey")) continue;
        const auto state = row.value("state").toString();
        const bool running = state == "运行中" || state == "等待";
        if (running) ++active;
        if (running || (state == "完成" && row.value("commitRoot").toString() == output)) {
            seen.insert(row.value("mediaKey").toString());
            if (!row.value("mediaID").toString().isEmpty())
                seen.insert(identity("https://www.douyin.com/video/" + row.value("mediaID").toString()));
        }
    }
    static const QRegularExpression linkPattern(
        R"(^https://(?:www\.douyin\.com/video/[0-9]{8,22}|v\.(?:ies)?douyin\.com/[a-zA-Z0-9_-]{2,96}/)$)");
    QStringList links;
    for (const auto &v : entries) {
        const auto link = v.toMap().value("URL").toString();
        if (!linkPattern.match(link).hasMatch()) return {{"message", tr("作品链接无效，请重新识别。")}};
        const auto key = identity(link);
        if (!seen.contains(key)) { seen.insert(key); links.append(link); }
    }
    if (links.isEmpty()) return {{"message", tr("所选作品已排队或已保存，未重复下载。")}};
    if (active + links.size() > 200) return {{"message", tr("网络媒体队列最多 200 项，请等待部分任务结束。")}};
    const bool idle = mediaAdmissions.isEmpty();
    for (const auto &link : links) {
        mediaAdmissions.enqueue({{"tool", "network.douyin"}, {"inputs", QJsonArray{}},
            {"params", QJsonObject{{"link", link}, {"compat", compat}}},
            {"output", output}, {"_mediaProject", m_activeProject}});
    }
    if (idle) admitNetworkMedia();
    return {{"accepted", links.size()},
            {"message", tr("已接收 %1 项，跳过 %2 项。").arg(links.size()).arg(entries.size()-links.size())}};
}

// Yield between ledger writes so a large paste does not monopolize Quick's event loop.
void Controller::admitNetworkMedia()
{
    if (mediaAdmissions.isEmpty()) return;
    auto request = mediaAdmissions.head();
    const auto link = request.value("params").toObject().value("link").toString();
    const auto title = tr("抖音视频 · ") + link.split('/', Qt::SkipEmptyParts).last();
    enqueue(request, title);
    mediaAdmissions.dequeue();
    if (!mediaAdmissions.isEmpty())
        QTimer::singleShot(0, this, &Controller::admitNetworkMedia);
}

void Controller::startNetworkMedia(WorkerSlot &slot)
{
    QJsonArray saved;
    for (const auto &v : std::as_const(m_jobs)) {
        const auto row = v.toMap();
        const auto id = row.value("mediaID").toString();
        if (!id.isEmpty() && row.value("state") == "完成" &&
            row.value("commitRoot").toString() == slot.request.value("output").toString())
            saved.append(id);
    }
    slot.request["saved"] = saved;
    slot.worker.setProgram(NetworkMedia::executable());
    slot.worker.setArguments({"--download"});
    auto env = QProcessEnvironment::systemEnvironment();
    for (const auto *key : {"TMP", "TEMP", "TMPDIR"}) env.insert(key, slot.temp->path());
    slot.worker.setProcessEnvironment(env);
    slot.worker.startManaged();
}

void Controller::attachMediaInfo(QVariantMap &row, const QJsonObject &request)
{
    row["mediaKey"] = identity(request.value("params").toObject().value("link").toString());
}
