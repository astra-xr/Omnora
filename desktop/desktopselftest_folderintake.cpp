#include "desktopselftest_helpers.h"
#include "controller.h"

#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTemporaryDir>
#include <QUrl>

namespace {
// ListView delegates and the overlay can have a different QObject parent;
// search the visual tree, and never trigger disabled/hidden controls.
QQuickItem *visibleItem(QQuickItem *parent, const QString &name)
{
    if (!parent || !parent->isVisible()) return nullptr;
    if (parent->objectName() == name) return parent;
    for (auto *child : parent->childItems())
        if (auto *found = visibleItem(child, name)) return found;
    return nullptr;
}
}

namespace SelfTest {
bool verifyFolderIntake(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir sample;
    auto *view = qobject_cast<QQuickWindow *>(root);
    if (!view || !sample.isValid()) return false;
    const auto workspace = engine.newQObject(root);
    const auto folder = sample.filePath(QStringLiteral("讲义"));
    const auto front = sample.filePath("intro.txt"), back = sample.filePath("end.txt");
    const auto first = QDir(folder).filePath("01.txt"), duplicate = QDir(folder).filePath("02.txt");
    const auto sub = QDir(folder).filePath(QStringLiteral("选读/03.txt"));
    const auto newer = QDir(folder).filePath("04.txt");
    const auto write = [](const QString &path) {
        QFile f(path);
        return f.open(QIODevice::WriteOnly | QIODevice::NewOnly) && f.write("original\r\n") == 10 && f.flush();
    };
    const auto intact = [](const QString &path) { QFile f(path); return f.open(QIODevice::ReadOnly) && f.readAll() == "original\r\n"; };
    const auto fail = [](const char *reason) { qWarning() << "Folder input self-test:" << reason; return false; };
    if (!QDir().mkpath(QFileInfo(sub).absolutePath()) || !write(front) || !write(back) ||
        !write(first) || !write(duplicate) || !write(sub)) return fail("fixture");
    const auto jobs = controller.jobs().size();
    auto window = workspace;
    if (!invokeQml(window, "showCategory", {QJSValue(QStringLiteral("全部工具"))})) return fail("catalog");
    window.setProperty("inputs", engine.newArray());
    QList<QUrl> urls;
    for (const auto &p : {front, folder, duplicate, back}) urls.append(QUrl::fromLocalFile(p));
    const auto unchanged = QStringList{front, folder, duplicate, back};
    const auto paths = [&] { return window.property("inputs").toVariant().toStringList(); };
    const auto click = [&](const char *name) {
        QQuickItem *button = nullptr;
        return waitForVerification([&]{
            button = visibleItem(view->contentItem(), QString::fromLatin1(name));
            return button && button->isEnabled();
        }) && QMetaObject::invokeMethod(button, "clicked");
    };
    if (!invokeQml(window, "addUrls", {engine.toScriptValue(urls)}) || paths() != unchanged)
        return fail("folder was not kept as a single input");
    if (!click("workspaceFolderContents") || !click("folderContentsCancel") ||
        !waitForVerification([&]{ return !visibleItem(view->contentItem(), "folderContentsCancel"); }) ||
        paths() != unchanged || controller.jobs().size() != jobs) return fail("cancel altered selection/history");
    if (!click("workspaceFolderContents") || !waitForVerification([&]{
            const auto *button = visibleItem(view->contentItem(), "folderContentsConfirm");
            return button && button->isEnabled();
        }) || !write(newer) || !click("folderContentsConfirm")) return fail("change before confirm");
    if (!waitForVerification([&]{
        const auto *notice = visibleItem(view->contentItem(), "folderContentsNotice");
        return notice && notice->property("text").toString().contains(QStringLiteral("变化"));
    }) || paths() != unchanged || controller.jobs().size() != jobs ||
        !click("folderContentsCancel") ||
        !waitForVerification([&]{ return !visibleItem(view->contentItem(), "folderContentsCancel"); }))
        return fail("changed listing was not refused");
    if (!click("workspaceFolderContents") || !click("folderContentsConfirm") ||
        !waitForVerification([&]{ return paths() == QStringList{front, first, newer, duplicate, back}; }) ||
        controller.jobs().size() != jobs) return fail("fresh selection not applied in place");
    if (!click("workspaceUndoFolderContents") ||
        !waitForVerification([&]{ return paths() == unchanged; }) || controller.jobs().size() != jobs ||
        visibleItem(view->contentItem(), "workspaceUndoFolderContents")) return fail("single undo did not restore the unchanged original queue");
    for (const auto &p : {front, back, first, duplicate, sub, newer}) if (!intact(p)) return fail("source changed");
    qInfo("Folder intake verified: cancel and obsolete list preserved the queue; fresh top-level selection replaced only the folder, preserved an existing path and did not start a task. Undo restored the original order.");
    return true;
}
} // namespace SelfTest
