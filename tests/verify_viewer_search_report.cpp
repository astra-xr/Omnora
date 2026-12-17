#include "documentviewerservice.h"
#include "viewersearchreport.h"

#include <QCoreApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QTemporaryDir>
#include <QThread>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

namespace {
const auto needle = QStringLiteral("private-keyword");
const auto tempRoot = [] { return QDir(QDir::temp().canonicalPath()).filePath("omnora-search-report-XXXXXX"); };

QJsonObject matched(int index, const QString &scope, const QString &kind, const QString &snippet,
                    int part = 0, int start = 0, bool limited = false)
{
    return QJsonObject{{"index", index}, {"status", "match"}, {"scope", scope}, {"limited", limited},
        {"name", "not-from-worker/C:/private-worker-name"}, {"path", "/private-worker-path"},
        {"hit", QJsonObject{{"kind", kind}, {"part", part}, {"start", start},
            {"matchToken", "private-match-token"}, {"title", "private-section-name"},
            {"streamRevision", "private-stream-revision"}, {"snippet", snippet}}}};
}

QJsonObject sample(const QString &query)
{
    auto table = matched(2, "preview", "table", QStringLiteral("表格片段😀"), 1, 12, true);
    auto tableHit = table.value("hit").toObject();
    tableHit.insert("row", 2);
    tableHit.insert("column", 1);
    table.insert("hit", tableHit);
    auto stream = matched(3, "stream", "stream", QStringLiteral("流式片段"), 0, 1);
    auto streamHit = stream.value("hit").toObject();
    streamHit.insert("byteOffset", 7 * 1024 * 1024);
    stream.insert("hit", streamHit);
    const auto text = matched(0, "preview", "text", QStringLiteral("样例😀\r\n") + query +
        QStringLiteral("\u202e\u2066\u2029片段中的 C:/private-sample.txt"), 2, 13);
    const QJsonObject skip{{"index", 1}, {"status", "skipped"}, {"scope", "none"}, {"limited", true},
        {"reason", "pdf"}, {"message", "/private-raw-diagnostic"}};
    const QJsonObject miss{{"index", 4}, {"status", "miss"}, {"scope", "preview"}, {"limited", false}};
    const auto unselected = matched(5, "preview", "text", "private-unselected-excerpt");
    return QJsonObject{{"query", query}, {"files", QJsonArray{table, stream, text, skip, miss, unselected}},
        {"matchCount", 4}, {"skipCount", 1}, {"limited", true}};
}

QStringList samplePaths()
{
    return {QStringLiteral("C:\\private-parent\\笔记😀.md"),
            QStringLiteral("C:\\private-parent\\private-skipped.pdf"),
            QStringLiteral("/private-parent/数据.csv"),
            QStringLiteral("/private-parent/长日志.txt"),
            QStringLiteral("/private-parent/private-nomatch.md"),
            QStringLiteral("/private-parent/private-unselected.txt")};
}

QByteArray readFile(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
}

bool writeFile(const QString &path, const QByteArray &bytes)
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write(bytes) == bytes.size();
}

int verifyProjection()
{
    ViewerSearchReport report;
    const QVariantList selected{3.0, 0, 2};
    const auto result = sample(needle);
    const auto paths = QJsonArray::fromStringList(samplePaths());
    CHECK(report.capture(7, paths, result));
    const auto anonymous = report.preview(7, selected, false, false);
    CHECK(anonymous.startsWith(QStringLiteral("万象 · 跨文档查找摘要")));
    CHECK(anonymous.contains(QStringLiteral("仅本次所选命中：3 份")));
    CHECK(anonymous.contains(QStringLiteral("文件名：未包含 · 原文片段：未包含")));
    CHECK(anonymous.contains(QStringLiteral("本次查找存在跳过或截断")));
    CHECK(anonymous.contains(QStringLiteral("第 3 节 · 预览内 UTF-16 偏移 13")));
    CHECK(anonymous.contains(QStringLiteral("第 2 张表 · B3（第 3 行，第 2 列） · 单元格内 UTF-16 偏移 12")));
    CHECK(anonymous.contains(QStringLiteral("分段原文 · 字节偏移 7340032")));
    CHECK(!anonymous.contains(QStringLiteral("文档 2")) && !anonymous.contains(QStringLiteral("文档 5")) &&
          !anonymous.contains(QStringLiteral("文档 6")));
    CHECK(anonymous.indexOf(QStringLiteral("文档 1")) < anonymous.indexOf(QStringLiteral("文档 3")) &&
          anonymous.indexOf(QStringLiteral("文档 3")) < anonymous.indexOf(QStringLiteral("文档 4")));
    CHECK(!anonymous.contains("private-") && !anonymous.contains(QStringLiteral("流式片段")) &&
          !anonymous.contains(QStringLiteral("数据.csv")));
    const auto names = report.preview(7, selected, true, false);
    CHECK(names.contains(QStringLiteral("笔记😀.md")) && names.contains(QStringLiteral("数据.csv")) &&
          !names.contains("private-") && !names.contains(QStringLiteral("流式片段")));
    const auto excerpts = report.preview(7, selected, false, true);
    CHECK(excerpts.contains(QStringLiteral("表格片段😀")) && excerpts.contains(QStringLiteral("流式片段")) &&
          excerpts.contains(QStringLiteral("片段可能含关键词、路径或其他敏感内容")));
    CHECK(excerpts.contains(needle) && excerpts.contains("C:/private-sample.txt") &&
          !excerpts.contains(QStringLiteral("数据.csv")) && !excerpts.contains("private-unselected-") &&
          !excerpts.contains("private-section-name") && !excerpts.contains("private-parent"));
    CHECK(!excerpts.contains(QChar(u'\u202e')) && !excerpts.contains(QChar(u'\u2066')) &&
          !excerpts.contains(QChar(u'\u2029')) && !excerpts.contains(QLatin1Char('\r')));
    CHECK(report.preview(7, selected, true, true).contains(QStringLiteral("长日志.txt")));
    CHECK(report.preview(7, {0, 2, 3}, false, false) == anonymous);
    for (const auto &selection : {QVariantList{}, QVariantList{2, 2}, QVariantList{1}, QVariantList{4},
                                  QVariantList{6}, QVariantList{-1}, QVariantList{2.5},
                                  QVariantList{true}, QVariantList{QStringLiteral("2")}})
        CHECK(report.preview(7, selection, false, false).isEmpty());
    CHECK(report.preview(8, selected, false, false).isEmpty());

    // A malformed reply never leaves a formerly valid snapshot publishable.
    const auto assertInvalid = [&](const QJsonObject &invalid) {
        return !report.capture(8, paths, invalid) && report.preview(7, selected, false, false).isEmpty() &&
            report.preview(8, selected, false, false).isEmpty();
    };
    auto invalid = result;
    invalid.insert("matchCount", 42);
    CHECK(assertInvalid(invalid));
    invalid = result;
    invalid.insert("limited", false);
    CHECK(assertInvalid(invalid));
    auto files = result.value("files").toArray();
    files.replace(3, files.at(2));
    invalid = result;
    invalid.insert("files", files);
    CHECK(assertInvalid(invalid));
    for (const auto &coordinate : {std::pair{"row", QJsonValue(5000)}, std::pair{"column", QJsonValue(-1)},
                                  std::pair{"part", QJsonValue(100)}, std::pair{"start", QJsonValue(2.5)}}) {
        files = result.value("files").toArray();
        auto entry = files.at(0).toObject();
        auto hit = entry.value("hit").toObject();
        hit.insert(coordinate.first, coordinate.second);
        entry.insert("hit", hit);
        files.replace(0, entry);
        invalid.insert("files", files);
        CHECK(assertInvalid(invalid));
    }
    files = result.value("files").toArray();
    auto table = files.at(0).toObject();
    auto hit = table.value("hit").toObject();
    hit["column"] = 26;
    table["hit"] = hit;
    files.replace(0, table);
    invalid.insert("files", files);
    CHECK(report.capture(13, paths, invalid) && report.preview(13, {2}, false, false).contains("AA3"));

    QJsonArray full, fullPaths;
    QVariantList every;
    for (int i = 0; i < 32; ++i) {
        full.append(matched(i, "preview", "text", QString(4000, QChar(u'文'))));
        fullPaths.append("/private-parent/" + QString(1000, QChar(u'件')) + QStringLiteral(".txt"));
        every.append(i);
    }
    CHECK(report.capture(11, fullPaths, {{"files", full}, {"matchCount", 32}, {"skipCount", 0}, {"limited", false}}));
    const auto maximum = report.preview(11, every, true, true);
    CHECK(!maximum.isEmpty() && maximum.toUtf8().size() < 128 * 1024 && !maximum.contains("private-parent"));
    full.append(matched(32, "preview", "text", "unexpected"));
    fullPaths.append("/name");
    CHECK(!report.capture(12, fullPaths, {{"files", full}, {"matchCount", 33}, {"skipCount", 0}, {"limited", false}}));
    std::puts("Projection: selected slots only, bounded coordinates, A1 labels, privacy and independent flags verified.");
    return 0;
}

int verifySave()
{
    ViewerSearchReport report;
    QTemporaryDir dir(tempRoot());
    CHECK(dir.isValid());
    const auto result = sample(needle);
    CHECK(report.capture(33, QJsonArray::fromStringList(samplePaths()), result));
    const QVariantList rows{0, 2};
    const auto reviewed = report.preview(33, rows, false, false);
    CHECK(!reviewed.isEmpty());
    const auto url = [&](const QString &name) { return QUrl::fromLocalFile(dir.filePath(name)); };
    const auto save = [&](const QUrl &destination) { return report.save(33, rows, false, false, reviewed, destination); };
    const auto final = url(QStringLiteral("摘要.TXT"));
    CHECK(!report.save(33, rows, false, false, reviewed + "edited", final).isEmpty());
    CHECK(!report.save(33, rows, true, false, reviewed, final).isEmpty());
    CHECK(!report.save(34, rows, false, false, reviewed, final).isEmpty());
    CHECK(!save(url("bad.json")).isEmpty() && !save(url("subfolder/elsewhere.txt")).isEmpty());
    CHECK(!save(QUrl("https://invalid.test/result.txt")).isEmpty() &&
          !save(QUrl("file://invalid.test/result.txt")).isEmpty() &&
          !save(QUrl("file:////invalid.test/result.txt")).isEmpty() &&
          !save(QUrl("qrc:/report.txt")).isEmpty() && !save(QUrl("file:relative.txt")).isEmpty());
    auto transformed = final;
    transformed.setQuery("shadow");
    CHECK(!save(transformed).isEmpty());
    transformed = final;
    transformed.setFragment("shadow");
    CHECK(!save(transformed).isEmpty());
    CHECK(QDir(dir.path()).entryList(QDir::AllEntries | QDir::Hidden | QDir::NoDotAndDotDot).isEmpty());
    CHECK(save(final).isEmpty() && readFile(final.toLocalFile()) == reviewed.toUtf8());
    CHECK(!save(final).isEmpty() && readFile(final.toLocalFile()) == reviewed.toUtf8());
    CHECK(writeFile(dir.filePath("existing.txt"), "kept"));
    CHECK(!save(url("existing.txt")).isEmpty() && readFile(dir.filePath("existing.txt")) == "kept");
#ifdef Q_OS_UNIX
    CHECK(QDir(dir.path()).mkpath("real/sub"));
    CHECK(QFile::link(dir.filePath("existing.txt"), dir.filePath("existing-link.txt")));
    CHECK(QFile::link(dir.filePath("real"), dir.filePath("parent-link")));
    CHECK(QFile::link(dir.filePath("absent-future.txt"), dir.filePath("dangling.txt")));
    CHECK(!save(url("existing-link.txt")).isEmpty() && !save(url("dangling.txt")).isEmpty());
    CHECK(!save(url("parent-link/sub/escaped.txt")).isEmpty() && !QFileInfo::exists(dir.filePath("real/sub/escaped.txt")));
    CHECK(!save(url("parent-link/../misleading.txt")).isEmpty() && !QFileInfo::exists(dir.filePath("misleading.txt")));
    CHECK(!QFileInfo::exists(dir.filePath("absent-future.txt")) && readFile(dir.filePath("existing.txt")) == "kept");
#elif defined(Q_OS_WIN)
    CHECK(!save(url("existing.txt:shadow.txt")).isEmpty() && !save(url("NUL.txt")).isEmpty());
    CHECK(!save(url("directory. /escaped.txt")).isEmpty());
#endif
    CHECK(QDir(dir.path()).entryList({".omnora-report-*"}, QDir::Files | QDir::Hidden).isEmpty());
    report.clear();
    CHECK(!save(url("after-cancel.txt")).isEmpty() && !QFileInfo::exists(dir.filePath("after-cancel.txt")));
    std::puts("Save: local UTF-8 bytes, no overwrite, no linked/remote destinations, no stale or forged report.");
    return 0;
}

bool waitFor(const std::function<bool()> &done)
{
    QElapsedTimer timer;
    timer.start();
    while (timer.elapsed() < 10000) {
        QCoreApplication::processEvents();
        if (done()) return true;
        QThread::msleep(5);
    }
    return false;
}

int workerFixture()
{
    QFile output, input;
    output.open(stdout, QIODevice::WriteOnly);
    input.open(stdin, QIODevice::ReadOnly);
    const auto query = QJsonDocument::fromJson(input.readAll()).object().value("query").toString();
    const auto reply = query == "simulate-error"
        ? QJsonObject{{"error", "private-error-diagnostic"}, {"protocol_version", 1}}
        : QJsonObject{{"result", sample(query)}, {"protocol_version", 1}};
    output.write(QJsonDocument(reply).toJson(QJsonDocument::Compact));
    output.flush();
    return 0;
}

int verifyService()
{
    DocumentViewerService service([](QProcess &process, const QVariantMap *) {
        process.setProgram(QCoreApplication::applicationFilePath());
    });
    quint32 ready = 0;
    QString error;
    QObject::connect(&service, &DocumentViewerService::searchReady,
        [&](const QVariantMap &, const QString &message, quint32 id) { error = message; ready = id; });
    const QVariantList rows{0, 2};
    const auto report = [&](quint32 id) { return service.searchReport(id, rows, false, false); };
    const auto paths = samplePaths();
    service.searchCollection(paths, needle, 51);
    CHECK(report(51).isEmpty());
    CHECK(waitFor([&]{ return ready == 51; }) && error.isEmpty());
    const auto first = report(51);
    CHECK(!first.isEmpty());
    service.searchCollection(paths, needle, 52);
    CHECK(report(51).isEmpty() && report(52).isEmpty());
    CHECK(waitFor([&]{ return ready == 52; }) && error.isEmpty());
    CHECK(report(52) == first && report(51).isEmpty());
    service.cancelCollectionSearch(); // Clear a completed result while idle, too.
    CHECK(report(52).isEmpty());
    service.searchCollection(paths, needle, 53);
    CHECK(waitFor([&]{ return ready == 53; }) && !report(53).isEmpty());
    service.searchCollection(paths, "simulate-error", 54);
    CHECK(waitFor([&]{ return ready == 54; }) && !error.isEmpty() && !error.contains("private-error"));
    CHECK(report(54).isEmpty() && report(53).isEmpty());
    service.searchCollection(paths, needle, 55);
    service.cancelCollectionSearch();
    QCoreApplication::processEvents();
    CHECK(ready == 54 && report(55).isEmpty());
    service.searchCollection(paths, needle, 56);
    CHECK(waitFor([&]{ return ready == 56; }) && !report(56).isEmpty());
    service.searchCollection({}, needle, 57);
    CHECK(ready == 57 && !error.isEmpty() && report(57).isEmpty() && report(56).isEmpty());
    std::puts("Service: distinct successful generations, stale/cancel failure invalidation and safe errors verified.");
    return 0;
}

int verifyRealWorker(const QString &python, const QString &workerRoot)
{
    QTemporaryDir dir(tempRoot());
    CHECK(dir.isValid());
    const QStringList inputs{dir.filePath(QStringLiteral("读书笔记.md")), dir.filePath(QStringLiteral("数据.csv")),
        dir.filePath(QStringLiteral("长日志.txt")), dir.filePath("excluded.pdf")};
    auto large = QByteArray(2 * 1024 * 1024 + 128, 'x') + '\n';
    const auto exactByte = large.size();
    large += needle.toUtf8() + '\n';
    CHECK(writeFile(inputs.at(0), QStringLiteral("# 文献\n😀 %1\n").arg(needle).toUtf8()));
    CHECK(writeFile(inputs.at(1), QStringLiteral("x,y\r\nno,no\r\nx,\"😀前文\r\n%1\"\r\n").arg(needle).toUtf8()));
    CHECK(writeFile(inputs.at(2), large) && writeFile(inputs.at(3), "%PDF-1.4\n"));
    DocumentViewerService service([&](QProcess &process, const QVariantMap *) {
        process.setProgram(python);
        process.setWorkingDirectory(workerRoot);
    });
    quint32 ready = 0;
    QString error;
    QObject::connect(&service, &DocumentViewerService::searchReady,
        [&](const QVariantMap &, const QString &message, quint32 id) { error = message; ready = id; });
    service.searchCollection(inputs, needle, 88);
    CHECK(waitFor([&]{ return ready == 88; }) && error.isEmpty());
    const QVariantList rows{0, 1, 2};
    const auto report = service.searchReport(88, rows, false, false);
    CHECK(report.contains(QStringLiteral("B3")) && report.contains(QStringLiteral("单元格内 UTF-16 偏移 5")));
    CHECK(report.contains(QStringLiteral("字节偏移 %1").arg(exactByte)) && !report.contains(needle) &&
          !report.contains(QStringLiteral("读书笔记")) && !report.contains("excluded.pdf") && !report.contains(dir.path()));
    CHECK(service.searchReport(88, rows, true, true).contains(needle));
    const auto dest = QUrl::fromLocalFile(dir.filePath(QStringLiteral("实测摘要.txt")));
    CHECK(service.saveSearchReport(88, rows, false, false, report, dest).isEmpty());
    CHECK(readFile(dest.toLocalFile()) == report.toUtf8() && readFile(inputs.at(2)) == large);
    std::puts("Real worker: Markdown, quoted CSV/UTF-16, >2 MiB stream offset, excluded PDF and exact TXT bytes verified.");
    return 0;
}
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const auto args = app.arguments();
    if (args.size() == 4 && args.at(1) == "-B" && args.at(2) == "-m" && args.at(3) == "formabox")
        return 1;
    if (args.size() == 5 && args.at(1) == "-B" && args.at(2) == "-m" && args.at(3) == "formabox" &&
            args.at(4) == "document-collection-search")
        return workerFixture();
    if (verifyProjection() || verifySave() || verifyService()) return 1;
    return args.size() == 4 && args.at(1) == "--live-worker" ? verifyRealWorker(args.at(2), args.at(3)) : 0;
}
