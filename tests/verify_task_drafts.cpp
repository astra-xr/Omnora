#include "taskdrafts.h"
#include <QCoreApplication>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QTemporaryDir>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir dir;
    CHECK(dir.isValid());
    const auto first = dir.filePath(QStringLiteral("第一张.png"));
    const auto second = dir.filePath("second.png");
    const auto third = dir.filePath("new.png");
    for (const auto &path : {first, second, third}) {
        QFile file(path);
        CHECK(file.open(QIODevice::NewOnly | QIODevice::WriteOnly) && file.write("test") == 4);
    }
    const QVariantList fields{
        QVariantMap{{"key", "format"}, {"kind", "choice"}, {"default", "jpg"}, {"choices", QStringList{"jpg", "png"}}},
        QVariantMap{{"key", "quality"}, {"kind", "number"}, {"default", "85"}},
        QVariantMap{{"key", "keep_dimensions"}, {"kind", "bool"}, {"default", "false"}},
        QVariantMap{{"key", "retry_sources"}, {"kind", "internal"}, {"default", ""}}};
    const QVariantMap spec{{"id", "image.compress"}, {"params", fields}};
    const QJsonObject request{{"tool", "image.compress"}, {"inputs", QJsonArray{first, second}},
                              {"params", QJsonObject{{"format", "png"}, {"quality", "71"}, {"keep_dimensions", true}}},
                              {"output", "no-old-path"}, {"_presetUsageKey", "no-old-key"}, {"output_commit_id", "no-old-token"}};
    const auto sample = TaskDrafts::capture(request, spec);
    CHECK(sample.originals.size() == 2 && sample.values.size() == 3 && sample.values.value("quality") == "71" &&
          sample.values.value("keep_dimensions") == "true" && !sample.values.contains("retry_sources"));
    const auto refused = [&](const QString &key, const QJsonValue &value) {
        auto changed = request;
        changed[key] = value;
        return TaskDrafts::capture(changed, spec).tool.isEmpty();
    };
    CHECK(refused("workflow", QJsonObject{}) && refused("steps", QJsonArray{}) && refused("native_plugin", "plugin"));
    CHECK(refused("inputs", QJsonArray{}) && refused("inputs", QJsonArray{first, first}) &&
          refused("inputs", QJsonArray{dir.path()}) && refused("inputs", QJsonArray{"//server/share/path.png"}) &&
          refused("inputs", QJsonArray{first, first + ".missing"}));
    for (const auto &bad : {QJsonObject{{"password", ""}}, QJsonObject{{"unknown", "marker"}},
                            QJsonObject{{"retry_sources", "marker"}}, QJsonObject{{"format", "not-a-choice"}},
                            QJsonObject{{"quality", "80\nsecret"}}, QJsonObject{{"quality", QJsonArray{}}}})
        CHECK(refused("params", bad));
    for (const auto *id : {"doc.markdown", "privacy.decrypt", "audio.transcribe", "unknown", "folder.batch"}) {
        auto blocked = request;
        blocked["tool"] = id;
        CHECK(TaskDrafts::capture(blocked, {{"id", id}, {"params", fields}}).tool.isEmpty());
    }
    TaskDrafts drafts;
    drafts.remember("id", "A", sample);
    CHECK(drafts.ids("A") == QStringList{"id"} && drafts.ids("B").isEmpty());
    CHECK(drafts.review("id", "B", {}).isEmpty() && drafts.review("other", "A", {}).isEmpty());
    const auto review = drafts.review("id", "A", {third});
    const auto bytes = QJsonDocument::fromVariant(review).toJson();
    CHECK(!bytes.contains("no-old-") && !bytes.contains("retry_sources"));
    CHECK(review.value("workspace").toList().first().toMap().value("path") == third &&
          review.value("originals").toList() == sample.originals);
    CHECK(!drafts.review("id", "A", {first, first}).value("workspaceValid").toBool());
    QVariantList tooMany;
    for (int i = 0; i < 65; ++i) tooMany.append(dir.filePath(QString::number(i)));
    CHECK(!drafts.review("id", "A", tooMany).value("workspaceValid").toBool());
    CHECK(!drafts.review("id", "A", {QString(32769, 'x')}).value("workspaceValid").toBool());
    const auto alias = dir.path() + "/missing/../second.png";
    const auto aliasRow = drafts.review("id", "A", {alias}).value("workspace").toList().first().toMap();
    CHECK(aliasRow.value("path") == alias && aliasRow.contains("issue"));
    CHECK(QFile::rename(first, first + ".moved"));
    QFile changed(second);
    CHECK(changed.open(QIODevice::Append) && changed.write("change") == 6);
    changed.close();
    const auto after = drafts.review("id", "A", {second});
    CHECK(after.value("originals").toList().first().toMap().contains("issue") &&
          after.value("originals").toList().last().toMap().contains("issue") &&
          after.value("workspace").toList().first().toMap().contains("issue"));
#ifndef Q_OS_WIN
    CHECK(QFile::link(third, first));
    CHECK(TaskDrafts::capture(request, spec).tool.isEmpty());
#endif
    // Failure recovery is an opt-in alternative for a changed current file, never
    // a relaxation of the original-file checks (or the successful-task policy).
    drafts.remember("failed", "A", sample, true);
    const auto row = [](const QVariantMap &preview, const char *source, int index) {
        return preview.value(source).toList().value(index).toMap();
    };
    const auto current = drafts.review("failed", "A", {second, third, first});
    CHECK(current.value("fromFailure").toBool() && current.value("workspaceValid").toBool());
    CHECK(row(current, "originals", 1).contains("issue") && !row(current, "originals", 1).contains("revisedInput"));
    const auto correction = row(current, "workspace", 0);
    CHECK(correction.value("path") == second && correction.value("bytes").toLongLong() == 10 &&
          correction.value("revisedInput").toBool() && !correction.contains("issue"));
    CHECK(row(current, "workspace", 1).value("path") == third && !row(current, "workspace", 1).contains("revisedInput"));
    // first is either missing or (on Unix) a symlink; neither is a current revision.
    CHECK(row(current, "workspace", 2).contains("issue") && !row(current, "workspace", 2).contains("revisedInput"));
    CHECK(drafts.review("failed", "B", {second}).isEmpty());
    CHECK(row(drafts.review("failed", "A", {alias}), "workspace", 0).contains("issue"));
    CHECK(!drafts.review("failed", "A", {second, second}).value("workspaceValid").toBool());
    CHECK(!after.value("fromFailure").toBool() && !row(after, "workspace", 0).contains("revisedInput"));

    CHECK(changed.open(QIODevice::Append) && changed.write("!") == 1);
    changed.close();
    const auto newer = drafts.review("failed", "A", {second, third, first});
    CHECK(row(newer, "workspace", 0).value("bytes").toLongLong() == 11 &&
          row(newer, "workspace", 0) != correction && row(newer, "workspace", 0).value("revisedInput").toBool());
    CHECK(row(newer, "originals", 1) == row(current, "originals", 1));
    CHECK(QFile::rename(second, second + ".moved"));
    const auto missing = row(drafts.review("failed", "A", {second}), "workspace", 0);
    CHECK(missing.contains("issue") && !missing.contains("revisedInput"));

    // Local retry evicts the old attempt. Repeated completions for the same ID
    // replace rather than multiply the entry; another successful draft survives.
    CHECK(drafts.forget("failed") && !drafts.forget("failed"));
    CHECK(drafts.review("failed", "A", {third}).isEmpty() && drafts.ids("A") == QStringList{"id"});
    auto replacement = sample;
    replacement.values["quality"] = "42";
    drafts.remember("failed", "A", sample, true);
    drafts.remember("failed", "A", replacement);
    CHECK(drafts.ids("A") == (QStringList{"failed", "id"}));
    const auto completed = drafts.review("failed", "A", {third});
    CHECK(!completed.value("fromFailure").toBool() && completed.value("params").toMap().value("quality") == "42");
    CHECK(drafts.review("id", "A", {}).value("params").toMap().value("quality") == "71");
    for (int i = 0; i < 20; ++i) drafts.remember(QString::number(i), "A", sample);
    CHECK(drafts.ids("A").size() == 20 && drafts.ids("A").first() == "19" && drafts.review("id", "A", {}).isEmpty());
    drafts.clear();
    CHECK(drafts.ids("A").isEmpty() && drafts.review("19", "A", {}).isEmpty());
    return 0;
}
