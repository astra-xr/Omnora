#include "workflowsamples.h"
#include "outputpath.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QHash>
#include <QRegularExpression>
#include <QSet>

QString WorkflowSamples::prepareAndSubmit(const QVariantMap &workflow, const QVariantList &samples,
                                          const Submit &submit)
{
 if (m_workspaces.size() >= 16)
  return QStringLiteral("本次会话最多保留 16 个试跑；请先保存所需结果，再退出万象或清空任务历史");
 if (samples.isEmpty() || samples.size() > 3)
  return QStringLiteral("请单独选择 1–3 个样本文件");
 const auto nodes = workflow.value("nodes").toList();
 if (nodes.isEmpty() || nodes.size() > 32)
  return QStringLiteral("没有可试跑的工作流节点");
 // Test execution intentionally has a narrower allowlist than normal runs.
 // None of these tools accepts external paths, invokes an engine or writes
 // back to its inputs. Approval nodes are passed to the normal job runner.
 static const QHash<QString, QSet<QString>> safeParams{
   {"file.hash", {"algorithm", "expected"}}, {"text.clean", {"dedup", "blank"}}, {"image.convert", {"format", "quality"}}};
 for (const auto &entry : nodes) {
  const auto node = entry.toMap();
  const auto kind = node.value("kind").toString();
  if (kind == "filter" || kind == "approval") continue;
  const auto tool = node.value("tool").toString();
  const auto params = node.value("params").toMap();
  if (kind != "tool" || !safeParams.contains(tool))
   return QStringLiteral("样本试跑不支持此工具或节点：%1").arg(tool);
  for (auto it = params.cbegin(); it != params.cend(); ++it) {
   const auto text = it->toString();
   static const QRegularExpression atom(QStringLiteral("^[A-Za-z0-9_-]{1,32}$"));
   static const QRegularExpression digest(QStringLiteral("^[A-Fa-f0-9]{0,128}$"));
   if (!safeParams.value(tool).contains(it.key()) || !(it.key() == "expected" ? digest : atom).match(text).hasMatch())
    return QStringLiteral("样本试跑不支持此工具参数：%1").arg(it.key());
  }
 }
 auto workspace = std::make_unique<QTemporaryDir>(QDir::temp().filePath(QStringLiteral("Omnora-workflow-sample-XXXXXX")));
 if (!workspace->isValid()) return QStringLiteral("无法创建隔离样本目录");
 QVariantList snapshots;
 QSet<QString> seen;
 constexpr auto maxBytes = 16 * 1024 * 1024;
 qint64 total = 0;
 for (const auto &item : samples) {
  const auto path = QDir::fromNativeSeparators(item.toString());
  const QFileInfo source(path);
  const auto key = normalizedTaskPathKey(path);
  if (!source.isAbsolute() || !source.isFile() || source.isSymLink() || source.isJunction() ||
      source.fileName().isEmpty() || path.startsWith("//") || key != normalizedTaskPathKey(source.canonicalFilePath()) ||
      seen.contains(key) || source.size() > maxBytes || total + source.size() > 2 * maxBytes)
   return QStringLiteral("样本必须是不同的本地普通文件；每个最多 16 MiB，合计最多 32 MiB");
  seen.insert(key);
  const auto folder = workspace->filePath(QString::number(snapshots.size()));
  if (!QDir().mkpath(folder)) return QStringLiteral("无法创建样本副本");
  const auto target = QDir(folder).filePath(source.fileName());
  QFile input(path), copy(target);
  if (!input.open(QIODevice::ReadOnly) || !copy.open(QIODevice::WriteOnly | QIODevice::NewOnly))
   return QStringLiteral("无法创建样本副本");
  const auto data = input.read(maxBytes + 1);
  if (input.error() != QFileDevice::NoError || data.size() > maxBytes || total + data.size() > 2 * maxBytes ||
      copy.write(data) != data.size() || !copy.flush())
   return QStringLiteral("无法完整复制样本文件或超出大小限制");
  total += data.size();
  snapshots.append(target);
 }
 const auto error = submit(snapshots, workspace->filePath("output"));
 if (error.isEmpty()) m_workspaces.push_back(std::move(workspace));
 return error;
}
