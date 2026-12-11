#include "workflowsamples.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

static bool writeFile(const QString &path, const QByteArray &data)
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write(data) == data.size();
}

static QByteArray readFile(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
}

static QVariantMap graph(const QVariantList &nodes)
{
    return QVariantMap{{"nodes", nodes}};
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir fixture;
    CHECK(fixture.isValid());
    CHECK(QDir().mkpath(fixture.filePath("other")));
    const QString first = fixture.filePath(QStringLiteral("样本.txt"));
    const QString second = fixture.filePath(QStringLiteral("other/样本.txt"));
    CHECK(writeFile(first, "first") && writeFile(second, "second"));

    const QVariantMap hash{{"kind", "tool"}, {"tool", "file.hash"},
                           {"params", QVariantMap{{"algorithm", "sha256"}, {"expected", ""}}}};
    const auto allowed = graph({hash, QVariantMap{{"kind", "filter"}}, QVariantMap{{"kind", "approval"}}});
    WorkflowSamples service;
    bool called = false;
    const auto forbidden = [&](const QVariantList &, const QString &) -> QString {
        called = true;
        return QStringLiteral("unexpected dispatch");
    };
    auto badParam = hash;
    badParam["params"] = QVariantMap{{"expected", "non-hex!"}};
    auto unknownParam = hash;
    unknownParam["params"] = QVariantMap{{"unexpected", "sha256"}};
    auto unsupportedTool = hash;
    unsupportedTool["tool"] = "doc.pdf";
    CHECK(!service.prepareAndSubmit(graph({badParam}), {first}, forbidden).isEmpty() && !called);
    CHECK(!service.prepareAndSubmit(graph({unknownParam}), {first}, forbidden).isEmpty() && !called);
    CHECK(!service.prepareAndSubmit(graph({unsupportedTool}), {first}, forbidden).isEmpty() && !called);
    CHECK(!service.prepareAndSubmit(graph({}), {first}, forbidden).isEmpty() && !called);
    CHECK(!service.prepareAndSubmit(allowed, {}, forbidden).isEmpty() && !called);
    CHECK(!service.prepareAndSubmit(allowed, {first, first}, forbidden).isEmpty() && !called);
    CHECK(!service.prepareAndSubmit(allowed, {first, fixture.filePath("missing")}, forbidden).isEmpty() && !called);
    CHECK(!service.prepareAndSubmit(allowed, {"relative.txt"}, forbidden).isEmpty() && !called);
    CHECK(!service.prepareAndSubmit(allowed, {first, second, first, second}, forbidden).isEmpty() && !called);

    const auto large = fixture.filePath("too-large");
    QFile oversized(large);
    CHECK(oversized.open(QIODevice::WriteOnly) && oversized.resize(16 * 1024 * 1024 + 1));
    oversized.close();
    CHECK(!service.prepareAndSubmit(allowed, {large}, forbidden).isEmpty() && !called);

    constexpr qint64 maxFile = 16 * 1024 * 1024;
    const auto createSized = [&](const char *name, qint64 size) {
        const auto path = fixture.filePath(QString::fromLatin1(name));
        QFile file(path);
        return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.resize(size) ? path : QString{};
    };
    const auto edge1 = createSized("edge1", maxFile);
    const auto edge2 = createSized("edge2", maxFile);
    CHECK(!edge1.isEmpty() && !edge2.isEmpty());
    CHECK(!service.prepareAndSubmit(allowed, {edge1, edge2, first}, forbidden).isEmpty() && !called);
    QString exactRoot;
    const auto exact = [&](const QVariantList &copies, const QString &output) -> QString {
        if (copies.size() != 2 || QFileInfo(copies[0].toString()).size() != maxFile ||
            QFileInfo(copies[1].toString()).size() != maxFile)
            return QStringLiteral("unexpected size");
        exactRoot = QFileInfo(output).absolutePath();
        return {};
    };
    CHECK(service.prepareAndSubmit(allowed, {edge1, edge2}, exact).isEmpty());
    CHECK(!exactRoot.isEmpty() && QFileInfo::exists(exactRoot));
    service.clear();
    CHECK(!QFileInfo::exists(exactRoot));

    QString rejectedRoot;
    const auto reject = [&](const QVariantList &copies, const QString &output) {
        rejectedRoot = QFileInfo(output).absolutePath();
        return copies.size() != 1 || readFile(copies.front().toString()) != "first"
            ? QStringLiteral("unexpected fixture") : QStringLiteral("queue rejected fixture");
    };
    CHECK(service.prepareAndSubmit(allowed, {first}, reject) == "queue rejected fixture");
    CHECK(!rejectedRoot.isEmpty() && !QFileInfo::exists(rejectedRoot));

    QStringList roots;
    const auto accept = [&](const QVariantList &copies, const QString &output) -> QString {
        if (copies.size() != 2 || copies[0] == copies[1] ||
            QFileInfo(copies[0].toString()).fileName() != QFileInfo(copies[1].toString()).fileName() ||
            readFile(copies[0].toString()) != "first" || readFile(copies[1].toString()) != "second" ||
            !QDir().mkpath(output) || !writeFile(QDir(output).filePath("fixture"), "temporary"))
            return QStringLiteral("unexpected snapshot");
        roots.append(QFileInfo(output).absolutePath());
        return {};
    };
    for (int i = 0; i < 16; ++i)
        CHECK(service.prepareAndSubmit(allowed, {first, second}, accept).isEmpty());
    CHECK(!service.prepareAndSubmit(allowed, {first}, forbidden).isEmpty() && !called);
    CHECK(roots.size() == 16 && QFileInfo::exists(roots.front()) && QFileInfo::exists(roots.back()));
    service.clear();
    for (const auto &root : roots) CHECK(!QFileInfo::exists(root));
    CHECK(service.prepareAndSubmit(allowed, {first, second}, accept).isEmpty());
    const auto afterClear = roots.back();
    service.clear();
    CHECK(!QFileInfo::exists(afterClear));
    QString onExit;
    {
        WorkflowSamples other;
        CHECK(other.prepareAndSubmit(allowed, {first, second}, accept).isEmpty());
        onExit = roots.back();
        CHECK(QFileInfo::exists(onExit));
    }
    CHECK(!QFileInfo::exists(onExit) && readFile(first) == "first" && readFile(second) == "second");
}
