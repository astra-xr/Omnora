#include "jobpreflight.h"
#include <algorithm>

QVariantMap inspectJobPreflight(const QStringList &toolIds, const QVariantList &inputs, const QString &output,
                                const std::function<QVariantMap(const QString &)> &findTool)
{
 auto result = inspectJobDestination(inputs, output);
 QStringList missing;
 bool unknown = toolIds.isEmpty();
 for (const auto &id : toolIds.first(std::min<qsizetype>(toolIds.size(), 64))) {
  const auto spec = findTool(id);
  if (spec.isEmpty() || (!spec.value("engines").toStringList().isEmpty() && !spec.contains("missing_engines")))
   unknown = true;
  missing += spec.value("missing_engines").toStringList();
 }
 missing.removeDuplicates();
 result["missingEngines"] = missing;
 result["enginesKnown"] = !unknown && toolIds.size() <= 64;
 if (!missing.isEmpty() && !result.contains("error"))
  result["error"] = QStringLiteral("缺少引擎：") + missing.join(QStringLiteral("、"));
 return result;
}
