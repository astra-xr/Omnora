#include "committedoutput.h"
#include "taskcompletion.h"
#include "taskresultoutputs.h"
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QTemporaryDir>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

static bool writeBytes(const QString &path, const QByteArray &bytes)
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write(bytes) == bytes.size();
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    using TaskCompletion::resolve;
    using Retention = TaskCompletion::Retention;
    const auto failed = QJsonObject{{"event", "error"}, {"message", "test failure"}};
    const auto cancelled = QJsonObject{{"event", "cancelled"}};
    const auto paused = QJsonObject{{"event", "cancelled"}, {"error_code", "batch_paused"}};
    const auto approval = QJsonObject{{"event", "approval_required"}, {"message", "review"}};
    const auto noReceipt = []() -> QVariantMap { return {}; };
    const auto error = [](const QVariantMap &value) { return value.value("errorCode").toString(); };
    CHECK(error(resolve({}, failed, "bad message", 2, QProcess::CrashExit, true, noReceipt)) == "cancel_timeout");
    CHECK(error(resolve({}, failed, "bad message", 2, QProcess::CrashExit, false, noReceipt)) == "protocol_error");
    CHECK(error(resolve({}, failed, {}, 2, QProcess::CrashExit, false, noReceipt)) == "process_crashed");
    CHECK(error(resolve({}, failed, {}, 1, QProcess::NormalExit, false, noReceipt)) == "task_failed");
    CHECK(error(resolve({}, cancelled, {}, 2, QProcess::NormalExit, false, noReceipt)) == "cancelled");
    CHECK(error(resolve({}, failed, {}, 0, QProcess::NormalExit, false, noReceipt)) == "process_exit_failed");
    CHECK(error(resolve({}, cancelled, {}, 1, QProcess::NormalExit, false, noReceipt)) == "process_exit_failed");
    CHECK(error(resolve({}, approval, {}, 0, QProcess::NormalExit, false, noReceipt)) == "process_exit_failed");
    const auto review = resolve({}, approval, {}, 4, QProcess::NormalExit, false, noReceipt);
    CHECK(review.value("state") == QStringLiteral("待人工确认") && review.value("message") == "review");
    CHECK(resolve({{"tool", "folder.batch"}}, paused, {}, 2, QProcess::NormalExit, false, noReceipt)
              .value("state") == QStringLiteral("可继续"));
    CHECK(resolve({{"tool", "file.hash"}}, paused, {}, 2, QProcess::NormalExit, false, noReceipt)
              .value("state") == QStringLiteral("已取消"));

    CHECK(TaskCompletion::retention(QStringLiteral("待人工确认"), {}, true, false) == Retention::Approval);
    CHECK(TaskCompletion::retention(QStringLiteral("完成"), "pdf.scan_quality", false, false) == Retention::ScanSource);
    CHECK(TaskCompletion::retention(QStringLiteral("失败"), "file.hash", false, false) == Retention::Retry);
    CHECK(TaskCompletion::retention(QStringLiteral("失败"), "pdf.decrypt", true, true) == Retention::None);
    CHECK(TaskCompletion::retention(QStringLiteral("已取消"), "file.hash", false, false) == Retention::None);
    CHECK(TaskCompletion::retention(QStringLiteral("已取消"), {}, true, false) == Retention::Retry);
    CHECK(TaskCompletion::retention(QStringLiteral("可继续"), "folder.batch", true, false) == Retention::Retry);

    QTemporaryDir root;
    CHECK(root.isValid());
    const QString id(32, 'a');
    const auto destination = root.filePath("Omnora-" + id);
    const auto child = QDir(destination).filePath("subfolder");
    CHECK(QDir().mkpath(child));
    const auto plain = QDir(child).filePath(QStringLiteral("结果.txt"));
    const auto privacy = QDir(destination).filePath("test.omnora-image-privacy.json");
    const auto scan = QDir(destination).filePath("test.omnora-scan.json");
    const auto source = root.filePath("original.pdf");
    CHECK(writeBytes(plain, "fixture") && writeBytes(privacy, "{}") && writeBytes(scan, "{}") && writeBytes(source, "sample"));

    QJsonObject reply{{"event", "result"}, {"directory", destination}, {"files", QJsonArray{plain, child}}};
    const auto validated = TaskResultOutputs::validate(root.path(), reply);
    const auto items = validated.value("outputs").toList();
    CHECK(items.size() == 2 && items[0].toMap().value("bytes").toInt() == 7 &&
          items[1].toMap().value("folder").toBool() && items[1].toMap().value("bytes").toInt() == -1);
    CHECK(validated.value("message") == QStringLiteral("输出 2 项"));
    const QJsonObject scanDetails{{"scan_succeeded", 2}, {"scan_failures", QJsonArray{
        QJsonObject{{"path", source}, {"reason", "fixture"}}}}};
    const QJsonObject imageDetails{{"image_privacy", QJsonObject{{"success", 3}, {"failed", 1}}}};
    auto specialized = reply;
    specialized["files"] = QJsonArray{scan, privacy, plain};
    specialized["details"] = QJsonArray{scanDetails, imageDetails};
    CHECK(TaskResultOutputs::validate(root.path(), specialized).value("message") == QStringLiteral("已入库 2 份 · 1 份待重试"));
    specialized["files"] = QJsonArray{privacy, scan};
    specialized["details"] = QJsonArray{imageDetails, scanDetails};
    CHECK(TaskResultOutputs::validate(root.path(), specialized).value("message") ==
          QStringLiteral("清理成功 3 · 部分成功 0 · 失败 1 · 跳过 0"));

    const auto marker = QDir(destination).filePath(".omnora-commit.json");
    const QJsonObject receipt{{"version", 1}, {"task_id", id}, {"outputs", QJsonArray{
        QJsonObject{{"path", QStringLiteral("subfolder/结果.txt")}, {"folder", false}, {"bytes", 7}}}}};
    CHECK(writeBytes(marker, QJsonDocument(receipt).toJson()));
    const QVariantMap task{{"taskId", id}, {"commitRoot", root.path()}};
    int recoveredReads = 0;
    const auto recover = [&]() -> QVariantMap {
        ++recoveredReads;
        const auto read = CommittedOutput::read(task);
        return read ? read.recoveredState() : QVariantMap{};
    };
    const QJsonObject request{{"output", root.path()}};
    CHECK(resolve(request, cancelled, "late protocol error", 2, QProcess::CrashExit, true, recover)
              .value("message") == QStringLiteral("已恢复 1 项已提交的输出"));
    CHECK(resolve(request, cancelled, {}, 2, QProcess::NormalExit, false, recover)
              .value("state") == QStringLiteral("完成"));
    CHECK(recoveredReads == 2);
    CHECK(resolve(request, reply, {}, 0, QProcess::NormalExit, false, recover) == validated);
    CHECK(error(resolve(request, reply, {}, 0, QProcess::NormalExit, true, recover)) == "cancel_timeout");
    reply["files"] = QJsonArray{plain, source};
    CHECK(error(resolve(request, reply, {}, 0, QProcess::NormalExit, false, recover)) == "invalid_output");
    reply["files"] = QJsonArray{};
    CHECK(error(resolve(request, reply, {}, 0, QProcess::NormalExit, false, recover)) == "invalid_output");
    CHECK(recoveredReads == 2 && QFileInfo::exists(source) && QFileInfo::exists(marker));
    // Cross-check the old ordering independently of filesystem fixtures.
    int cases = 0;
    for (const auto *event : {"", "result", "error", "cancelled", "approval_required", "other"})
        for (const auto exitCode : {0, 1, 2, 4, 9})
            for (const auto status : {QProcess::NormalExit, QProcess::CrashExit})
                for (const bool protocol : {false, true})
                    for (const bool timeout : {false, true})
                        for (const bool receiptAvailable : {false, true}) {
                            ++cases;
                            const QString kind = QString::fromLatin1(event);
                            const bool shouldProbe = protocol || status != QProcess::NormalExit ||
                                                     exitCode != 0 || kind != "result";
                            int probes = 0;
                            const auto recovery = [&]() -> QVariantMap {
                                ++probes;
                                return receiptAvailable ? QVariantMap{{"errorCode", "fixture_recovered"}} : QVariantMap{};
                            };
                            const auto value = resolve(request, {{"event", kind}}, protocol ? "fixture error" : QString{},
                                                       exitCode, status, timeout, recovery);
                            const char *expected = "process_exit_failed";
                            if (shouldProbe && receiptAvailable) expected = "fixture_recovered";
                            else if (timeout) expected = "cancel_timeout";
                            else if (protocol) expected = "protocol_error";
                            else if (status == QProcess::CrashExit) expected = "process_crashed";
                            else if (kind == "result" && exitCode == 0) expected = "invalid_output";
                            else if (kind == "error" && exitCode == 1) expected = "task_failed";
                            else if (kind == "cancelled" && exitCode == 2) expected = "cancelled";
                            else if (kind == "approval_required" && exitCode == 4) expected = "approval_required";
                            CHECK(probes == (shouldProbe ? 1 : 0) && error(value) == expected);
                        }
    CHECK(cases == 480);
    std::puts("Task completion: 480 precedence cases plus real receipts, outputs and retention passed.");
}
