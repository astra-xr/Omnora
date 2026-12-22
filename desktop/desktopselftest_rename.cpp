#include "desktopselftest_helpers.h"
#include "controller.h"

#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QQmlApplicationEngine>
#include <QScopeGuard>
#include <QTemporaryDir>

// Part of --verify-ui, using its private settings and task store. Never read
// workstation documents, or treat a refused job or an empty result as a pass.
namespace SelfTest {
bool verifyRenameRecheck(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    auto *popup = root->findChild<QObject *>("renamePreview");
    QTemporaryDir samples;
    if (!popup || !samples.isValid()) return false;
    auto view = engine.newQObject(popup);
    const auto clean = qScopeGuard([&] { if (popup->property("visible").toBool()) invokeQml(view, "close"); });
    const QString source = samples.filePath(QStringLiteral("校订讲义.txt"));
    const QString output = samples.filePath(QStringLiteral("输出"));
    const QByteArray draft("first\r\n");
    const QByteArray revision = QByteArray::fromHex("efbbbf") + QStringLiteral("第二次校对\r\n").toUtf8();
    const auto write = [&](const QByteArray &bytes) {
        QFile file(source);
        return file.open(QIODevice::WriteOnly | QIODevice::Truncate) && file.write(bytes) == bytes.size() && file.flush();
    };
    const auto read = [](const QString &path) { QFile file(path); return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray(); };
    const auto scan = [&] {
        if (!waitForVerification([&] { return !controller.inspecting() && !popup->property("visible").toBool(); })) return false;
        return invokeQml(view, "showPreview", {engine.toScriptValue(QVariantList{source}),
                    engine.toScriptValue(QVariantMap{{"prefix", QStringLiteral("修订-")}, {"digits", "2"}, {"start", "1"}}),
                    QJSValue(output)}) && waitForVerification([&] { return view.property("applicable").toBool(); });
    };
    const auto fail = [](const char *reason) { qWarning() << "Rename reviewed copy:" << reason; return false; };
    if (!write(draft) || !scan()) return fail("initial preview");
    const auto beforeReceipt = view.property("planId").toString();
    const auto initialJobs = controller.jobs().size();
    if (beforeReceipt.isEmpty() || !write(revision) || !invokeQml(view, "submitPreview") ||
        !waitForVerification([&] { return !controller.busy() && controller.jobs().size() == initialJobs + 1; }))
        return fail("stale task did not settle");
    const auto failed = controller.jobs().constLast().toMap();
    if (failed.value("state").toString() != QStringLiteral("失败") || !failed.value("outputs").toList().isEmpty() ||
        failed.value("taskId").toString().isEmpty() || !QDir(output).entryList(QDir::AllEntries | QDir::Hidden | QDir::NoDotAndDotDot).isEmpty() ||
        read(source) != revision) return fail("obsolete plan left a result or changed the source");
    if (!scan() || beforeReceipt == view.property("planId").toString() || controller.jobs().size() != initialJobs + 1 ||
        !runTask(controller, [&] { return invokeQml(view, "submitPreview"); }, 15000))
        return fail("explicit fresh preview and confirmation");
    const auto fresh = controller.jobs().constLast().toMap();
    if (fresh.value("taskId").toString().isEmpty() || fresh.value("taskId") == failed.value("taskId") ||
        fresh.value("directory").toString().isEmpty() || read(source) != revision ||
        read(QDir(fresh.value("directory").toString()).filePath(QStringLiteral("修订-01.txt"))) != revision)
        return fail("fresh copy bytes, record, or original");
    qInfo("Rename reviewed copy verified: stale source refused with no outputs; explicit new preview creates exactly the revised copy.");
    return true;
}
} // namespace SelfTest
