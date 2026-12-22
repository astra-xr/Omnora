#include "reportexports.h"
#include "taskhistoryreview.h"
#include "taskstore.h"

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

// Waiting for a decision is not a finished history entry. A second window
// and a restarted controller must get the same ordered list as the database.
static int verifyPendingHistoryRetention()
{
    QTemporaryDir dir;
    CHECK(dir.isValid());
    const QJsonObject request{{"tool", "workflow.run"}};
    const auto pending = [&](const QString &id) -> TaskStore::Record {
        return {{{"taskId", id}, {"state", QStringLiteral("待人工确认")}}, request};
    };
    const auto early = TaskStore::newId(), later = TaskStore::newId(), live = TaskStore::newId();
    QStringList expected{early};
    QList<TaskStore::Record> migrated{pending(early)};
    QString dropped;
    for (int i = 0; i <= 100; ++i) {
        const auto id = TaskStore::newId();
        if (i) expected.append(id);
        else dropped = id;
        migrated.append({{{"taskId", id}, {"state", QStringLiteral("失败")}}, {}});
        if (i == 95) {
            migrated.append(pending(later));
            expected.append(later);
        }
    }
    {
        TaskStore writer(dir.path());
        CHECK(writer.available() && writer.migrate(migrated));
        CHECK(writer.save({{{"taskId", live}, {"state", QStringLiteral("运行中")}}, request}, true));
        TaskStore reader(dir.path());
        const auto rows = reader.load();
        QStringList visible;
        int waiting = 0;
        for (const auto &row : rows) {
            visible.append(row.view.value("taskId").toString());
            if (row.view.value("state") == QStringLiteral("待人工确认")) {
                ++waiting;
                CHECK(row.request == request);
            }
        }
        std::printf("Retention: %lld visible (%d pending), oldest approval visible=%d, live hidden=%d.\n",
                    static_cast<long long>(rows.size()), waiting, int(visible.contains(early)), int(!visible.contains(live)));
        CHECK(visible == expected && waiting == 2 && reader.contains(early) && !reader.contains(dropped));
        // More than 100 pending decisions remain reachable; none can consume
        // the 100 terminal slots or lead to an automatic execution.
        for (int i = 0; i < 101; ++i) {
            const auto id = TaskStore::newId();
            CHECK(writer.save(pending(id), false));
            expected.append(id);
        }
        const auto expanded = reader.load();
        visible.clear();
        for (const auto &row : expanded) visible.append(row.view.value("taskId").toString());
        CHECK(visible == expected && reader.contains(live) && !visible.contains(live));
        CHECK(writer.save({{{"taskId", live}, {"state", QStringLiteral("已取消")}}, {}}, false));
        expected.removeAt(1); // oldest terminal falls out, oldest approval stays.
        expected.insert(expected.size() - 101, live); // insertion order, not finish time
    }
    TaskStore reopened(dir.path());
    QStringList visible;
    for (const auto &row : reopened.load()) visible.append(row.view.value("taskId").toString());
    CHECK(visible == expected && reopened.events(early).size() == 1);
    // Completing an old pending task is *new* activity. It must survive a
    // second restart, even though the task itself was created first. Exercise
    // the normal store protocol; the two-process app test runs a real worker.
    CHECK(reopened.claimRetry({{{"taskId", early}, {"state", QStringLiteral("等待")}}, request}));
    CHECK(reopened.save({{{"taskId", early}, {"state", QStringLiteral("完成")},
                         {"outputs", QVariantList{QVariantMap{{"path", dir.filePath("result.txt")}}}}}, {}}, false));
    expected.removeAt(1); // the next oldest terminal expires, not the new completion
    TaskStore finalView(dir.path());
    visible.clear();
    for (const auto &row : finalView.load()) visible.append(row.view.value("taskId").toString());
    CHECK(visible == expected && finalView.events(early).size() == 3 &&
          finalView.events(early).first().toMap().value("state") == QStringLiteral("完成"));
    CHECK(reopened.clearHistory() && reopened.load().isEmpty());
    return 0;
}

static int verifyScopedLog()
{
    namespace Review = TaskHistoryReview;
    QTemporaryDir dir;
    CHECK(dir.isValid());
    TaskStore store(dir.path()), other(dir.path());
    CHECK(store.available() && other.available());
    const auto id = TaskStore::newId();
    const auto twin = TaskStore::newId();
    TaskStore::Record row{{{"taskId", id}, {"state", "失败"}, {"canRetry", true},
                           {"errorCode", "file_not_found"}, {"title", "private-name.pdf"},
                           {"message", "private-error"}, {"directory", "private-path"}},
                          {{"inputs", QJsonArray{"private-file"}}}};
    const auto selected = row.view;
    const auto preview = [&](const QString &task, const QVariantMap &job) {
        return Review::taskLog(store.recentLogEvents(26, true, task), {}, {job}, task, 25, true, true, "txt");
    };
    CHECK(store.save(row, true));
    CHECK(!other.recentLogEvents(26, true, id) && !store.recentLogEvents(26, false, id));
    CHECK(store.save(row, false));
    const auto single = preview(id, selected);
    const auto text = single.value("text").toString();
    const auto key = single.value("revision").toString();
    CHECK(text.contains("仅本次所选任务") && text.contains("file_not_found") && text.contains("找不到文件") &&
          !text.contains("private-") && !text.contains(id) && !key.isEmpty() && !text.contains(key));
    CHECK(!store.recentLogEvents(26, true, QString{}) && !store.recentLogEvents(26, false, id + "\n") &&
          !store.recentLogEvents(26, false, TaskStore::newId()) && preview(id, {}).isEmpty());
    row.view["taskId"] = twin;
    CHECK(store.save(row, false));
    const auto sameSummary = preview(twin, row.view);
    CHECK(sameSummary.value("text").toString() == text && sameSummary.value("revision").toString() != key);
    // Newer unrelated problems cannot displace, stale or leak into this task.
    for (int i = 0; i < 26; ++i) {
        row.view["taskId"] = TaskStore::newId();
        row.view["errorCode"] = "permission_denied";
        CHECK(store.save(row, false));
    }
    const auto rows = store.recentLogEvents(26, true, id);
    CHECK(rows && rows->size() == 1 && preview(id, selected) == single);
    CHECK(!rows->first().toMap().contains("message") && !rows->first().toMap().contains("request"));
    const auto detail = Review::taskLog(rows, {}, {selected}, id, 25, true, false, "json");
    const auto json = detail.value("text").toString();
    const auto report = QJsonDocument::fromJson(json.toUtf8()).object();
    CHECK(report.value("report") == "single_task_log" && report.value("events").toArray().size() == 1 &&
          report.value("summary").toObject().value("tasks").toInt() == 1 && !json.contains(id) &&
          !json.contains("private-") && !json.contains("permission_denied") && !json.contains("sequence") &&
          !json.contains("time_utc") && !json.contains("revision"));
    CHECK(Review::taskLog(rows, {}, {selected}, id, 25, true, false, "txt").isEmpty());
    CHECK(Review::taskLog(rows, {}, {selected}, id, 22, true, true, "txt").isEmpty());
    CHECK(Review::taskLog(store.recentLogEvents(26), {}, {selected}, id, 25, false, true, "txt").isEmpty());
    CHECK(Review::taskLog(std::nullopt, {}, {selected}, id, 25, true, true, "txt").isEmpty());
    row.view = selected;
    // Same-task retries: check the newest raw event before filtering. A previous
    // problem must not qualify a running, successful or cancelled task.
    CHECK(!other.load().isEmpty()); // Observe the released attempt before explicitly claiming it.
    for (int i = 0; i < 25; ++i) {
        row.view["state"] = "等待";
        row.view.remove("errorCode");
        CHECK(other.claimRetry(row) && !store.recentLogEvents(26, true, id));
        row.view = selected;
        CHECK(other.save(row, false));
    }
    const auto retry = preview(id, selected);
    CHECK(retry.value("text").toString().contains("更早的匹配事件已省略"));
    row.view["state"] = "等待";
    CHECK(other.claimRetry(row));
    row.view = selected;
    CHECK(other.save(row, false));
    const auto repeated = preview(id, selected);
    CHECK(repeated.value("text") == retry.value("text") && repeated.value("revision") != retry.value("revision"));
    row.view["state"] = "等待";
    CHECK(other.claimRetry(row));
    row.view["state"] = "已中断";
    row.view["errorCode"] = "interrupted";
    CHECK(other.save(row, false) && preview(id, selected).isEmpty());
    CHECK(preview(id, row.view).value("text").toString().contains("任务中断或取消超时"));
    row.view["state"] = "等待";
    CHECK(other.claimRetry(row));
    row.view["state"] = "已取消";
    CHECK(other.save(row, false) && !store.recentLogEvents(26, true, id));
    row.view["state"] = "等待";
    CHECK(other.claimRetry(row));
    row.view["state"] = "完成";
    row.view["outputs"] = QVariantList{QVariantMap{{"path", dir.filePath("private-output.pdf")}}};
    CHECK(other.save(row, false) && !store.recentLogEvents(26, true, id));
    CHECK(other.clearHistory() && !store.recentLogEvents(26, false, twin));
    std::puts("Scoped task log SQLite: owner, eligibility, isolation, retry staleness, redaction and removal verified.");
    return 0;
}

static int verifyApplicationLog()
{
    namespace Review = TaskHistoryReview;
    QTemporaryDir dir;
    CHECK(dir.isValid());
    TaskStore store(dir.path());
    TaskStore other(dir.path());
    CHECK(store.available() && other.available());
    const QVariantList catalogue{QVariantMap{{"engines", QStringList{"ffmpeg", "tesseract", "private-engine"}},
        {"missing_engines", QStringList{"tesseract"}}, {"label", "private-tool"}},
        QVariantMap{{"engines", QStringList{"LibreOffice"}}}};
    const auto preview = [&](const TaskStore &source) {
        return Review::applicationLog(source.recentLogEvents(Review::applicationLogLimit + 1), catalogue).toUtf8();
    };
    const auto empty = QJsonDocument::fromJson(preview(store)).object();
    const auto readable = [&](const TaskStore &source, int limit, bool problemsOnly) {
        return Review::applicationLog(source.recentLogEvents(limit + 1, problemsOnly),
                                      catalogue, limit, problemsOnly, true, "txt");
    };
    const auto emptyText = readable(store, 100, false);
    CHECK(emptyText.contains(QStringLiteral("暂无已保存的任务事件")) &&
          emptyText.contains(QStringLiteral("ffmpeg：可用")) && emptyText.contains(QStringLiteral("tesseract：缺少")) &&
          emptyText.contains(QStringLiteral("LibreOffice：未知")) && !emptyText.contains("private-"));
    CHECK(readable(store, 50, true).contains(QStringLiteral("暂无失败或中断事件")));
    const auto unavailable = readable(TaskStore(QString{}), 100, false);
    CHECK(unavailable.contains(QStringLiteral("历史暂不可读")) && !unavailable.contains(QStringLiteral("暂无已保存")));
    CHECK(empty.value("history_available").toBool() && empty.value("events").toArray().isEmpty());
    CHECK(!QJsonDocument::fromJson(preview(TaskStore(QString{}))).object().value("history_available").toBool(true));
    const auto engines = empty.value("catalogue_engine_availability").toObject();
    CHECK(engines.size() == 3 && engines.value("ffmpeg").toString() == "available" &&
          engines.value("tesseract").toString() == "missing" && engines.value("LibreOffice").toString() == "unknown");

    const auto id = TaskStore::newId();
    TaskStore::Record row{{{"taskId", id}, {"title", "private-document.pdf"}, {"directory", "private-folder"},
                           {"message", "private-error password=private-password token=private-token"}},
                          {{"inputs", QJsonArray{"private-path"}}, {"params", QJsonObject{{"draft", "private-content"}}}}};
    for (int i = 0; i < Review::applicationLogLimit; ++i) {
        row.view["state"] = i % 2 ? QStringLiteral("运行中") : QStringLiteral("等待");
        CHECK(store.save(row, true));
    }
    const auto exact = QJsonDocument::fromJson(preview(store)).object();
    CHECK(!exact.value("events_truncated").toBool(true) && exact.value("events").toArray().size() == 100);
    CHECK(QJsonDocument::fromJson(preview(other)).object() == empty);
    row.view["state"] = QStringLiteral("失败");
    row.view["errorCode"] = "file_not_found";
    CHECK(store.save(row, false));
    const auto original = store.events(id);
    CHECK(original.size() == 101 && original.first().toMap().value("message").toString().contains("private-token"));
    const auto json = preview(store);
    CHECK(!json.contains("private-") && !json.contains(id.toUtf8()) && !json.contains("time_utc") &&
          !json.contains("password") && !json.contains("token") && json == preview(other));
    CHECK(original == store.events(id));
    const auto report = QJsonDocument::fromJson(json).object();
    const auto events = report.value("events").toArray();
    CHECK(report.value("report").toString() == "application_log" && report.value("events_truncated").toBool() &&
          report.value("event_limit").toInt() == 100 && events.size() == 100);
    CHECK(events.first().toObject().value("phase").toString() == "running" &&
          events.first().toObject().value("since_first_observed_ms").toInt(-1) == 0 &&
          events.last().toObject().value("phase").toString() == "failed" &&
          events.last().toObject().value("attempt").toInt() == 50 &&
          events.last().toObject().value("error_code").toString() == "file_not_found");

    const QVariantList mixed{
        QVariantMap{{"taskId", id}, {"timestamp", 4000}, {"state", "private-phase"}, {"errorCode", "private-code"}},
        QVariantMap{{"taskId", "private-id"}, {"timestamp", 3000}, {"state", QStringLiteral("已取消")}},
        QVariantMap{{"taskId", id}, {"timestamp", 1000}, {"state", QStringLiteral("运行中")}}};
    const auto unknown = Review::applicationLog(mixed, catalogue);
    CHECK(!unknown.contains("private-") && !unknown.contains(id));
    const auto trace = QJsonDocument::fromJson(unknown.toUtf8()).object().value("events").toArray();
    CHECK(trace.at(0).toObject().value("task").toInt() == 1 && trace.at(1).toObject().value("task").toInt() == 2 &&
          trace.at(2).toObject().value("task").toInt() == 1 &&
          trace.at(2).toObject().value("since_first_observed_ms").toInt() == 3000 &&
          trace.at(2).toObject().value("phase").toString() == "unknown" &&
          trace.at(2).toObject().value("error_code").toString() == "unknown_error");
    CHECK(Review::applicationLog(mixed, catalogue, 0).isEmpty());
    CHECK(Review::applicationLog(mixed, catalogue, 101).isEmpty());
    CHECK(Review::applicationLog(mixed, catalogue, 25, true).isEmpty());
    CHECK(Review::applicationLog(mixed, catalogue, 25, true, true, "txt").isEmpty());
    CHECK(Review::applicationLog(mixed, catalogue, 25, false, false, "txt").isEmpty());
    CHECK(Review::applicationLog(mixed, catalogue, 25, false, true, "html").isEmpty());
    CHECK(Review::applicationLog(mixed, catalogue, 99, false, true, "txt").isEmpty());
    const auto anonymous = Review::applicationLog(mixed, catalogue, 25, false, true, "txt");
    CHECK(anonymous.contains("unknown_error") && anonymous.contains(QStringLiteral("3 条事件，涉及 2 个任务")) &&
          !anonymous.contains("private-") && !anonymous.contains(id) && !anonymous.contains("4000"));
    const auto version = QCoreApplication::applicationVersion();
    QCoreApplication::setApplicationVersion("3.0.7\nprivate-account");
    CHECK(!readable(store, 25, false).contains("private-"));
    QCoreApplication::setApplicationVersion(version);

    // Add 24 problems to the existing failure. A 25-match window is still exact.
    for (int i = 0; i < 24; ++i) {
        row.view["taskId"] = TaskStore::newId();
        row.view["state"] = i % 2 ? QStringLiteral("失败") : QStringLiteral("已中断");
        row.view["errorCode"] = i % 2 ? "private-code" : "interrupted";
        CHECK(store.save(row, false));
    }
    const auto filtered = [&](const TaskStore &source, int limit, bool summaryOnly) {
        return Review::applicationLog(source.recentLogEvents(limit + 1, true),
                                      catalogue, limit, true, summaryOnly).toUtf8();
    };
    const auto exactProblems = filtered(store, 25, false);
    const auto exactText = readable(store, 25, true);
    CHECK(!exactText.contains(QStringLiteral("已省略")) && exactText.contains("file_not_found"));
    const auto exactReport = QJsonDocument::fromJson(exactProblems).object();
    CHECK(!exactReport.value("events_truncated").toBool(true) && exactReport.value("events").toArray().size() == 25);
    CHECK(!exactProblems.contains("private-") && !exactProblems.contains(id.toUtf8()));
    row.view["taskId"] = TaskStore::newId();
    row.view["state"] = QStringLiteral("失败");
    row.view["errorCode"] = "permission_denied";
    CHECK(store.save(row, true));
    CHECK(filtered(other, 25, false) == exactProblems); // Current window only.
    CHECK(readable(other, 25, true) == exactText);
    row.view["errorCode"] = "";
    for (int i = 0; i < 28; ++i) {
        row.view["state"] = i % 2 ? QStringLiteral("运行中") : QStringLiteral("等待");
        CHECK(store.save(row, true));
    }
    row.view["state"] = QStringLiteral("已取消");
    CHECK(store.save(row, false));
    const auto problems = filtered(other, 25, false);
    const auto brief = filtered(store, 25, true);
    const auto details = QJsonDocument::fromJson(problems).object();
    const auto summary = QJsonDocument::fromJson(brief).object();
    const auto stats = summary.value("summary").toObject();
    const auto codes = stats.value("error_codes").toObject();
    CHECK(details.value("event_filter").toString() == "failed_or_interrupted" &&
          details.value("events_truncated").toBool() && details.value("event_limit").toInt() == 25 &&
          details.value("events").toArray().size() == 25 &&
          details.value("events").toArray().last().toObject().value("error_code").toString() == "permission_denied");
    CHECK(stats == details.value("summary").toObject() && stats.value("events").toInt() == 25 &&
          stats.value("tasks").toInt() == 25 && stats.value("failed").toInt() == 13 &&
          stats.value("interrupted").toInt() == 12 && codes.value("unknown_error").toInt() == 12 &&
          codes.value("interrupted").toInt() == 12 && codes.value("permission_denied").toInt() == 1 &&
          !codes.contains("file_not_found"));
    CHECK(summary.value("summary_only").toBool() && summary.value("events").toArray().isEmpty() &&
          !brief.contains("private-") && !brief.contains("\"task\"") && !brief.contains("attempt") &&
          !brief.contains("since_first") && !brief.contains("time_utc"));
    const auto fifty = QJsonDocument::fromJson(filtered(store, 50, false)).object();
    CHECK(fifty.value("event_limit").toInt() == 50 && !fifty.value("events_truncated").toBool(true) &&
          fifty.value("events").toArray().size() == 26);
    const auto text = readable(other, 25, true);
    CHECK(text == readable(store, 25, true) && text != exactText && text != readable(other, 50, true) &&
          text.contains(QStringLiteral("仅失败与中断，最近 25 条")) && text.contains(QStringLiteral("已省略")) &&
          text.contains(QStringLiteral("共 25 条事件，涉及 25 个任务。失败 13 次，中断 12 次。")) &&
          text.contains(QStringLiteral("12 次 · interrupted")) && text.contains(QStringLiteral("12 次 · unknown_error")) &&
          text.contains(QStringLiteral("1 次 · permission_denied")) && text.contains(QStringLiteral("访问受限")) &&
          text.indexOf("interrupted") < text.indexOf("permission_denied") && !text.contains("file_not_found") &&
          !text.contains("private-") && !text.contains(id) && !text.contains("attempt") &&
          !text.contains("since_first") && !text.contains("time_utc"));
    const auto output = dir.filePath(QStringLiteral("脱敏 摘要.TXT"));
    const auto write = [&](const QString &path, const QByteArray &bytes) {
        return ReportExports::writeNewTextReport(QFileInfo(path), bytes, "write failed");
    };
    CHECK(!write("relative.txt", text.toUtf8()).isEmpty());
    CHECK(!write(output + ".json", text.toUtf8()).isEmpty() && !QFileInfo::exists(output + ".json"));
    CHECK(!write(output, {}).isEmpty() && !QFileInfo::exists(output));
    CHECK(write(output, text.toUtf8()).isEmpty() && contents(output) == text.toUtf8());
    CHECK(!write(output, exactText.toUtf8()).isEmpty() && contents(output) == text.toUtf8());
    CHECK(original == store.events(id));
    return 0;
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    app.setApplicationVersion("3.0.3");
    CHECK(verifyApplicationLog() == 0);
    CHECK(verifyPendingHistoryRetention() == 0);
    CHECK(verifyScopedLog() == 0);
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
