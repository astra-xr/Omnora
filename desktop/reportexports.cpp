#include "reportexports.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSet>
#include <QTemporaryFile>

namespace ReportExports {
static QString writeNewReport(const QFileInfo &target, const QByteArray &data, const QString &failure) {
 if (target.exists() || target.isSymLink() || target.isJunction())
  return QStringLiteral("目标已存在，请选择新文件名");
 QTemporaryFile temporary(target.dir().filePath(".omnora-report-XXXXXX"));
 if (!temporary.open() || temporary.write(data) != data.size() || !temporary.flush() ||
     !temporary.rename(target.absoluteFilePath()))
  return failure;
 temporary.setAutoRemove(false);
 return {};
}

QString writeNewJsonReport(const QFileInfo &target, const QByteArray &data, const QString &failure) {
 if (!target.isAbsolute() || target.suffix().compare("json", Qt::CaseInsensitive) != 0)
  return QStringLiteral("请选择本地 JSON 文件位置");
 return writeNewReport(target, data, failure);
}

QString writeNewTextReport(const QFileInfo &target, const QByteArray &data, const QString &failure) {
 if (!target.isAbsolute() || target.suffix().compare("txt", Qt::CaseInsensitive) != 0)
  return QStringLiteral("请选择本地 TXT 文件位置");
 if (data.isEmpty()) return failure;
 return writeNewReport(target, data, failure);
}

QByteArray libraryMaintenanceReport(const QVariantMap &snapshot, bool includePaths) {
 const auto mode = snapshot.value("mode").toString();
 const bool check = mode == "reference_check";
 const bool committed = mode == "relocation_commit";
 if (!check && !committed && mode != "relocation_preview") return {};
 const auto rows = snapshot.value("rows").toList();
 const auto selected = snapshot.value("selected").toStringList();
 const int checked = snapshot.value("checked").toInt();
 if (rows.size() > 200 || selected.size() > rows.size() ||
     (check && (checked < rows.size() || checked > 200)) || (committed && selected.isEmpty()))
  return {};

 static const QSet<QString> knownIssues{"missing", "denied", "changed", "unsafe", "unavailable", "remote"};
 QJsonArray entries;
 QJsonObject reasons;
 int eligible = 0;
 int chosen = 0;
 for (const auto &value : rows) {
  const auto row = value.toMap();
  const bool ready = !check && row.value("ready").toBool();
  const bool picked = ready && selected.contains(row.value("assetId").toString());
  eligible += ready;
  chosen += picked;
  QString outcome = check ? "issue" : "blocked";
  if (ready) outcome = picked ? (committed ? "applied" : "selected") : "available";
  QJsonObject entry{{"number", int(entries.size()) + 1}, {"outcome", outcome}};
  if (!ready) {
   auto issue = row.value("issue").toString();
   if (!knownIssues.contains(issue))
    issue = !check && !row.value("error").toString().isEmpty() ? "reference_conflict" : "other";
   entry.insert("issue", issue);
   reasons[issue] = reasons.value(issue).toInt() + 1;
  }
  if (includePaths) {
   entry.insert("path", row.value("path").toString());
   if (!check) entry.insert("candidate_path", row.value("replacement").toString());
  }
  entries.append(entry);
 }
 if (chosen != selected.size()) return {};

 const int count = int(entries.size());
 const QJsonObject counts = check ?
     QJsonObject{{"checked", checked}, {"healthy", checked - count}, {"issues", count}} :
     QJsonObject{{"candidates", count}, {"eligible", eligible}, {"blocked", count - eligible},
                 {"selected", chosen}, {"applied", committed ? chosen : 0}};
 return QJsonDocument(QJsonObject{{"schema_version", 1}, {"report", mode},
     {"application_version", QCoreApplication::applicationVersion()},
     {"exported_at", QDateTime::currentDateTimeUtc().toString(Qt::ISODate)},
     {"paths_included", includePaths}, {"counts", counts}, {"issue_counts", reasons}, {"entries", entries}})
     .toJson(QJsonDocument::Indented);
}
}
