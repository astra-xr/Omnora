#include "workspaces.h"
#include <QCoreApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QProcess>
#include <QTemporaryDir>
#include <QThread>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const auto path = app.applicationFilePath();
    if (path.endsWith("Feidu.exe")) {
        QThread::msleep(300);
        return qEnvironmentVariableIsSet("LOCAL_TEST") ? 44 : 37;
    }
    if (app.arguments().contains("--isolated")) {
        Workspaces windows;
        if (windows.entries().size() != 3 || windows.launch("../Feidu", false) ||
            windows.launch("zhaixing", false) || windows.states().value("zhaixing").toMap().value("error").toString().isEmpty()) return 2;
        qputenv("LOCAL_TEST", "1");
        if (!windows.launch("feidu", false) || windows.launch("feidu", true)) return 3;
        QElapsedTimer elapsed;
        elapsed.start();
        while (elapsed.elapsed() < 8000) {
            app.processEvents();
            if (windows.states().value("feidu").toMap().value("error").toString().contains("37")) return 0;
            QThread::msleep(30);
        }
        return 4;
    }
    QTemporaryDir temp(QDir::tempPath() + "/万象 测试-XXXXXX");
    const auto test = temp.filePath("host.exe");
    const auto file = temp.filePath("modules/Feidu.exe");
    if (!temp.isValid() || !QDir().mkpath(temp.filePath("modules")) ||
        !QFile::copy(path, file) || !QFile::copy(path, test) ||
        Workspaces::executable(temp.path(), "feidu") != file ||
        !Workspaces::executable(temp.path(), "../Feidu").isEmpty()) return 1;
    return QProcess::execute(test, {"--isolated"});
}
