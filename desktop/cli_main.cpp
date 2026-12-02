#include "engineregistry.h"
#include "workerprocess.h"

#include <QCoreApplication>
#include <QDebug>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    app.setOrganizationName("FormaBox");
    app.setApplicationName("FormaBox");
    const EngineRegistry registry(app.applicationDirPath());
    WorkerProcess worker;
    configureWorkerProcess(worker, registry);
    worker.setProcessChannelMode(QProcess::ForwardedChannels);
    worker.setInputChannelMode(QProcess::ForwardedInputChannel);
    auto arguments = app.arguments().mid(1);
    if (arguments.isEmpty()) arguments.append("--help");
    worker.setArguments(QStringList{"-B", "-m", "formabox"} + arguments);
    worker.startManaged();
    if (!worker.waitForStarted(10'000)) {
        qCritical().noquote() << worker.errorString();
        return 1;
    }
    if (!worker.waitForFinished(-1) && worker.state() != QProcess::NotRunning) {
        qCritical().noquote() << worker.errorString();
        return 1;
    }
    return worker.exitStatus() == QProcess::NormalExit ? worker.exitCode() : 1;
}
