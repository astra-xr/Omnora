// Compile with Qt6 Core and desktop/ on the include path.
#include "jobpreflight.h"
#include <QCoreApplication>
#include <QTemporaryDir>
#include <QFile>
#include <QDebug>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir temp;
    if (!temp.isValid()) return 1;
    const auto input = temp.filePath("input.txt");
    QFile file(input);
    if (!file.open(QIODevice::WriteOnly) || file.write("example") != 7) return 2;
    file.close();
    const auto absent = temp.filePath("not-created/deeper");
    const auto result = inspectJobDestination({input}, absent);
    if (result.contains("error") || !result.value("estimateKnown").toBool() || result.value("inputBytes").toInt() != 7 ||
        !result.value("freeKnown").toBool() || result.value("directoryExists").toBool() || QFileInfo::exists(absent))
        return 3;
    if (!inspectJobDestination({input}, input + "/nested").contains("error") ||
        !inspectJobDestination({}, "relative").contains("error") ||
        inspectJobDestination({temp.path()}, temp.path()).value("estimateKnown").toBool())
        return 4;
    const auto dangling = temp.filePath("link");
    if (QFile::link(absent, dangling) && !inspectJobDestination({input}, dangling + "/nested").contains("error"))
        return 5;

    const QString unc = "//omnora-preflight.invalid/share/results";
    const auto checkNetworkOutput = [&](const QString &path) {
        const auto network = inspectJobDestination({input}, path);
        return network.value("warning").toString().contains(QStringLiteral("网络目录未探测")) &&
               !network.value("freeKnown").toBool() && !network.value("estimateKnown").toBool() &&
               !network.contains("inputBytes") && !network.contains("freeBytes") && !network.contains("directoryExists");
    };
    if (!checkNetworkOutput(unc)) return 6;
#ifdef Q_OS_WIN
    if (!checkNetworkOutput(QDir::toNativeSeparators(unc)) ||
        !checkNetworkOutput(QDir::toNativeSeparators("//?/UNC/" + unc.mid(2))))
        return 7;
#endif
    const auto networkInput = inspectJobDestination({unc}, temp.path());
    if (networkInput.value("estimateKnown").toBool() || networkInput.contains("inputBytes") ||
        !networkInput.value("freeKnown").toBool())
        return 8;
    qInfo("Job preflight passed: local metadata, unknown network inputs, UNC output fast path, no directory creation, invalid paths blocked.");
}
