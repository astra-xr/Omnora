#include "desktopselftest_helpers.h"
#include "controller.h"

#include <QDir>
#include <QDebug>
#include <QFile>
#include <QPointer>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QScopeGuard>
#include <QTemporaryDir>

namespace {
QQuickItem *shownItem(QQuickItem *item, const QString &name)
{
    if (!item || !item->isVisible()) return nullptr;
    if (item->objectName() == name && item->isEnabled()) return item;
    for (auto *child : item->childItems())
        if (auto *found = shownItem(child, name)) return found;
    return nullptr;
}

QByteArray dataAt(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
}
}

namespace SelfTest {
bool verifyResultReading(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                         const std::function<bool(const QString &)> &capture)
{
    const auto fail = [](const char *step) { qWarning() << "Result reading:" << step; return false; };
    auto *surface = qobject_cast<QQuickWindow *>(root);
    auto *resultObject = root->findChild<QObject *>("taskResults");
    auto *viewerObject = root->findChild<QObject *>("documentViewer");
    QTemporaryDir fixtures;
    if (!surface || !resultObject || !viewerObject || !fixtures.isValid()) return fail("fixture setup");
    auto window = engine.newQObject(root);
    auto results = engine.newQObject(resultObject);
    auto viewer = engine.newQObject(viewerObject);
    const auto originalInputs = window.property("inputs");
    const auto originalTaskPanel = window.property("taskCenterExpanded");
    const auto restore = qScopeGuard([&] {
        if (viewerObject->property("visible").toBool()) invokeQml(viewer, "close");
        if (resultObject->property("visible").toBool()) invokeQml(results, "close");
        window.setProperty("inputs", originalInputs);
        window.setProperty("taskCenterExpanded", originalTaskPanel);
        invokeQml(window, "showCategory", {QJSValue(QStringLiteral("常用"))});
    });
    const auto press = [&](const char *name) {
        auto *item = shownItem(surface->contentItem(), QLatin1String(name));
        return item && QMetaObject::invokeMethod(item, "clicked");
    };
    const auto call = [](const QJSValue &item, const char *method, const QJSValueList &args = {}) {
        return item.property(QLatin1String(method)).callWithInstance(item, args);
    };

    const auto source = fixtures.filePath(QStringLiteral("阅读资料.csv"));
    const auto target = fixtures.filePath("results");
    const auto original = QStringLiteral("日期,备注\r\n1,旧值\r\n2,中间\r\n3,新值\r\n").toUtf8();
    {
        QFile file(source);
        if (!QDir().mkpath(target) || !file.open(QIODevice::WriteOnly | QIODevice::NewOnly) ||
            file.write(original) != original.size())
            return fail("real CSV source");
    }
    window.setProperty("inputs", engine.toScriptValue(QVariantList{source}));
    if (!invokeQml(window, "showCategory", {QJSValue(QStringLiteral("全部工具"))}))
        return fail("workspace category");
    if (!waitForVerification([&] { return press("workspaceInputPreview"); }))
        return fail("workspace document row preview button");
    if (!waitForVerification([&] { return viewerObject->property("visible").toBool() &&
        viewer.property("ready").toBool() && viewer.property("requested").toString() == source; }, 25000))
        return fail("workspace row opens the actual document viewer");
    if (!invokeQml(viewer, "close") ||
        !waitForVerification([&] { return !viewerObject->property("visible").toBool(); }))
        return fail("close workspace document preview");
    if (!runTask(controller, [&] {
        return !controller.submit("data.csv_split_rows", {source}, {{"rows_per_part", "1"},
                    {"encoding", QStringLiteral("UTF-8")}, {"delimiter", QStringLiteral("逗号")}}, target).isEmpty();
    }, 30000))
        return fail("real split job");
    const int index = int(controller.jobs().size()) - 1;
    const auto job = controller.jobs().value(index).toMap();
    const auto outputs = controller.resultItems(index);
    if (outputs.size() != 3) return fail("three real CSV outputs");
    const auto first = outputs.at(0).toMap().value("path").toString();
    const auto third = outputs.at(2).toMap().value("path").toString();
    const auto firstText = dataAt(first), thirdText = dataAt(third);
    const auto taskCount = controller.jobs().size();
    if (firstText.isEmpty() || thirdText.isEmpty() ||
        !invokeQml(results, "showJob", {QJSValue(index), QJSValue(job.value("directory").toString())}) ||
        !waitForVerification([&] { return results.property("opened").toBool(); }))
        return fail("task result dialog");
    results.setProperty("query", QJSValue("part-"));
    if (!invokeQml(results, "choose", {QJSValue(third), QJSValue(true)}) ||
        !invokeQml(results, "choose", {QJSValue(first), QJSValue(true)}) ||
        !waitForVerification([&] { return press("taskResultsReadSelected"); }) ||
        !waitForVerification([&] {
            return viewerObject->property("visible").toBool() && !results.property("visible").toBool() &&
                viewer.property("ready").toBool() && viewer.property("requested").toString() == first;
        }, 25000))
        return fail("open selected results in committed task order");
    const auto tabs = viewer.property("choices");
    if (tabs.property("length").toInt() != 2 || tabs.property(quint32(0)).toString() != first ||
        tabs.property(quint32(1)).toString() != third ||
        !call(viewer, "openTextComparison").toBool())
        return fail("choose two real results for source comparison");

    QPointer<QObject> compare;
    if (!waitForVerification([&] {
            compare = root->findChild<QObject *>("viewerTextCompare");
            return compare && compare->property("opened").toBool();
        }))
        return fail("comparison dialog");
    auto dialog = engine.newQObject(compare);
    if (!call(dialog, "selectPair", {QJSValue(0), QJSValue(1)}).toBool() ||
        !call(dialog, "startComparison").toBool() ||
        !waitForVerification([&] {
            return compare && dialog.property("report").property("kind").toString() == "raw-text-lines";
        }, 25000))
        return fail("real worker comparison");
    const auto diff = dialog.property("report").toVariant().toMap();
    const auto rows = dialog.property("rows").toVariant().toList();
    bool removed = false, inserted = false;
    for (const auto &value : rows) {
        const auto row = value.toMap();
        const auto text = row.value("text").toString();
        removed |= row.value("kind") == "delete" && row.value("oldLine").toInt() == 2 &&
            text.contains(QStringLiteral("旧值"));
        inserted |= row.value("kind") == "insert" && row.value("newLine").toInt() == 2 &&
            text.contains(QStringLiteral("新值"));
    }
    if (!removed || !inserted || diff.value("added").toInt() != 1 || diff.value("removed").toInt() != 1 ||
        !capture("document-source-comparison") || !invokeQml(dialog, "close") ||
        !waitForVerification([&] { return !compare || !compare->property("visible").toBool(); }) ||
        !invokeQml(viewer, "close") ||
        !waitForVerification([&] { return results.property("opened").toBool(); }, 15000) ||
        results.property("query").toString() != "part-" ||
        results.property("selected").property("length").toInt() != 2 ||
        results.property("selected").property(quint32(0)).toString() != third ||
        results.property("selected").property(quint32(1)).toString() != first)
        return fail("line delta, return to same filter and checked selection");
    if (controller.jobs().size() != taskCount || window.property("inputs").property("length").toInt() != 1 ||
        window.property("inputs").property(quint32(0)).toString() != source ||
        dataAt(source) != original || dataAt(first) != firstText || dataAt(third) != thirdText)
        return fail("read-only trip keeps inputs, original bytes and task queue");
    qInfo("Result reading verified: workspace preview, checked real outputs in original order, actual line delta and restored result selection.");
    return true;
}
}
