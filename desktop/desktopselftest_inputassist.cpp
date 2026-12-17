#include "desktopselftest_helpers.h"
#include "controller.h"

#include <QDebug>
#include <QFile>
#include <QFileInfo>
#include <QPageLayout>
#include <QPainter>
#include <QPdfWriter>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QScopeGuard>
#include <QTemporaryDir>

namespace {
QQuickItem *visibleItem(QQuickItem *item, const QString &name)
{
    if (!item || !item->isVisible()) return nullptr;
    if (item->objectName() == name) return item;
    for (auto *child : item->childItems())
        if (auto *found = visibleItem(child, name)) return found;
    return nullptr;
}

QByteArray bytes(const QString &name)
{
    QFile file(name);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
}
}

namespace SelfTest {
bool verifyInputAssistance(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                           const std::function<bool(const QString &)> &capture)
{
    const auto fail = [](const char *step) { qWarning() << "Input assistance:" << step; return false; };
    auto *windowObject = qobject_cast<QQuickWindow *>(root);
    auto *groupObject = root->findChild<QObject *>("toolWorkspace");
    QTemporaryDir samples;
    if (!windowObject || !groupObject || !samples.isValid()) return fail("fixture");
    auto window = engine.newQObject(root);
    auto group = engine.newQObject(groupObject);
    const auto initialInputs = window.property("inputs");
    const auto initialJobs = controller.jobs().size();
    const auto restore = qScopeGuard([&] {
        if (groupObject->property("visible").toBool()) invokeQml(group, "close");
        window.setProperty("inputs", initialInputs);
        invokeQml(window, "showCategory", {QJSValue(QStringLiteral("常用"))});
    });
    const auto press = [&](const char *key) {
        QQuickItem *button = nullptr;
        if (!waitForVerification([&] {
            button = visibleItem(windowObject->contentItem(), QStringLiteral("toolParameterAssist_") + QLatin1String(key));
            return button && button->isEnabled();
        })) return false;
        return QMetaObject::invokeMethod(button, "clicked");
    };
    const auto choose = [](QJSValue popup, const char *method, QJSValueList arguments = {}) {
        return popup.property(QLatin1String(method)).callWithInstance(popup, arguments).toBool();
    };
    const auto source = samples.filePath(QStringLiteral("月份宽表.csv"));
    const auto beforeCsv = QByteArray::fromHex("efbbbf") +
        QStringLiteral("\"客户,编号\",金额,类别\r\n甲,0.1,教学\r\n").toUtf8();
    {
        QFile file(source);
        if (!file.open(QIODevice::WriteOnly | QIODevice::NewOnly) || file.write(beforeCsv) != beforeCsv.size())
            return fail("write CSV fixture");
    }
    if (!invokeQml(window, "reopenTool", {QJSValue("data.csv_group")}))
        return fail("open ordinary tool");
    window.setProperty("inputs", engine.toScriptValue(QVariantList{source}));
    const auto oldKey = window.property("params").property("key_columns").toString();
    if (!press("key_columns")) return fail("ordinary editor key button");
    auto *csvObject = root->findChild<QObject *>("csvColumnGuide");
    if (!csvObject) return fail("guide is missing");
    auto csv = engine.newQObject(csvObject);
    if (!waitForVerification([&] { return csv.property("headers").property("length").toInt() == 3; }) ||
        csv.property("headers").property(quint32(0)).toString() != QStringLiteral("客户,编号") ||
        !choose(csv, "chooseColumn", {QJSValue(2)}) || !choose(csv, "chooseColumn", {QJSValue(0)}) ||
        !capture("csv-column-guide") || window.property("params").property("key_columns").toString() != oldKey)
        return fail("exact columns and no premature edit");
    const auto expectedKeys = QStringLiteral(R"(["类别","客户,编号"])");
    if (!choose(csv, "confirmChoice") || !waitForVerification([&] {
            return !csvObject->property("visible").toBool() &&
                   window.property("params").property("key_columns").toString() == expectedKeys;
        }) || !window.property("params").property("sum_column").toString().isEmpty())
        return fail("review updates only the chosen field");

    const auto right = samples.filePath("other.tsv");
    const QByteArray rightText("key\tcategory\r\n1\tB\r\n");
    {
        QFile file(right);
        if (!file.open(QIODevice::WriteOnly | QIODevice::NewOnly) || file.write(rightText) != rightText.size())
            return fail("write TSV fixture");
    }
    if (!invokeQml(group, "show", {QJSValue(QStringLiteral("数据与开发者工具")),
            engine.toScriptValue(QStringList{"data.csv_join"}),
            engine.toScriptValue(QStringList{source, right}), QJSValue("data")}) ||
        !press("right_keys") || !waitForVerification([&] {
            return csv.property("headers").property("length").toInt() == 2;
        }) || csv.property("headers").property(quint32(0)).toString() != "key" ||
        !choose(csv, "chooseColumn", {QJSValue(1)}) || !choose(csv, "confirmChoice") ||
        !waitForVerification([&] {
            return !csvObject->property("visible").toBool() &&
                   group.property("parameters").property("right_keys").toString() == R"(["category"])";
        }) || window.property("params").property("key_columns").toString() != expectedKeys ||
        !invokeQml(group, "close") || !waitForVerification([&] { return !groupObject->property("visible").toBool(); }))
        return fail("grouped editor chooses the actual right input only");

    const auto pdfPath = samples.filePath(QStringLiteral("两张双页扫描模拟.pdf"));
    {
        QPdfWriter writer(pdfPath);
        if (!writer.setPageOrientation(QPageLayout::Landscape)) return fail("landscape fixture");
        QPainter painter(&writer);
        if (!painter.isActive()) return fail("paint PDF fixture");
        painter.drawText(600, 600, "LEFT LABEL");
        painter.drawText(painter.viewport().width() * 3 / 4, 600, "RIGHT LABEL");
        if (!writer.newPage()) return fail("PDF second page");
        painter.drawText(850, 950, "SECOND SPREAD");
    }
    const auto beforePdf = bytes(pdfPath);
    if (beforePdf.isEmpty() || !invokeQml(window, "reopenTool", {QJSValue("pdf.split_spread")}))
        return fail("open PDF split");
    window.setProperty("inputs", engine.toScriptValue(QVariantList{pdfPath}));
    if (!invokeQml(window, "setParam", {QJSValue("order"), QJSValue("right_first")}) || !press("cut_percent"))
        return fail("PDF cut button");
    auto *pdfObject = root->findChild<QObject *>("pdfSpreadGuide");
    if (!pdfObject) return fail("PDF guide is missing");
    auto pdf = engine.newQObject(pdfObject);
    const auto ready = [&](int page) {
        return waitForVerification([&] { return pdf.property("canApply").toBool() &&
            pdf.property("pageCount").toInt() == 2 && pdf.property("pageNumber").toInt() == page; }, 32000);
    };
    if (!ready(1) || !choose(pdf, "loadPage", {QJSValue(2)}) || !ready(2) ||
        !invokeQml(pdf, "setCut", {QJSValue(43.5)}) || !capture("pdf-spread-guide") ||
        window.property("params").property("cut_percent").toString() != "50" ||
        !choose(pdf, "applyCut") || !waitForVerification([&] {
            return !pdfObject->property("visible").toBool() &&
                   window.property("params").property("cut_percent").toString() == "43.5";
        }, 32000) || window.property("params").property("order").toString() != "right_first")
        return fail("real PDFium page, cut reproof and current parameter");

    if (controller.jobs().size() != initialJobs || bytes(source) != beforeCsv ||
        bytes(right) != rightText || bytes(pdfPath) != beforePdf)
        return fail("assistants must not create jobs or change originals");
    qInfo("Input assistance verified: real ordered CSV and right TSV header selection, PDFium seam and fresh source proof, no jobs or input writes.");
    return true;
}
}
