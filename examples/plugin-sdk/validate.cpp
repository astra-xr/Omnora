#include "extensionstore.h"

#include <QCoreApplication>
#include <QDir>
#include <QJsonDocument>
#include <QTemporaryDir>
#include <QTextStream>
#include <cstdio>

int main(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);
    const auto args = app.arguments();
    QTextStream error(stderr);
    if (args.size() != 3 || (args[1] != "validate" && args[1] != "graph")) {
        error << "Usage: omnora-plugin-sdk {validate|graph} FILE.omnora-plugin.json\n";
        return 2;
    }
    QTemporaryDir directory;
    if (!directory.isValid()) {
        error << "Could not create a disposable validation directory.\n";
        return 2;
    }
    // Use the actual application validator, not a second schema with different rules.
    const ExtensionStore store(directory.path());
    const auto filepath = QDir::cleanPath(QDir::current().absoluteFilePath(args[2]));
    auto failure = store.install(filepath);
    if (!failure.isEmpty()) { error << failure << '\n'; return 1; }
    const auto plugins = store.view().value("plugins").toList();
    if (plugins.size() != 1) { error << "Could not read validated manifest.\n"; return 2; }
    const auto plugin = plugins.first().toMap();
    QTextStream output(stdout);
    if (args[1] == "validate") {
        output << plugin.value("id").toString() << ' ' << plugin.value("version").toString() << '\n';
        return 0;
    }
    const auto id = plugin.value("id").toString();
    failure = store.setEnabled(id, true);
    if (!failure.isEmpty()) { error << failure << '\n'; return 2; }
    const auto manifest = store.runnable(id);
    if (manifest.contains("error")) { error << manifest.value("error").toString() << '\n'; return 2; }
    // Mirror the desktop's linear mapping to the real worker graph protocol.
    QVariantList nodes;
    QString previous = "input";
    for (const auto &step : manifest.value("steps").toList()) {
        auto node = step.toMap();
        const auto next = QStringLiteral("step-%1").arg(nodes.size() + 1);
        node["id"] = next;
        node["kind"] = "tool";
        node["from"] = QStringList{previous};
        nodes.append(node);
        previous = next;
    }
    output << QString::fromUtf8(QJsonDocument::fromVariant(QVariantMap{{"version", 1}, {"nodes", nodes}}).toJson());
    return 0;
}
