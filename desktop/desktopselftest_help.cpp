#include "controller.h"
#include "desktopselftest_helpers.h"

#include <QDebug>
#include <QQmlApplicationEngine>
#include <QSet>
#include <QUrl>
#include <algorithm>

namespace SelfTest {
bool verifyToolHelp(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    const auto fail = [](const char *step) {
        qWarning("Tool help verification failed: %s", step);
        return false;
    };
    const auto catalog = controller.tools();
    if (catalog.isEmpty()) return fail("catalog unavailable");
    int fieldCount = 0;
    for (const auto &row : catalog) {
        const auto tool = row.toMap();
        const auto guide = controller.helpEntry(tool.value("id").toString());
        for (const auto &key : {"steps", "scenarios", "cautions", "limits"}) {
            if (guide.value(key).toStringList().isEmpty())
                return fail("tool guide missing a required section");
        }
        if (guide.value("summary").toString().isEmpty() || controller.helpFormat(tool).isEmpty())
            return fail("missing purpose or input format");
        const auto fields = controller.helpParameters(tool);
        fieldCount += fields.size();
        for (const auto &field : fields) {
            const auto data = field.toMap();
            if (data.value("kind").toString() == "internal" || data.value("detail").toString().isEmpty() ||
                controller.helpTip(tool, data.value("key").toString()).isEmpty())
                return fail("visible parameter details unavailable");
            if (data.value("kind").toString() == "password" &&
                data.value("detail").toString().contains(QStringLiteral("初始值")))
                return fail("password default was exposed");
        }
    }

    auto view = engine.newQObject(root);
    const auto inputs = view.property("inputs").toVariant();
    const auto jobs = controller.jobs().size();
    auto guideWidget = [&](const QString &id) -> QObject * {
        for (auto *item : root->findChildren<QObject *>("activeToolHelp")) {
            if (item->property("guideId") == id && item->property("visible").toBool())
                return item;
        }
        return nullptr;
    };
    if (!invokeQml(view, "activateSearch", {QJSValue("pdf.compress_target")}) ||
        !waitForVerification([&] { return guideWidget("pdf.compress_target") != nullptr; }))
        return fail("standard inspector guide route");
    auto *guide = guideWidget("pdf.compress_target");
    auto *toggle = guide->findChild<QObject *>("toolHelpToggle");
    auto *details = guide->findChild<QObject *>("toolHelpDetails");
    const auto values = view.property("params").toVariant();
    if (!toggle || !details || guide->property("expanded").toBool() || details->property("active").toBool() ||
        !QMetaObject::invokeMethod(toggle, "clicked") ||
        !waitForVerification([&] { return details->property("active").toBool(); }) ||
        !QMetaObject::invokeMethod(toggle, "clicked") ||
        !waitForVerification([&] { return !details->property("active").toBool(); }) ||
        values != view.property("params").toVariant())
        return fail("collapsed/expanded details altered tool values");
    if (!invokeQml(view, "openWorkspace", {QJSValue("viewer")}))
        return fail("standalone viewer route");
    auto *viewer = root->findChild<QObject *>("documentViewer");
    if (!viewer || !viewer->property("visible").toBool() ||
        viewer->property("helpSummary").toString().isEmpty() ||
        !invokeQml(engine.newQObject(viewer), "close"))
        return fail("standalone viewer guide");
    if (view.property("inputs").toVariant() != inputs || jobs != controller.jobs().size() || controller.busy())
        return fail("usage help affected the active inputs, tasks, or processing");
    const auto all = controller.helpTopics({}, {}, {}, 256);
    const auto toolTopics = controller.helpTopics({}, "tool", {}, 256);
    const auto pageTopics = controller.helpTopics({}, "page", {}, 256);
    QSet<QString> topicIds;
    for (const auto &item : all) {
        const auto topic = item.toMap();
        topicIds.insert(topic.value("id").toString());
        if (topic.value("summary").toString().isEmpty())
            return fail("empty Help Center article");
    }
    if (topicIds.size() != all.size() || toolTopics.size() != catalog.size() ||
        pageTopics.size() < 42 || !topicIds.contains("page.feidu") || !topicIds.contains("page.lueying") || !topicIds.contains("page.zhaixing") || !topicIds.contains("page.network") || all.size() != toolTopics.size() + pageTopics.size())
        return fail("Help Center index coverage");
    const auto exact = controller.helpTopics(QStringLiteral("ＰＤＦ．ＲＥＮＤＥＲ"), "tool", {}, 10);
    const auto parameterMatches = controller.helpTopics("dpi", "tool", {}, 256);
    const auto idIs = [](const QVariant &row, const char *id) { return row.toMap().value("id").toString() == id; };
    if (exact.isEmpty() || !idIs(exact.first(), "pdf.render") ||
        std::none_of(parameterMatches.cbegin(), parameterMatches.cend(),
                     [&](const QVariant &row) { return idIs(row, "pdf.render"); }) ||
        !controller.helpTopics(QString(121, 'a'), {}, {}, 256).isEmpty())
        return fail("Help Center exact, parameter, and bounded search");
    if (!invokeQml(view, "showHelpCenter", {QJSValue("pdf.render")}))
        return fail("Help Center navigation");
    auto *center = root->findChild<QObject *>("helpCenter");
    auto selectedArticle = [&] {
        return center && center->property("visible").toBool() &&
            idIs(engine.newQObject(center).property("selectedTopic").toVariant(), "pdf.render");
    };
    if (!waitForVerification(selectedArticle) ||
        view.property("selected").toVariant().toMap().value("id") != QStringLiteral("pdf.compress_target") ||
        view.property("inputs").toVariant() != inputs || controller.jobs().size() != jobs || controller.inspecting())
        return fail("reading an article changed the workbench or task state");
    if (!invokeQml(engine.newQObject(center), "activateTopic") ||
        !waitForVerification([&] {
            return !center->property("visible").toBool() &&
                idIs(view.property("selected").toVariant(), "pdf.render");
        }) || view.property("inputs").toVariant() != inputs || controller.jobs().size() != jobs ||
        controller.busy() || controller.inspecting())
        return fail("Help Center tool jump changed inputs or started work");
    qInfo("Help Center verified: %lld actual tool articles and %lld page guides, exact and parameter search, explicit read-only tool navigation.",
          static_cast<long long>(toolTopics.size()), static_cast<long long>(pageTopics.size()));
    qInfo("Tool help verified on live catalogue: %lld guides; %d visible parameters; inline expand/collapse, standalone viewer and unchanged jobs/inputs.",
          static_cast<long long>(catalog.size()), fieldCount);
    return true;
}
}
