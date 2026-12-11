#include "reportexports.h"
#include "taskhistoryreview.h"

#include <QCoreApplication>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QTemporaryDir>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

static QByteArray contents(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    app.setApplicationVersion("3.0.3");
    const QString failed(32, 'a'), completed(32, 'b'), waiting(32, 'c'), absent(32, 'd');
    const auto privateFields = QVariantMap{{"message", "private-message"}, {"path", "private-path"},
        {"request", "private-request"}, {"title", "private-title"}, {"details", "private-details"}};
    auto failedJob = privateFields;
    failedJob["state"] = QStringLiteral("失败");
    failedJob["taskId"] = failed;
    failedJob["diagnosticVersion"] = "private-version";
    failedJob["diagnosticTools"] = QStringList{"image.convert", "unknown-private-id", "image.convert"};
    failedJob["errorCode"] = "private-code";
    const QVariantList jobs{failedJob,
        QVariantMap{{"state", QStringLiteral("完成")}, {"taskId", completed}},
        QVariantMap{{"state", QStringLiteral("待人工确认")}, {"taskId", waiting}}};

    QVariantList records;
    for (int i = 101; i >= 1; --i) {
        auto event = privateFields;
        event["state"] = i == 101 ? QStringLiteral("失败") : i == 100 ? "private-phase" : QStringLiteral("运行中");
        event["attempt"] = i;
        event["timestamp"] = 1'700'000'000'000LL + i;
        event["errorCode"] = i == 101 ? "file_not_found" : "private-code";
        records.append(event);
    }
    int reads = 0, requestReads = 0;
    const auto events = [&](const QString &id) -> QVariantList {
        ++reads;
        return id == failed ? records : QVariantList{};
    };
    const auto tools = [](const QString &id) -> QVariantMap {
        if (id != "image.convert") return {};
        return {{"engines", QStringList{"pillow-heif", "ffmpeg", "private-engine"}},
                {"missing_engines", QStringList{"pillow-heif"}}};
    };
    const auto retry = [&](qsizetype index) -> QJsonObject {
        ++requestReads;
        return index == 0 ? QJsonObject{{"tool", "image.convert"}, {"params", "private-parameter"}} : QJsonObject{};
    };
    namespace Review = TaskHistoryReview;
    CHECK(Review::diagnostic(jobs, completed, events, tools, retry, true).isEmpty());
    CHECK(Review::diagnostic(jobs, absent, events, tools, retry, true).isEmpty());
    CHECK(Review::diagnostic(jobs, failed.toUpper(), events, tools, retry, true).isEmpty());
    CHECK(reads == 0 && requestReads == 0);
    const auto single = Review::diagnostic(jobs, failed, events, tools, retry, true);
    CHECK(!single.isEmpty() && !single.contains("private-") && reads == 1 && requestReads == 0);
    const auto doc = QJsonDocument::fromJson(single.toUtf8()).object();
    CHECK(doc.value("schema_version").toInt() == 1 && doc.value("worker_protocol_version").toInt() == 1);
    CHECK(doc.value("engine_configuration").toString() == "bundled");
    const auto availability = doc.value("catalogue_engine_availability_at_export").toObject();
    CHECK(availability.size() == 2 && availability.value("ffmpeg").toString() == "available" &&
          availability.value("pillow-heif").toString() == "missing");
    const auto task = doc.value("task").toObject();
    CHECK(task.value("phase").toString() == "failed" && task.value("error_code").toString() == "unknown_error" &&
          !task.contains("application_version") && task.value("tools").toArray() == QJsonArray{"image.convert"});
    const auto projected = task.value("events").toArray();
    CHECK(task.value("events_truncated").toBool() && projected.size() == 100);
    CHECK(projected.first().toObject().value("attempt").toInt() == 2 &&
          projected.last().toObject().value("attempt").toInt() == 101);
    CHECK(projected.last().toObject().value("error_code").toString() == "file_not_found");
    CHECK(projected.at(98).toObject().value("phase").toString() == "unknown");
    CHECK(projected.last().toObject().value("time_utc").toString().endsWith('Z'));

    auto legacy = failedJob;
    legacy.remove("diagnosticTools");
    legacy["diagnosticVersion"] = "3.0.2";
    const auto old = QJsonDocument::fromJson(
        Review::diagnostic({legacy}, failed, events, tools, retry, false).toUtf8()).object().value("task").toObject();
    CHECK(requestReads == 1 && old.value("application_version").toString() == "3.0.2" &&
          old.value("tools").toArray() == QJsonArray{"image.convert"});
    CHECK(Review::diagnosticToolIds(QJsonObject{
        {"tool", "image.convert"}, {"steps", QJsonArray{QJsonObject{{"tool", "image.convert"}}, QJsonObject{{"tool", "pdf.text"}}}},
        {"workflow", QJsonObject{{"nodes", QJsonArray{QJsonObject{{"kind", "approval"}, {"tool", "ignored"}},
                                                     QJsonObject{{"kind", "tool"}, {"tool", "text.clean"}}}}}}
    }) == (QStringList{"image.convert", "pdf.text", "text.clean"}));

    const auto batch = Review::diagnosticBatch(jobs, {completed, failed, waiting}, events);
    CHECK(!batch.isEmpty() && !batch.contains("private-") && !batch.contains("error_code") && !batch.contains("time_utc") &&
          !batch.contains("attempt") && !batch.contains("engine_configuration"));
    const auto batchTasks = QJsonDocument::fromJson(batch.toUtf8()).object().value("tasks").toArray();
    CHECK(batchTasks.size() == 3 && batchTasks[0].toObject().value("id").toString() == completed &&
          batchTasks[1].toObject().value("id").toString() == failed &&
          batchTasks[2].toObject().value("phase").toString() == "approval_required");
    const auto failedBatch = batchTasks[1].toObject();
    CHECK(failedBatch.size() == 4 && failedBatch.value("events_truncated").toBool());
    const auto phases = failedBatch.value("events").toArray();
    CHECK(phases.size() == 100 && phases.first().toString() == "running" && phases.last().toString() == "failed");
    CHECK(Review::diagnosticBatch(jobs, {failed, absent}, events).isEmpty());
    CHECK(Review::diagnosticBatch(jobs, {failed, failed}, events).isEmpty());
    CHECK(Review::diagnosticBatch(jobs, {failed.toUpper()}, events).isEmpty());
    CHECK(Review::diagnosticBatch(jobs, {}, events).isEmpty());
    QStringList tooMany(51, failed);
    CHECK(Review::diagnosticBatch(jobs, tooMany, events).isEmpty());

    const auto diff = Review::compareResults(jobs, failed, completed);
    CHECK(!diff.contains("error") && !diff.value("comparable").toBool() &&
          diff.value("beforeState").toString() == QStringLiteral("失败") &&
          diff.value("afterState").toString() == QStringLiteral("完成"));
    CHECK(Review::compareResults(jobs, failed, failed).contains("error"));
    CHECK(Review::compareResults(jobs, failed, waiting).contains("error"));
    CHECK(Review::compareResults(jobs, failed, absent).contains("error"));

    const QVariantMap row{{"assetId", "private-asset"}, {"ready", true}, {"path", "/private-original"},
                          {"replacement", "/private-replacement"}, {"error", "private-detail"}};
    const QVariantMap blocked{{"assetId", "private-blocked"}, {"issue", "private-issue"}, {"error", "private-error"}};
    QVariantMap snapshot{{"mode", "relocation_preview"}, {"rows", QVariantList{row, blocked}},
                         {"selected", QStringList{"private-asset"}}};
    const auto summary = ReportExports::libraryMaintenanceReport(snapshot, false);
    CHECK(!summary.isEmpty() && !summary.contains("private-"));
    const auto summaryDoc = QJsonDocument::fromJson(summary).object();
    CHECK(!summaryDoc.value("paths_included").toBool() && summaryDoc.value("counts").toObject().value("blocked").toInt() == 1 &&
          summaryDoc.value("issue_counts").toObject().value("reference_conflict").toInt() == 1);
    const auto withPaths = ReportExports::libraryMaintenanceReport(snapshot, true);
    CHECK(withPaths.contains("/private-original") && withPaths.contains("/private-replacement") &&
          !withPaths.contains("private-error") && !withPaths.contains("private-asset"));
    snapshot["mode"] = "relocation_commit";
    snapshot["selected"] = QStringList{"nonexistent-selection"};
    CHECK(ReportExports::libraryMaintenanceReport(snapshot, false).isEmpty());

    QTemporaryDir destination;
    CHECK(destination.isValid());
    const QFileInfo json(destination.filePath(QStringLiteral("报告.json")));
    CHECK(ReportExports::writeNewJsonReport(QFileInfo("relative.json"), summary, "fixture failure") != "");
    CHECK(ReportExports::writeNewJsonReport(QFileInfo(destination.filePath("report.txt")), summary, "fixture failure") != "");
    CHECK(ReportExports::writeNewJsonReport(json, summary, "fixture failure").isEmpty());
    CHECK(contents(json.absoluteFilePath()) == summary);
    CHECK(!ReportExports::writeNewJsonReport(QFileInfo(json.absoluteFilePath()), withPaths, "fixture failure").isEmpty());
    CHECK(contents(json.absoluteFilePath()) == summary);
}
