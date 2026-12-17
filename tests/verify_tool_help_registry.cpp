#include "toolhelpregistry.h"
#include <QCoreApplication>
#include <QDebug>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const auto help = ToolHelpRegistry::entry("pdf.encrypt", "zh_CN");
    if (help.value("summary").toString().isEmpty() ||
        help != ToolHelpRegistry::entry("pdf.encrypt", "en-US") ||
        !ToolHelpRegistry::entry("tool.not-registered", "zh-CN").isEmpty() ||
        ToolHelpRegistry::entry("page.viewer", "zh").value("steps").toList().size() < 2)
        return 1;
    const QVariantList specs{
        QVariantMap{{"key", "password"}, {"label", "密码"}, {"kind", "password"}, {"default", "do not reveal"}},
        QVariantMap{{"key", "hidden"}, {"label", "内部"}, {"kind", "internal"}, {"default", "private"}},
        QVariantMap{{"key", "mode"}, {"label", "模式"}, {"kind", "choice"}, {"default", "A"},
                    {"choices", QStringList{"A", "B"}}}
    };
    const QVariantMap tool{
        {"id", "pdf.encrypt"}, {"minimum", 1}, {"maximum", 1}, {"params", specs},
        {"engines", QStringList{"ExampleEngine"}}, {"missing_engines", QStringList{"ExampleEngine"}},
        {"input_contract", QVariantMap{{"kind", "file"}, {"strict", true}, {"suffixes", QStringList{"pdf"}}}}
    };
    const auto parameters = ToolHelpRegistry::parameterDetails(tool, help);
    if (parameters.size() != 2 || parameters.first().toMap().value("key") != "password" ||
        parameters.first().toMap().value("detail").toString().contains("do not reveal") ||
        !parameters.last().toMap().value("detail").toString().contains("A、B"))
        return 2;
    const auto format = ToolHelpRegistry::inputDetails(tool, help);
    if (!format.contains(".pdf") || !format.contains("ExampleEngine") ||
        !format.contains(QStringLiteral("输入数量：1 项。")) || !format.contains(QStringLiteral("当前缺少")))
        return 3;
    const auto page = ToolHelpRegistry::entry("page.update", "zh-CN");
    if (ToolHelpRegistry::parameterDetails({}, page).isEmpty() ||
        !ToolHelpRegistry::inputDetails({}, page).contains(QStringLiteral("SHA-256")))
        return 4;
    qInfo("Offline help registry verified: locale fallback; page/tool entries; input and engine metadata; hidden fields and password defaults.");
    return 0;
}
