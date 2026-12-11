// Standalone QtCore regression: compile with Qt6Core and include desktop/.
#include "../desktop/historyreview.h"
#include <QCoreApplication>
#include <cassert>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const auto make = [](QString root, QString state, QVariantList rows) {
        return QVariantMap{{"directory", root}, {"state", state}, {"outputs", rows}};
    };
    const auto item = [](QString path, qint64 size) {
        return QVariantMap{{"path", path}, {"folder", false}, {"bytes", size}};
    };
    const auto old = make("/old", "完成", {item("/old/nested/same.txt", 100),
        item("/old/gone.bin", 0), item("/old/unknown.bin", -1)});
    const auto latest = make("/new", "完成", {item("/new/nested/same.txt", 201),
        item("/new/new.bin", 22), item("/new/unknown.bin", 2)});
    const auto comparison = HistoryReview::compare(old, latest);
    assert(comparison.value("comparable").toBool());
    assert(comparison.value("added").toInt() == 1 && comparison.value("removed").toInt() == 1);
    assert(comparison.value("resized").toInt() == 1 && comparison.value("sizeUnknown").toInt() == 1);
    const auto changes = comparison.value("changes").toList();
    assert(changes.size() == 3);
    bool sizeValidated = false;
    for (const auto &entry : changes) {
        const auto row = entry.toMap();
        assert(!QDir::isAbsolutePath(row.value("path").toString()));
        if (row.value("kind").toString() == "size") {
            sizeValidated = row.value("path").toString() == "nested/same.txt" &&
                row.value("beforeBytes").toLongLong() == 100 && row.value("afterBytes").toLongLong() == 201;
        }
    }
    assert(sizeValidated);

    const auto failed = make("/old", "失败", {});
    const auto retry = HistoryReview::compare(failed, latest);
    assert(retry.value("recovered").toBool());
    assert(!retry.value("comparable").toBool() && !retry.contains("changes"));
    assert(!HistoryReview::compare(latest, failed).value("recovered").toBool());
    assert(!HistoryReview::compare(make("/old", "完成", {item("/old/sub/../../escape", 1)}),
                                   latest).value("comparable").toBool());
    assert(!HistoryReview::compare(make("/old", "完成", {item("/older/prefix", 1)}),
                                   latest).value("comparable").toBool());
    assert(!HistoryReview::compare(make("/old", "完成", {item("/old/a", 1), item("/old/a", 2)}),
                                   latest).value("comparable").toBool());
}
