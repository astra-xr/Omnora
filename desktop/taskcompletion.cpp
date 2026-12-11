#include "taskcompletion.h"
#include "taskresultoutputs.h"

namespace TaskCompletion {
QVariantMap resolve(const QJsonObject &request, const QJsonObject &reply, const QString &protocolError,
                    int exitCode, QProcess::ExitStatus exitStatus, bool cancelTimedOut,
                    const RecoveredState &recover)
{
    const auto event = reply.value("event").toString();
    const bool normalResult = exitStatus == QProcess::NormalExit && exitCode == 0 && event == "result";
    if (!protocolError.isEmpty() || !normalResult) {
        const auto recovered = recover();
        if (!recovered.isEmpty()) return recovered;
    }
    if (cancelTimedOut)
        return {{"state", "已取消"}, {"message", "取消等待超时，已终止工作进程"}, {"errorCode", "cancel_timeout"}};
    if (!protocolError.isEmpty())
        return {{"state", "失败"}, {"message", protocolError}, {"errorCode", "protocol_error"}};
    if (exitStatus == QProcess::CrashExit)
        return {{"state", "失败"}, {"message", QStringLiteral("工作进程崩溃（退出码 %1）").arg(exitCode)},
                {"errorCode", "process_crashed"}};
    if (normalResult) {
        const auto result = TaskResultOutputs::validate(request.value("output").toString(), reply);
        if (!result.isEmpty()) return result;
        return {{"state", "失败"}, {"message", "工作进程返回的结果文件无效"}, {"errorCode", "invalid_output"}};
    }
    if (exitStatus == QProcess::NormalExit) {
        const auto message = reply.value("message").toString();
        if (event == "approval_required" && exitCode == 4)
            return {{"state", QStringLiteral("待人工确认")}, {"message", message}, {"errorCode", "approval_required"}};
        if (event == "cancelled" && exitCode == 2 && request.value("tool") == "folder.batch" &&
            reply.value("error_code") == "batch_paused")
            return {{"state", "可继续"}, {"message", message}, {"errorCode", "batch_paused"}};
        if ((event == "error" && exitCode == 1) || (event == "cancelled" && exitCode == 2)) {
            const bool failed = event == "error";
            return {{"state", failed ? "失败" : "已取消"}, {"message", message},
                    {"errorCode", reply.value("error_code").toString(failed ? "task_failed" : "cancelled")}};
        }
    }
    return {{"state", "失败"}, {"message", QStringLiteral("工作进程异常退出 (%1)").arg(exitCode)},
            {"errorCode", "process_exit_failed"}};
}

Retention retention(const QString &state, const QString &tool, bool resumable, bool passwordProtected)
{
    if (state == QStringLiteral("待人工确认")) return Retention::Approval;
    if (state == QStringLiteral("完成") && tool == "pdf.scan_quality") return Retention::ScanSource;
    if (!passwordProtected && (state == "失败" || (resumable && (state == "已取消" || state == "可继续"))))
        return Retention::Retry;
    return Retention::None;
}
}
