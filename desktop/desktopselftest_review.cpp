#include "desktopselftest_helpers.h"
#include "controller.h"

#include <QClipboard>
#include <QKeyEvent>
#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QPointer>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTemporaryDir>

namespace {
QQuickItem *buttonOf(QQuickItem *item, const QString &name)
{
    if (!item || !item->isVisible()) return nullptr;
    if (item->objectName() == name && item->isEnabled()) return item;
    for (auto *child : item->childItems())
        if (auto *result = buttonOf(child, name)) return result;
    return nullptr;
}

QByteArray readFile(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
}

bool writeFile(const QString &path, const QByteArray &data)
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write(data) == data.size();
}
}

namespace SelfTest {
static bool clickWhenReady(QQuickWindow *surface, const char *name)
{
    return waitForVerification([&] {
        auto *button = buttonOf(surface->contentItem(), QLatin1String(name));
        return button && QMetaObject::invokeMethod(button, "clicked");
    }, 7000);
}

// Use the real queue and job worker after reading the split results. Reviewing
// a suspect series must neither silently reorder it nor submit a job.
static bool verifyReassembly(QQmlApplicationEngine &engine, QQuickWindow *surface, Controller &controller,
                             const QTemporaryDir &fixture, const QString &a, const QString &b,
                             const QByteArray &expected)
{
    auto window = engine.newQObject(surface);
    const auto count = controller.jobs().size();
    const auto one = fixture.filePath("note-01.md");
    const auto three = fixture.filePath("note-03.md");
    const auto duplicate = fixture.filePath("note-3.md");
    if (!writeFile(one, "first") || !writeFile(three, "third") || !writeFile(duplicate, "alternate") ||
        !invokeQml(window, "reopenTool", {QJSValue("doc.join_markdown")}) ||
        window.property("selected").property("id").toString() != "doc.join_markdown") return false;

    const QVariantList initial{three, one, duplicate};
    const auto queued = [&] { return window.property("inputs").toVariant().toList(); };
    const auto click = [&](const char *name) { return clickWhenReady(surface, name); };
    window.setProperty("inputs", engine.toScriptValue(initial));
    if (!click("workspaceInputOrder")) return false;
    auto *review = surface->findChild<QObject *>("inputOrderReview");
    if (!review || !waitForVerification([&] { return review->property("opened").toBool(); })) return false;
    const auto sequence = engine.newQObject(review).property("sequence");
    if (sequence.property("gaps").toInt() != 1 || sequence.property("duplicates").toInt() != 1 ||
        !click("inputSequenceToggle") || !review->property("showingSequence").toBool() ||
        !click("inputSequenceToggle") || !click("cancelInputOrder") ||
        !waitForVerification([&] { return !review->property("visible").toBool(); }) ||
        queued() != initial || controller.jobs().size() != count) return false;
    window.setProperty("inputs", engine.toScriptValue(QVariantList{b, a}));
    if (!click("workspaceInputOrder") || !click("confirmInputOrder") ||
        !waitForVerification([&] { return !review->property("visible").toBool(); }) ||
        queued() != QVariantList{a, b} || controller.jobs().size() != count ||
        !invokeQml(window, "setParam", {QJSValue("reassemble"), QJSValue("true")}) ||
        !runTask(controller, [&] { return invokeQml(window, "submitSelected"); }, 25000)) return false;
    const auto outputs = controller.resultItems(int(count));
    const auto path = outputs.value(0).toMap().value("path").toString();
    return outputs.size() == 1 && QFileInfo(path).fileName() == "joined.md" &&
           readFile(path) == expected && readFile(a) + readFile(b) == expected;
}

// A chapter must be readable from the actual committed task, not only
// splittable by the worker. Exercise real keyboard focus and UTF-16 offsets.
static bool verifyNotebook(QQmlApplicationEngine &engine, QQuickWindow *surface,
                           Controller &controller, const QTemporaryDir &fixture)
{
    auto *destination = surface->findChild<QObject *>("outputDirectory");
    auto *viewerObject = surface->findChild<QObject *>("documentViewer");
    auto *resultsObject = surface->findChild<QObject *>("taskResults");
    if (!destination || !viewerObject || !resultsObject) return false;
    auto window = engine.newQObject(surface);
    auto viewer = engine.newQObject(viewerObject);
    auto results = engine.newQObject(resultsObject);
    const auto source = fixture.filePath(QStringLiteral("复习笔记.md"));
    const auto first = QByteArray::fromHex("efbbbf") +
        QStringLiteral("## 讲义\r\n📄\n~~~\n## 不拆分\n~~~\n### TLB 命中\r\n正文\n").toUtf8();
    const auto second = QStringLiteral("## 练习题\n无末尾换行").toUtf8();
    if (!writeFile(source, first + second) ||
        !destination->setProperty("text", fixture.path()) ||
        !invokeQml(window, "reopenTool", {QJSValue("doc.split_markdown")})) return false;
    window.setProperty("inputs", engine.toScriptValue(QVariantList{source}));
    if (!invokeQml(window, "setParam", {QJSValue("level"), QJSValue("2")}) ||
        !runTask(controller, [&] { return invokeQml(window, "submitSelected"); }, 25000)) return false;
    const int index = int(controller.jobs().size()) - 1;
    const auto outputs = controller.resultItems(index);
    if (outputs.size() != 2) return false;
    const auto a = outputs.first().toMap().value("path").toString();
    const auto b = outputs.last().toMap().value("path").toString();
    const auto dir = controller.jobs().last().toMap().value("directory").toString();
    const auto visible = [&](const char *name) { return buttonOf(surface->contentItem(), QLatin1String(name)); };
    if (readFile(a) != first || readFile(b) != second ||
        !invokeQml(results, "showJob", {QJSValue(index), QJSValue(dir)}) ||
        !waitForVerification([&] { return results.property("opened").toBool(); }) ||
        !invokeQml(results, "choose", {QJSValue(a), true}) ||
        !invokeQml(results, "choose", {QJSValue(b), true}) ||
        !waitForVerification([&] {
            auto *button = visible("taskResultsReadSelected");
            return button && QMetaObject::invokeMethod(button, "clicked");
        }) || !waitForVerification([&] {
            return viewer.property("ready").toBool() && viewer.property("requested").toString() == a;
        }, 25000)) return false;
    viewer.setProperty("outlineOpen", true);
    if (!waitForVerification([&] { return visible("viewerOutlineFilter") != nullptr; })) return false;
    auto *filter = visible("viewerOutlineFilter");
    const auto text = viewer.property("section").property("text").toString();
    const auto offset = text.indexOf(QStringLiteral("▍TLB 命中"));
    if (offset <= 0 || !filter->setProperty("text", QStringLiteral("命中 ｔｌｂ")) ||
        !waitForVerification([&] {
            auto *list = visible("viewerOutlineList");
            return list && list->property("count").toInt() == 1;
        })) return false;
    filter->forceActiveFocus();
    QKeyEvent key(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier);
    QCoreApplication::sendEvent(surface, &key);
    if (!waitForVerification([&] { return viewer.property("outlineOffset").toInt() == offset; }) ||
        !invokeQml(viewer, "stepFile", {1}) || !waitForVerification([&] {
            return viewer.property("ready").toBool() && viewer.property("requested").toString() == b;
        }, 25000) || !filter->property("text").toString().isEmpty() ||
        !clickWhenReady(surface, "viewerHistoryBack") || !waitForVerification([&] {
            return viewer.property("ready").toBool() && viewer.property("requested").toString() == a &&
                   viewer.property("outlineOffset").toInt() == offset && !viewer.property("waiting").toBool();
        }, 25000) || !clickWhenReady(surface, "viewerHistoryForward") || !waitForVerification([&] {
            return viewer.property("ready").toBool() && viewer.property("requested").toString() == b &&
                   !viewer.property("waiting").toBool();
        }, 25000) || !invokeQml(viewer, "close") ||
        !waitForVerification([&] { return results.property("opened").toBool(); }) ||
        !invokeQml(results, "close") || !waitForVerification([&] { return !results.property("visible").toBool(); }) ||
        controller.jobs().size() != index + 1 || readFile(source) != first + second) return false;
    qInfo("Notebook verified: exact Markdown sections, selected results, keyboard outline, back and forward.");
    if (!verifyReassembly(engine, surface, controller, fixture, a, b, first + second) ||
        readFile(source) != first + second || readFile(a) != first || readFile(b) != second) return false;
    qInfo("Sequence hints verified: gap, duplicate, cancel, natural order, byte-exact Markdown reassembly.");
    return true;
}

bool verifyReviewWorkflow(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    const auto fail = [](const char *step) { qWarning() << "Review workflow:" << step; return false; };
    auto *surface = qobject_cast<QQuickWindow *>(root);
    auto *output = root->findChild<QObject *>("outputDirectory");
    auto *resultObject = root->findChild<QObject *>("taskResults");
    auto *comparisonObject = root->findChild<QObject *>("taskComparison");
    auto *viewerObject = root->findChild<QObject *>("documentViewer");
    auto *editorObject = root->findChild<QObject *>("flowEditor");
    auto *preflightObject = root->findChild<QObject *>("editorFlowPreview");
    QTemporaryDir fixture;
    if (!fixture.isValid() || !surface || !output || !resultObject || !viewerObject ||
            !comparisonObject || !editorObject || !preflightObject)
        return fail("entry points");
    auto window = engine.newQObject(root);
    auto results = engine.newQObject(resultObject);
    auto comparison = engine.newQObject(comparisonObject);
    auto viewer = engine.newQObject(viewerObject);
    auto editor = engine.newQObject(editorObject);
    auto preflight = engine.newQObject(preflightObject);
    const auto call = [](const QJSValue &item, const char *method, const QJSValueList &args = {}) {
        return item.property(QLatin1String(method)).callWithInstance(item, args);
    };
    const auto press = [&](const char *name) { return clickWhenReady(surface, name); };
    const auto list = [](const QJSValue &item, const char *name) {
        return item.property(QLatin1String(name)).toVariant().toList();
    };

    if (!verifyNotebook(engine, surface, controller, fixture)) return fail("notebook workflow");
    const auto previous = fixture.filePath(QStringLiteral("旧原件-private-fixture.txt"));
    const auto current = fixture.filePath(QStringLiteral("新原件-private-fixture.txt"));
    const auto destination = fixture.filePath("private-destination");
    QByteArray originals[2], expected[2];
    for (int side = 0; side < 2; ++side) {
        originals[side] = expected[side] = QByteArray::fromHex("efbbbf");
        for (int line = 1; line <= 24; ++line) {
            auto text = "stable row " + QByteArray::number(line);
            if (line == 3 || line == 18)
                text = QStringLiteral("第%1处 %2").arg(line).arg(side ? QStringLiteral("新值") : QStringLiteral("旧值")).toUtf8();
            originals[side] += text + (line % 3 == 1 ? "\r\n" : line % 3 == 2 ? "\n" : "\r");
            expected[side] += text + "\r\n";
        }
    }
    if (!writeFile(previous, originals[0]) || !writeFile(current, originals[1]) ||
        !QDir().mkpath(destination) || !output->setProperty("text", destination))
        return fail("fixture inputs and destination");
    QString paths[2], ids[2];
    int indices[2]{-1, -1};
    const auto jobsBefore = controller.jobs().size();
    for (int side = 0; side < 2; ++side) {
        if (!invokeQml(window, "reopenTool", {QJSValue("text.normalize_newlines")}))
            return fail("new tool editor");
        window.setProperty("inputs", engine.toScriptValue(QVariantList{side ? current : previous}));
        if (!invokeQml(window, "setParam", {QJSValue("ending"), QJSValue("CRLF")}) ||
            !runTask(controller, [&] { return invokeQml(window, "submitSelected"); }, 24000))
            return fail("normalization through actual tool editor");
        indices[side] = int(controller.jobs().size() - 1);
        const auto job = controller.jobs().value(indices[side]).toMap();
        const auto outputs = controller.resultItems(indices[side]);
        if (outputs.size() != 1) return fail("one new output per explicit job");
        paths[side] = outputs.first().toMap().value("path").toString();
        ids[side] = job.value("taskId").toString();
        if (readFile(paths[side]) != expected[side] || ids[side].isEmpty())
            return fail("byte-exact normalized copy and BOM");
    }

    const auto resultDirectory = controller.jobs().value(indices[1]).toMap().value("directory").toString();
    if (!invokeQml(results, "showJob", {QJSValue(indices[1]), QJSValue(resultDirectory)}) ||
        !waitForVerification([&] { return results.property("opened").toBool(); }) ||
        !press("openTaskComparison") ||
        !waitForVerification([&] { return comparison.property("opened").toBool(); }) ||
        comparison.property("firstId").toString() != ids[0] || comparison.property("secondId").toString() != ids[1])
        return fail("actual task comparison origin");
    const QString relative = QStringLiteral("normalized-newlines.txt");
    const auto pairs = controller.taskDocumentPairs(ids[0], ids[1]).value("pairs").toList();
    if (pairs.size() != 1 || paths[0] == paths[1] || expected[0].size() != expected[1].size() ||
        pairs.first().toMap().value("relativeName").toString() != relative ||
        !call(comparison, "selectDocumentPair", {QJSValue(relative)}).toBool() ||
        !press("taskComparisonReadPair") ||
        !waitForVerification([&] {
            return viewerObject->property("visible").toBool() && !comparisonObject->property("visible").toBool() &&
                viewer.property("ready").toBool() && viewer.property("requested").toString() == paths[0];
        }, 24000) || list(viewer, "choices") != QVariantList{paths[0], paths[1]})
        return fail("same-size pair checked and opened in old/new order");
    if (!call(viewer, "openTextComparison").toBool())
        return fail("open text comparison for two task outputs");
    QPointer<QObject> diffObject;
    if (!waitForVerification([&] {
        diffObject = root->findChild<QObject *>("viewerTextCompare");
        return diffObject && diffObject->property("opened").toBool();
    })) return fail("actual text comparison modal");
    auto diff = engine.newQObject(diffObject);
    if (!call(diff, "selectPair", {QJSValue(0), QJSValue(1)}).toBool() ||
        !call(diff, "startComparison").toBool() ||
        !waitForVerification([&] {
            return diffObject && diff.property("report").property("added").toInt() == 2 &&
                   diff.property("report").property("removed").toInt() == 2 &&
                   diff.property("visibleHunks").property("length").toInt() == 2;
        }, 22000))
        return fail("two actual changes calculated from the outputs");
    const int firstHunk = diff.property("activeVisibleHunk").toInt();
    if (!press("viewerTextCompareChangesOnly") || !waitForVerification([&] {
            const auto rows = list(diff, "visibleRows");
            int changed = 0;
            for (const auto &value : rows) {
                const auto kind = value.toMap().value("kind").toString();
                if (kind == "equal") return false;
                if (kind == "insert" || kind == "delete") ++changed;
            }
            return diff.property("onlyChanges").toBool() && changed == 4;
        }) || firstHunk <= 0 || !press("viewerTextCompareNextHunk") ||
        diff.property("activeVisibleHunk").toInt() <= firstHunk)
        return fail("hide unchanged context and navigate displayed differences");
    if (!invokeQml(diff, "close") ||
        !waitForVerification([&] { return !diffObject || !diffObject->property("visible").toBool(); }) ||
        !invokeQml(viewer, "close") ||
        !waitForVerification([&] { return comparison.property("opened").toBool() && results.property("visible").toBool(); }) ||
        comparison.property("firstId").toString() != ids[0] || comparison.property("secondId").toString() != ids[1] ||
        !invokeQml(comparison, "close") || !invokeQml(results, "close"))
        return fail("return to the same task pair");

    const QVariantList nodes{
        QVariantMap{{"id", "private-node-marker"}, {"kind", "filter"}, {"from", QStringList{"input"}},
                    {"extensions", QStringList{"txt"}}},
        QVariantMap{{"id", "photo-only"}, {"kind", "filter"}, {"from", QStringList{"input"}},
                    {"extensions", QStringList{"png"}}},
        QVariantMap{{"id", "local-hashes"}, {"kind", "tool"}, {"tool", "file.hash"},
                    {"from", QStringList{"private-node-marker"}}},
        QVariantMap{{"id", "photo-tool"}, {"kind", "tool"}, {"tool", "image.convert"},
                    {"from", QStringList{"photo-only"}}}
    };
    const auto graph = QString::fromUtf8(QJsonDocument::fromVariant(QVariantMap{{"version", 1}, {"nodes", nodes}})
                                       .toJson(QJsonDocument::Compact));
    if (!invokeQml(editor, "show", {engine.toScriptValue(QVariantList{previous}), QJSValue(destination)}) ||
        !invokeQml(editor, "load", {QJSValue(graph)}) ||
        !invokeQml(editor, "startPlan", {QJSValue(""), QJSValue(true)}) ||
        !waitForVerification([&] { return preflight.property("ready").toBool(); }, 22000) ||
        list(preflight, "rows").size() != 4)
        return fail("real branching preflight");
    const auto snapshot = preflight.property("snapshot").toString();
    auto *search = buttonOf(surface->contentItem(), QStringLiteral("workflowPreviewSearch"));
    if (!search || !search->setProperty("text", "private-node-marker") ||
        !waitForVerification([&] {
            auto *rows = preflightObject->findChild<QObject *>("flowPreviewRows");
            return rows && rows->property("count").toInt() == 1 && list(preflight, "rows").size() == 4;
        }) || snapshot.size() != 64 || preflight.property("snapshot").toString() != snapshot)
        return fail("display-only node search");
    if (!press("openWorkflowPreviewSummary") || !waitForVerification([&] {
            auto *popup = root->findChild<QObject *>("workflowPreviewAnonymousSummary");
            return popup && popup->property("opened").toBool();
        }))
        return fail("explicit review of anonymous workflow counts");
    const auto summary = preflight.property("reviewedSummary").property("text").toString();
    if (summary.isEmpty() || summary.contains("private-node-marker") || summary.contains("private-destination") ||
        summary.contains("private-fixture") || summary.contains(snapshot) || !summary.contains(QStringLiteral("预演")))
        return fail("reviewed summary excludes private strings");
    if (QGuiApplication::platformName() == "offscreen") {
        // Only the isolated virtual clipboard. Never read or overwrite a
        // real desktop clipboard as part of a manually invoked self-test.
        const auto clipboardBefore = QGuiApplication::clipboard()->text();
        if (!press("copyWorkflowPreviewSummary"))
            return fail("explicit anonymous review copy button");
        const auto copied = QGuiApplication::clipboard()->text();
        QGuiApplication::clipboard()->setText(clipboardBefore);
        if (copied != summary)
            return fail("copied text exactly matches the reviewed statistics");
    }
    if (controller.jobs().size() != jobsBefore + 2 || readFile(previous) != originals[0] ||
        readFile(current) != originals[1] || readFile(paths[0]) != expected[0] || readFile(paths[1]) != expected[1])
        return fail("the only jobs were explicit conversions, original bytes unchanged");
    qInfo("Review workflow verified: byte-exact newline copies, checked same-name task pair, real difference navigation, display-only preflight and anonymous counts.");
    return true;
}
}
