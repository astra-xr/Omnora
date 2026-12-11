// Standalone QA: links the production catalog, not a model of it.
#include "projectcatalog.h"

#include <QCoreApplication>
#include <QElapsedTimer>
#include <QTemporaryDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <algorithm>
#include <cstdio>
#include <vector>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    for (const int n : {10000, 50000}) {
        QTemporaryDir dir;
        if (!dir.isValid()) return 2;
        QJsonArray members;
        QJsonObject assets, tags;
        for (int i=0; i<n; ++i) {
            const QString id = QString::number(i);
            members.append(id);
            assets[id] = QJsonObject{{"kind","file"},{"path",dir.filePath("sample-"+id+".txt")}};
            if (i % 10 == 0) tags[id] = QJsonArray{"focus"};
        }
        const QJsonObject library{{"id","bench"},{"name","Library"},{"members",members},{"memberTags",tags}};
        const auto fixture = QJsonDocument(QJsonObject{{"version",3},{"projects",QJsonArray{}},
            {"libraries",QJsonArray{library}},{"libraryAssets",assets}}).toJson(QJsonDocument::Compact);
        QFile file(dir.filePath("projects.json"));
        if (!file.open(QIODevice::WriteOnly) || file.write(fixture) != fixture.size()) return 3;
        file.close();
        ProjectCatalog catalog(dir.path());
        std::vector<double> opens, filters;
        for (int run=0; run<8; ++run) {
            QElapsedTimer timer;
            timer.start();
            const auto view = catalog.libraryView();
            const auto rows = view.value("libraries").toList().value(0).toMap().value("members").toList();
            const auto openMs = timer.nsecsElapsed() / 1e6;
            timer.restart();
            const auto matches = ProjectCatalog::filterMembers(rows, {{"source",""},{"tag","focus"}});
            const auto filterMs = timer.nsecsElapsed() / 1e6;
            if (view.contains("error") || rows.size() != n || matches.size() != n / 10) return 4;
            if (run) { opens.push_back(openMs); filters.push_back(filterMs); }
        }
        std::sort(opens.begin(), opens.end());
        std::sort(filters.begin(), filters.end());
        std::printf("%d catalog rows (%lld bytes): median open %.2fms, filter %.2fms\n", n,
                    static_cast<long long>(fixture.size()), opens[3], filters[3]);
    }
}
