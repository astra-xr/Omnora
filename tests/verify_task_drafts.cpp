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
    for (int i = 0; i < 20; ++i) drafts.remember(QString::number(i), "A", sample);
    CHECK(drafts.ids("A").size() == 20 && drafts.ids("A").first() == "19" && drafts.review("id", "A", {}).isEmpty());
    drafts.clear();
    CHECK(drafts.ids("A").isEmpty() && drafts.review("19", "A", {}).isEmpty());
    return 0;
}
