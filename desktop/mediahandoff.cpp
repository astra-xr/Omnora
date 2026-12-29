#include "controller.h"
#include "workerprocess.h"
#include <QJsonDocument>

void Controller::checkHandoff(int request, QString manifest, QString folder)
{
    if (handoffProcess) {
        auto *old = static_cast<WorkerProcess *>(handoffProcess);
        handoffProcess = nullptr;
        old->killTree();
    }
    if (manifest.isEmpty()) return;
    auto *process = new WorkerProcess;
    process->setParent(this);
    handoffProcess = process;
    configureWorkerProcess(*process, engineRegistry);
    process->setArguments({"-B", "-X", "utf8", "-m", "formabox.shiguang_handoff"});
    const auto input = QJsonDocument(QJsonObject{{"manifest", manifest}, {"folder", folder}}).toJson(QJsonDocument::Compact);
    connect(process, &QProcess::started, this, [process, input] {
        process->write(input);
        process->closeWriteChannel();
    });
    const auto complete = [this, process, request](QVariantMap result) {
        process->deleteLater();
        if (process != handoffProcess) return;
        handoffProcess = nullptr;
        if (result.isEmpty()) result.insert("error", tr("清单校验程序不可用。请修复万象完整安装包后重试。"));
        emit handoffChecked(request, result);
    };
    connect(process, &QProcess::finished, this, [process, complete](int code, QProcess::ExitStatus status) {
        QVariantMap result;
        if (!code && status == QProcess::NormalExit)
            result = QJsonDocument::fromJson(process->readAllStandardOutput()).object().toVariantMap();
        complete(result);
    });
    connect(process, &QProcess::errorOccurred, this, [complete](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart) complete({});
    });
    QTimer::singleShot(30000, process, [this, process, request] {
        if (handoffProcess != process) return;
        handoffProcess = nullptr;
        process->killTree();
        emit handoffChecked(request, {{"error", tr("清单校验超时。请检查文件是否可在本机读取后重试。")}});
    });
    process->startManaged();
}
