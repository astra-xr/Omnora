#include "controller.h"
#include "desktopselftest_helpers.h"

#include <QDir>
#include <QFile>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QTemporaryDir>

namespace SelfTest {
bool verifyTaskDrafts(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                      const std::function<bool(const QString &)> &capture)
{
    QTemporaryDir dir;
    const auto fail = [](const char *step) {
        qWarning() << "Task draft check failed:" << step;
        return false;
    };
    auto window = engine.newQObject(root);
    auto *list = root->findChild<QObject *>("historyList");
    auto *draft = root->findChild<QObject *>("taskDraftDialog");
    auto *run = root->findChild<QQuickItem *>("runSelectedTool");
    auto *output = root->findChild<QObject *>("outputDirectory");
    if (!dir.isValid() || !list || !draft || !run || !output) return fail("controls");
    auto rows = engine.newQObject(list->findChild<QQuickItem *>("taskHistoryRows"));
    auto dialog = engine.newQObject(draft);
    auto *apply = draft->findChild<QQuickItem *>("applyTaskDraft");
    const auto click = [](QQuickItem *button) {
        return button && button->isEnabled() && button->isVisible() && QMetaObject::invokeMethod(button, "clicked");
    };
    const auto button = [&](const char *name) { return click(draft->findChild<QQuickItem *>(name)); };
    const auto inputs = [&]() { return window.property("inputs").toVariant().toList(); };
    const auto select = [&](const QVariantList &paths) { window.setProperty("inputs", engine.toScriptValue(paths)); };
    const auto first = dir.filePath(QStringLiteral("第一份.txt"));
    const auto other = dir.filePath("other.txt");
    const auto last = dir.filePath("last.txt");
    const auto next = dir.filePath("next.txt");
    const auto wrong = dir.filePath("wrong.bin");
    for (const auto &path : {first, other, last, next, wrong}) {
        QFile file(path);
        if (!file.open(QIODevice::NewOnly | QIODevice::WriteOnly) || file.write(path == first ? "A" : "B") != 1)
            return fail("fixture");
    }
    select({first, other, last});
    output->setProperty("text", dir.filePath("old"));
    if (!invokeQml(window, "reopenTool", {QJSValue("text.join_with_index")}) ||
        !invokeQml(window, "setParam", {QJSValue("blank_line"), QJSValue("true")}) ||
        !runTask(controller, [&] { return click(run); })) return fail("initial batch");
    const auto completed = controller.jobs();
    const auto id = completed.last().toMap().value("taskId").toString();
    const auto destination = dir.filePath("new");
    output->setProperty("text", destination);
    if (!controller.draftTaskIds().contains(id) ||
        !invokeQml(window, "setParam", {QJSValue("blank_line"), QJSValue("false")})) return fail("capture");
    const auto open = [&] {
        if (!invokeQml(window, "showTasks")) return false;
        list->setProperty("stateFilter", 7);
        list->setProperty("query", id);
        QQuickItem *trigger = nullptr;
        if (!waitForVerification([&] {
            auto *item = rows.property("itemAtIndex").callWithInstance(rows, {QJSValue(0)}).toQObject();
            if (!item || rows.property("count").toInt() != 1) return false;
            trigger = item->findChild<QQuickItem *>("openTaskDraft");
            return trigger && trigger->isVisible();
        }, 2500)) return false;
        return click(trigger) && waitForVerification([&] { return draft->property("opened").toBool(); }, 2000) &&
               dialog.property("sourceId").toString() == id;
    };
    const QVariantList current{next, last};
    select({next, wrong});
    if (!open() || !apply || apply->isEnabled() || !invokeQml(dialog, "close") ||
        inputs() != QVariantList{next, wrong} || controller.jobs() != completed)
        return fail("incompatible workspace / cancel");
    select(current);
    if (!open() || dialog.property("originals").toBool() || !click(apply) || controller.jobs() != completed ||
        inputs() != current || window.property("page").toString() != "tool" ||
        window.property("params").property("blank_line").toString() != "true" ||
        !window.property("workspaceJobId").toString().isEmpty() || output->property("text") != destination)
        return fail("swap in another batch without starting it or restoring output");
    if (!open() || !button("draftOriginals") || !capture("13-task-draft") ||
        !QFile::rename(other, other + ".gone") || !click(apply) || !dialog.property("visible").toBool() ||
        dialog.property("notice").toString().isEmpty() || inputs() != current || controller.jobs() != completed ||
        !button("recheckTaskDraft") || apply->isEnabled()) return fail("stale original refusal");
    const auto pick = [&](const QString &path, bool checked) {
        return invokeQml(dialog, "pick", {QJSValue(path), QJSValue(checked)});
    };
    if (!pick(other, false) || !pick(first, false) || apply->isEnabled() || !pick(first, true) ||
        !click(apply) || inputs() != QVariantList{first, last} || controller.jobs() != completed ||
        !runTask(controller, [&] { return click(run); })) return fail("explicit subset, order, count and run");
    const auto copy = controller.jobs().last().toMap();
    QFile merged(QDir(copy.value("directory").toString()).filePath("merged.txt"));
    if (copy.value("taskId").toString() == id || !merged.open(QIODevice::ReadOnly) || merged.readAll() != "A\n\nB\n" ||
        !QDir(destination).exists()) return fail("new job or output");
    select({});
    if (!open() || !button("draftWorkspace") || !click(apply) || run->isEnabled() || !inputs().isEmpty() ||
        controller.jobs().size() != completed.size() + 1) return fail("parameters before files");
    qInfo("Task drafts verified: filtered session history, changed and incompatible inputs, subset order, later import, new outputs only on explicit run.");
    return true;
}
} // namespace SelfTest
