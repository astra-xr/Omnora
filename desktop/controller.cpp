#include "controller.h"
#include "mediascratch.h"
#include "batchfeedback.h"
#include "desktopwallpaper.h"
#include "toolhelpregistry.h"
#include <QLocale>
#include "queuepolicy.h"
#include "taskcompletion.h"
#include "taskfeedback.h"
#include "taskresultoutputs.h"
#include "taskresultpairs.h"
#include "taskworkerlifecycle.h"
#include "reportexports.h"
#include "taskhistoryreview.h"
#include "studyarchiverecord.h"
#include <QCryptographicHash>
#include <QDate>
#include "jobpreflight.h"
#include <QThread>
#include "committedoutput.h"
#include "outputpath.h"
#include "workerprotocol.h"
#ifdef Q_OS_WIN
#include "windowframe_win.h"
#endif
#include <QCoreApplication>
#include <QDateTime>
#include <QStandardPaths>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonArray>
#include <QProcessEnvironment>
#include <QDesktopServices>
#include <QUrl>
#include <QSettings>
#include <QSet>
#include <QSaveFile>
#include <QStyleHints>
#include <QTimer>
#include <QRegularExpression>
#include <algorithm>
#include <utility>

namespace {
QString batchSession(const QJsonObject &request) {
 if (request.value("tool").toString() != "folder.batch") return {};
 const auto id = request.value("params").toObject().value("session").toString();
 static const QRegularExpression pattern("^[a-f0-9]{32}$");
 return pattern.match(id).hasMatch() ? id : QString{};
}

bool resumable(const QJsonObject &request)
{
 return request.value("workflow").isObject() || !batchSession(request).isEmpty();
}


}

Controller::Controller(const QString &taskDirectory, QObject *parent)
 : QObject(parent), engineRegistry(QCoreApplication::applicationDirPath()),
   toolRegistry([this](QProcess &process) { configure(process); }),
   viewer([this](QProcess &process, const QVariantMap *paths) { configure(process, paths); }),
   inputAssistance([this](QProcess &process, const QVariantMap *paths) { configure(process, paths); }),
   inspection([this](QProcess &process, const QVariantMap *paths) {
    configure(process, paths);
    auto env = process.processEnvironment();
    env.remove("FORMABOX_PROJECT_INDEX");
    env.remove("FORMABOX_LIBRARY_INDEX");
    if (inspection.command() == "search-project" && projectIndexLock) {
     if (!libraryIndexPath.isEmpty()) env.insert("FORMABOX_LIBRARY_INDEX", libraryIndexPath);
     else env.insert("FORMABOX_PROJECT_INDEX", projectIndexPath);
    }
    process.setProcessEnvironment(env);
   }),
   toolAdmission([this](QProcess &process, const QVariantMap *paths) { configure(process, paths); }),
   previews(inspection), taskStore(taskDirectory), projectCatalog(taskDirectory), extensionStore(taskDirectory), flowSchedule(taskDirectory) {
 memoryRetry.setSingleShot(true);
 memoryRetry.setInterval(3000);
 connect(&memoryRetry, &QTimer::timeout, this, &Controller::startNext);
 loadHistory();
 connect(this, &Controller::projectsChanged, this, &Controller::draftTasksChanged);
 m_presets = QSettings().value("tools/presets").toList();
 const QSettings preferences;
 m_favorites = preferences.value("tools/favorites").toStringList();
 m_hasFavoriteOrder = preferences.contains("tools/favorites");
 connect(QGuiApplication::styleHints(),&QStyleHints::colorSchemeChanged,this,&Controller::systemThemeChanged);
 connect(&toolRegistry, &ToolRegistry::loading, this, [this] {
  setStatus(QStringLiteral("正在加载工具…"));
 });
 connect(&toolRegistry, &ToolRegistry::changed, this, [this] {
  helpSearchReady = false;
  emit toolsChanged();
  setStatus({});
 });
 connect(&toolRegistry, &ToolRegistry::loadFailed, this, [this](const QString &details) {
  setStatus(QStringLiteral("工具引擎加载失败：") + details);
 });
 connect(&toolRegistry, &ToolRegistry::startFailed, this, [this](const QString &details) {
  setStatus(QStringLiteral("无法启动 Python 工具引擎：") + details);
 });
 for (auto &slot : workers)
  attachWorker(slot);
 connect(&toolAdmission, &InspectionRunner::finished, this, [this](const QString &, const QJsonObject &request,
                                                                const QJsonValue &value, const QString &error) {
  auto result = value.toObject().toVariantMap();
  if (!error.isEmpty() || !value.isObject()) {
   result = {{"error", error.isEmpty() ? QStringLiteral("未收到有效的检查结果；未提交任务") : error},
             {"code", error.contains(QStringLiteral("超时")) ? "timeout" : "engine_failed"}};
  }
  if (!result.value("error").toString().isEmpty()) {
   auto info = TaskFeedback::make(result.value("code").toString(), result.value("error").toString(), {}, request,
                                  result.value("field").toString());
   const auto next = TaskFeedback::scrub(result.value("suggestion").toString(), request);
   if (!next.isEmpty()) {
    info["suggestion"] = next;
    info["copyText"] = TaskFeedback::copy(info);
   }
   info["error"] = info.value("reason");
   // Runtime problems will be recorded by the real task. If *none* can enter the
   // queue, expose a read-only list by input number; this list never enters clipboard.
   QVariantList rows;
   for (const auto &entry: result.value("failures").toList().first(
                std::min<qsizetype>(2048, result.value("failures").toList().size()))) {
    const auto failure = entry.toMap();
    const auto index = failure.value("index", -1).toInt();
    if (index < 0 || index >= request.value("inputs").toArray().size()) continue;
    const auto normalized = TaskFeedback::make(failure.value("code").toString(), failure.value("message").toString());
    rows.append(QVariantMap{{"index", index}, {"message",normalized.value("reason")}, {"code",normalized.value("code")}});
   }
   if (!rows.isEmpty()) info["failures"] = rows;
   result = info;
  }
  const auto queued = std::exchange(nextToolCheck, QJsonObject{});
  if (!queued.isEmpty()) toolAdmission.start("check-tool-inputs", 45000, queued);
  emit toolPreflightReady(request.value("_ticket").toString(), result);
 });
 connect(&inspection, &InspectionRunner::busyChanged, this, &Controller::inspectionChanged);
 connect(&inspection, &InspectionRunner::finished, this, [this](const QString &command, const QJsonObject &request,
                                                               const QJsonValue &result, const QString &error) {
  if (command == "check-engines" || command == "check-bundled-engines") finishEngineCheck(result, error);
  if (command == "preview-workflow") {
   if (error.isEmpty()) flowReview.observe(request, result.toObject());
   else flowReview.clear();
   emit flowPreviewReady(result.toObject().toVariantMap(), error);
   flowReview.clear(); // Not reusable after the synchronous confirmation callback.
  }
  if (command == "manage-native-plugins")
   emit nativePluginsReady(request.value("action").toString(), result.toObject().toVariantMap(), error);
  if (command == "preview-image-privacy")
   emit imagePrivacyReady(request.value("action").toString(), result.toObject().toVariantMap(), error);
  if (command == "search-project" || command == "search-library-files") {
   projectIndexLock.reset();
   projectIndexPath.clear();
   libraryIndexPath.clear();
   if (!request.contains("libraryId")) {
    emit projectSearchReady(request.value("projectId").toString(), result.toObject().toVariantMap(), error);
    return;
   }
   const auto id = request.value("libraryId").toString();
   if (const auto queryId = request.value("collectionId").toString(); !queryId.isEmpty()) {
    if (!error.isEmpty()) { emit libraryCollectionReady(id, queryId, {}, error); return; }
    const auto scope = projectCatalog.savedLibraryQueryScope(id, queryId);
    if (scope.contains("error") || scope.value("paths").toStringList() != request.value("paths").toVariant().toStringList() ||
        scope.value("shown").toStringList() != request.value("shown").toVariant().toStringList() ||
        QJsonObject::fromVariantMap(scope.value("filter").toMap()) != request.value("filter").toObject() ||
        QJsonObject::fromVariantMap(scope.value("fields").toMap()) != request.value("collectionFields").toObject()) {
     emit libraryCollectionReady(id, queryId, {}, scope.value("error", QStringLiteral("集合查询或成员已变化，请刷新集合")).toString());
     return;
    }
    auto findings = result.toObject().toVariantMap();
    findings["issues"] = (scope.value("issues").toList() + findings.value("issues").toList()).mid(0, 8);
    findings["skipped"] = scope.value("skipped").toInt() + findings.value("skipped").toInt();
    emit libraryCollectionReady(id, queryId, findings, {});
    return;
   }
   if (!error.isEmpty()) { emit librarySearchReady(id, {}, error); return; }
   const auto scope = projectCatalog.librarySearchScope(id, request.value("filter").toObject().toVariantMap(),
                                                        request.value("shown").toVariant().toStringList());
   if (scope.contains("error") || scope.value("paths").toStringList() != request.value("paths").toVariant().toStringList()) {
    emit librarySearchReady(id, {}, scope.value("error", QStringLiteral("资料位置已变化，请刷新后重新搜索")).toString());
    return;
   }
   auto findings = result.toObject().toVariantMap();
   findings["issues"] = (scope.value("issues").toList() + findings.value("issues").toList()).mid(0, 8);
   findings["skipped"] = scope.value("skipped").toInt() + findings.value("skipped").toInt();
   if (command == "search-project") {
    const auto origins = scope.value("origins").toMap();
    auto matches = findings.value("matches").toList();
    for (auto &entry : matches) {
     auto hit = entry.toMap();
     const auto key = normalizedTaskPathKey(hit.value("path").toString());
     const auto origin = origins.value(key).toMap();
     const auto kind = origin.value("kind").toString();
     if (kind == "image" || (kind == "pdf" && hit.value("page").toInt() > 0) ||
         (kind == "transcript" && hit.contains("start_ms"))) {
      hit["originKind"] = kind;
      hit["originName"] = QFileInfo(origin.value("path").toString()).fileName();
      entry = hit;
     }
    }
    findings["matches"] = matches;
    findings["studyRevision"] = studyReview.capture(request, findings);
   }
   emit librarySearchReady(id, findings, {});
  }
 });
 connect(&previews, &PreviewService::pdfPreviewReady, this, &Controller::pdfPreviewReady);
 connect(&previews, &PreviewService::pdfCompressionReady, this, &Controller::pdfCompressionReady);
 connect(&previews, &PreviewService::renamePreviewReady, this, &Controller::renamePreviewReady);
 connect(&previews, &PreviewService::studioPreviewReady, this, &Controller::studioPreviewReady);
 connect(&previews, &PreviewService::imageWorkbenchReady, this, &Controller::imageWorkbenchReady);
 connect(&previews, &PreviewService::pdfReaderReady, this, &Controller::pdfReaderReady);
 connect(&triggerTimer, &QTimer::timeout, this, [this] {
  if (busy() || toolRegistry.tools().isEmpty()) return;
  const auto failure = flowSchedule.poll([this](const QVariantMap &workflow, const QVariantList &files,
                                                const QString &output, const QString &id) {
   return submitGraphJob(workflow, files, output, id);
  }, QDateTime::currentMSecsSinceEpoch(), [this](const QString &id) { return taskStore.contains(id); });
  if (failure != lastTriggerError) {
   lastTriggerError = failure;
   if (!failure.isEmpty()) setStatus(failure);
  }
 });
 triggerTimer.start(3000);
 QTimer::singleShot(0,this,&Controller::reload);
}
Controller::~Controller(){
 for (auto &slot : workers) {
  slot.cancelDeadline.stop();
  slot.progressTimer.stop();
  slot.worker.disconnect(this);
  slot.worker.stop();
  if (slot.request.value("tool") == "network.douyin") releaseMediaScratch(std::move(slot.temp));
 }
 inspection.stop();
 toolAdmission.disconnect(this);
 toolAdmission.stop();
}

void Controller::attachWorker(WorkerSlot &slot)
{
 connect(&slot.worker, &QProcess::started, this, [this, &slot] {
  auto wire = slot.request;
  slot.request.remove("saved");
  update(slot.index, {{"state", "运行中"}, {"progress", -1.0}, {"message", "准备处理"}}, &slot.request, true);
  slot.worker.write(TaskWorkerLifecycle::encodeRequest(wire));
  slot.worker.closeWriteChannel();
 });
 connect(&slot.worker, &QProcess::readyReadStandardOutput, this, [this, &slot] { readWorkerOutput(slot); });
 connect(&slot.worker, &QProcess::readyReadStandardError, this, [&slot] { slot.worker.readAllStandardError(); });
 connect(&slot.worker, &QProcess::finished, this,
         [this, &slot](int code, QProcess::ExitStatus status) { finalize(slot, code, status); });
 slot.progressTimer.setSingleShot(true);
 slot.progressTimer.setInterval(TaskWorkerLifecycle::progressIntervalMs);
 connect(&slot.progressTimer, &QTimer::timeout, this, [this, &slot] {
  const auto progress = std::exchange(slot.pendingProgress, {});
  if (slot.index >= 0 && !progress.isEmpty())
   update(slot.index, progress);
 });
 slot.cancelDeadline.setSingleShot(true);
 connect(&slot.cancelDeadline, &QTimer::timeout, this, [&slot] {
  slot.cancelTimedOut = true;
  slot.worker.killTree();
 });
 connect(&slot.worker, &QProcess::errorOccurred, this, [this, &slot](QProcess::ProcessError error) {
  if (error == QProcess::FailedToStart && slot.index >= 0)
   finishJob(slot, {{"state", "失败"}, {"message", slot.worker.errorString()}, {"errorCode", "process_start_failed"}});
 });
}

bool Controller::busy() const
{
 return !mediaAdmissions.isEmpty() || std::any_of(workers.cbegin(), workers.cend(), [](const auto &slot) { return slot.index >= 0; }) ||
        std::any_of(pending.cbegin(), pending.cend(), [](const auto &job) { return !job.paused; });
}

QString Controller::outputDefault()const{return QDir(QStandardPaths::writableLocation(QStandardPaths::DocumentsLocation)).filePath("Omnora Output");}
bool Controller::systemDark()const{return QGuiApplication::styleHints()->colorScheme()==Qt::ColorScheme::Dark;}
void Controller::toggleWindowMaximized(QWindow *window)
{
 if (!window) return;
#ifdef Q_OS_WIN
 toggleNativeMaximize(*window);
#else
 if (window->visibility() == QWindow::Maximized) window->showNormal();
 else window->showMaximized();
#endif
}
void Controller::setStatus(QString s){m_status=std::move(s);emit statusChanged();}
void Controller::configure(QProcess &process, const QVariantMap *overrides)
{
 configureWorkerProcess(process, engineRegistry, overrides);
}
QVariantMap Controller::helpEntry(const QString &id) const
{
 return ToolHelpRegistry::entry(id, QLocale().bcp47Name());
}

QVariantList Controller::helpTopics(const QString &query, const QString &kind,
                                    const QString &group, int limit) const
{
 // Index only the bundled guides and registered metadata, on first use.
 // No worker process, user input, task history, or preference is read here.
 if (!helpSearchReady) {
  helpSearch.rebuild(toolRegistry.tools(), QLocale().bcp47Name());
  helpSearchReady = true;
 }
 return helpSearch.topics(query, kind, group, limit);
}

QString Controller::helpFormat(const QVariantMap &tool) const
{
 const auto id = tool.value("id").toString();
 return ToolHelpRegistry::inputDetails(toolRegistry.find(id), helpEntry(id));
}

QVariantList Controller::helpParameters(const QVariantMap &tool) const
{
 const auto id = tool.value("id").toString();
 return ToolHelpRegistry::parameterDetails(toolRegistry.find(id), helpEntry(id));
}

QString Controller::helpTip(const QVariantMap &tool, const QString &key) const
{
 const auto id = tool.value("id").toString();
 const auto guide = helpEntry(id);
 if (guide.isEmpty()) return {};
 const auto tip = ToolHelpRegistry::parameterTip(guide, key);
 if (!tip.isEmpty()) return tip;
 for (const auto &row : ToolHelpRegistry::parameterDetails(toolRegistry.find(id), guide)) {
  const auto field = row.toMap();
  if (field.value("key").toString() == key) return field.value("tip").toString();
 }
 return {};
}

void Controller::reload(){toolRegistry.reload();}
QString Controller::localPath(const QUrl &url)const{return url.isLocalFile()?url.toLocalFile():QString();}

QStringList Controller::inputSuffixes(const QVariantList &paths) const {
 QStringList suffixes;
 for (const auto &path : paths) {
  const QFileInfo file(path.toString());
  suffixes.append(file.isFile() ? file.suffix().toLower() : QString());
 }
 return suffixes;
}

QString Controller::presetParameters(const QString &tool, const QVariantMap &params, QVariantMap &values) const {
 if (!params.value("terms").toString().isEmpty())
  return QStringLiteral("自定义遮盖词仅限本次处理，不能保存到预设");
 if (tool == "pdf.compose")
  return QStringLiteral("页面布局无法保存为工具预设");
 const auto toolSpec = toolRegistry.find(tool);
 if (toolSpec.isEmpty())
  return QStringLiteral("工具不可用");
 for (const auto &item : toolSpec.value("params").toList()) {
  const auto spec = item.toMap();
  const auto key = spec.value("key").toString();
  if (spec.value("kind").toString() == "password")
   return QStringLiteral("含密码的工具不能保存预设");
  if (spec.value("kind").toString() == "internal")
   continue;
  const auto value = params.value(key, spec.value("default")).toString();
  if (value.size() > 4096)
   return QStringLiteral("预设参数太长");
  values.insert(key, value);
 }
 return {};
}

QString Controller::savePreset(QString name, const QString &tool, const QVariantMap &params,
                               const QVariantList &inputs) {
 QVariantMap values;
 const auto error = presetParameters(tool, params, values);
 if (!error.isEmpty()) return error;
 return storePreset(name, {{"tool", tool}, {"params", values}}, inputs);
}

QString Controller::saveWorkflowPreset(QString name, const QVariantList &steps, const QVariantList &inputs) {
 if (steps.isEmpty() || steps.size() > 32)
  return QStringLiteral("工作流需要 1–32 个步骤");
 QVariantList saved;
 for (const auto &item : steps) {
  const auto step = item.toMap();
  const auto tool = step.value("tool").toString();
  QVariantMap values;
  const auto error = presetParameters(tool, step.value("params").toMap(), values);
  if (!error.isEmpty()) return error;
  saved.append(QVariantMap{{"tool", tool}, {"params", values}});
 }
 return storePreset(name, {{"steps", saved}}, inputs);
}

QString Controller::storePreset(QString name, QVariantMap preset, const QVariantList &inputs) {
 name = name.trimmed();
 if (name.isEmpty() || name.size() > 40)
  return QStringLiteral("请输入 1–40 个字符的预设名称");
 auto next = m_presets;
 if (next.size() >= 24)
  return QStringLiteral("最多保存 24 个自定义预设");
 for (const auto &item : next)
  if (item.toMap().value("name").toString().compare(name, Qt::CaseInsensitive) == 0)
   return QStringLiteral("已有同名预设");
 auto suffixes = inputSuffixes(inputs);
 suffixes.removeAll(QString());
 suffixes.removeDuplicates();
 preset.insert("name", name);
 preset.insert("suffixes", suffixes);
 next.append(preset);
 return writePresets(next);
}

QString Controller::removePreset(const QString &name) {
 auto next = m_presets;
 const auto found = std::find_if(next.begin(), next.end(), [&name](const QVariant &item) {
  return item.toMap().value("name").toString() == name;
 });
 if (found == next.end())
  return QStringLiteral("预设不存在");
 next.erase(found);
 return writePresets(next);
}

QString Controller::writePresets(const QVariantList &presets) {
 QSettings settings;
 settings.setValue("tools/presets", presets);
 settings.sync();
 if (settings.status() != QSettings::NoError)
  return QStringLiteral("无法保存预设");
 m_presets = presets;
 emit presetsChanged();
 return {};
}

QVariantMap Controller::compareTaskResults(const QString &before, const QString &after) const
{
 return TaskHistoryReview::compareResults(m_jobs, before, after);
}

QVariantList Controller::resultItems(int index) const {
 return TaskResultOutputs::review(m_jobs.value(index).toMap());
}

bool Controller::isDocumentFormat(const QString &name) const
{
 return TaskResultOutputs::isDocumentName(name, viewer.formatFilters());
}

QVariantList Controller::readableTaskDocuments(int index, const QString &taskId, const QVariantList &paths) const
{
 return TaskResultOutputs::readableDocuments(m_jobs.value(index).toMap(), taskId, paths, viewer.formatFilters());
}

QVariantMap Controller::taskDocumentPairs(const QString &oldId, const QString &newId) const
{
 return TaskResultPairs::candidates(m_jobs, oldId, newId, viewer.formatFilters());
}

QVariantList Controller::readableTaskPair(const QString &oldId, const QString &newId, const QString &relative) const
{
 return TaskResultPairs::checkedPair(m_jobs, oldId, newId, relative, viewer.formatFilters());
}

QVariantList Controller::useResults(int index, const QVariantList &paths) const {
 return TaskResultOutputs::checkedPaths(m_jobs.value(index).toMap(), paths);
}

QVariantMap Controller::scanQualityPages(int index, const QString &reportPath) const
{
 const QFileInfo source(scanQualitySources.value(index));
 if (!source.isAbsolute() || !source.isFile() || source.isSymLink() || source.isJunction() ||
     source.suffix().compare("pdf", Qt::CaseInsensitive) != 0 ||
     normalizedTaskPathKey(source.filePath()) != normalizedTaskPathKey(source.canonicalFilePath()))
  return {};
 const QHash<QString, QString> labels{
     {"suspected_dark_exposure", QStringLiteral("疑似曝光不足")},
     {"blank_or_suspected_bright_exposure", QStringLiteral("空白或疑似曝光过高")},
     {"low_detail_or_suspected_blur", QStringLiteral("低细节或疑似模糊")},
     {"orientation_outlier", QStringLiteral("纸面方向不同")},
     {"suspected_upside_down", QStringLiteral("疑似倒置")},
     {"suspected_sideways", QStringLiteral("疑似侧转")}};
 for (const auto &value : resultItems(index)) {
  const auto item = value.toMap();
  if (item.value("path").toString() != reportPath || !item.value("available").toBool() ||
      !item.contains("scanQualitySource") || item.value("sizeChanged").toBool()) continue;
  const auto snapshot = item.value("scanQualitySource").toMap();
  if (source.size() != snapshot.value("bytes").toLongLong() ||
      source.lastModified().toMSecsSinceEpoch() != snapshot.value("modifiedMs").toLongLong()) return {};
  QFile report(reportPath);
  const auto limit = 256 * 1024;
  if (!report.open(QIODevice::ReadOnly) || report.size() > limit) return {};
  const auto data = report.read(limit + 1);
  if (data.size() > limit) return {};
  auto rows = QJsonDocument::fromJson(data).object().value("pages").toArray();
  if (rows.isEmpty() || rows.size() > 150) return {};
  QVariantList pages;
  for (const auto &row : std::as_const(rows)) {
   const auto page = row.toObject().value("page").toInt();
   if (page <= 0 || page > 1000000) return {};
   QStringList hints;
   for (const auto &flag : row.toObject().value("flags").toArray()) {
    const auto label = labels.value(flag.toString());
    if (!label.isEmpty() && !hints.contains(label)) hints.append(label);
   }
   if (row.toObject().value("text_orientation").toObject().value("status") == "unknown")
    hints.append(QStringLiteral("文字方向未知"));
   pages.append(QVariantMap{{"page", page}, {"label", QStringLiteral("第 %1 页 · %2").arg(page).arg(
                            hints.isEmpty() ? QStringLiteral("无明显提示") : hints.join(QStringLiteral("、")))}});
  }
  return {{"path", source.filePath()}, {"pages", pages}};
 }
 return {};
}

QVariantMap Controller::libraryImportTask(const QString &taskId) const {
 const auto job = std::find_if(m_jobs.cbegin(), m_jobs.cend(), [&](const auto &item) {
  return item.toMap().value("taskId").toString() == taskId;
 });
 return job == m_jobs.cend() ? QVariantMap{} : job->toMap();
}

QString Controller::addTaskResultsToLibrary(const QString &libraryId, const QString &taskId, const QStringList &paths) const {
 const auto task = libraryImportTask(taskId);
 if (task.isEmpty()) return QStringLiteral("来源任务已从历史移除");
 return projectCatalog.addLibraryTaskResults(libraryId, paths, task);
}

bool Controller::openResult(int index, const QString &path) {
 if (TaskResultOutputs::checkedPaths(m_jobs.value(index).toMap(), {path}, TaskResultOutputs::Use::Open).isEmpty())
  return false;
 return QDesktopServices::openUrl(QUrl::fromLocalFile(path));
}

QString Controller::previewImagePrivacy(const QString &action, const QVariantMap &fields)
{
 if (action != "scan" && action != "inspect" && action != "replace" && action != "restore")
  return QStringLiteral("图片隐私检查操作无效");
 if (inspecting()) return QStringLiteral("正在完成另一项检查，请稍后重试");
 auto request = QJsonObject::fromVariantMap(fields);
 request.insert("action", action);
 inspection.start("preview-image-privacy", action == "replace" || action == "restore" ? 90000 : 30000, request);
 return {};
}

QString Controller::readImagePrivacyReport(int jobIndex, const QString &path)
{
 if (inspecting()) return QStringLiteral("正在完成另一项检查，请稍后重试");
 for (const auto &value : resultItems(jobIndex)) {
  const auto item = value.toMap();
  if (item.value("path").toString() != path || !item.value("available").toBool() || !item.contains("imagePrivacy"))
   continue;
  inspection.start("preview-image-privacy", 12000, {{"action", "report"}, {"path", path}});
  return {};
 }
 return QStringLiteral("无法读取这条任务的隐私报告");
}

QVariantMap Controller::enginePaths() const {
 return engineRegistry.savedPaths();
}

void Controller::checkEngines(const QVariantMap &paths, bool save) {
 if (inspecting()) return;
 const auto error = engineRegistry.validate(paths, candidateEngines);
 if (!error.isEmpty()) {
  emit enginesChecked({}, error);
  return;
 }
 saveEngines = save;
 // The sequential probes include a cold LibreOffice startup and OCR.
 inspection.start("check-engines", 120000, {}, &candidateEngines);
}

void Controller::checkBundledEngines() {
 if (inspecting()) return;
 saveEngines = false;
 candidateEngines.clear();
 // Bundled probes also read engine versions and run local speech inference.
 inspection.start("check-bundled-engines", 180000);
}

void Controller::previewPdf(const QVariantList &inputs, int remaining) {
 previews.previewPdf(inputs, remaining);
}

void Controller::clearPdfPreview() {
 previews.clearPdfPreview();
}

void Controller::previewRename(const QVariantList &inputs, const QVariantMap &params) {
 previews.previewRename(inputs, params);
}

bool Controller::setFavorites(const QStringList &ids) {
 if (ids.size() > 12 || QSet<QString>(ids.cbegin(), ids.cend()).size() != ids.size()) return false;
 for (const auto &id : ids)
  if (toolRegistry.find(id).isEmpty()) return false;
 QSettings settings;
 settings.setValue("tools/favorites", ids);
 settings.sync();
 if (settings.status() != QSettings::NoError) return false;
 m_favorites = ids;
 m_hasFavoriteOrder = true;
 emit favoritesChanged();
 return true;
}

void Controller::previewStudio(const QString &tool, const QVariantList &inputs, const QVariantMap &params,
                               const QVariantMap &options) {
 previews.previewStudio(tool, inputs, params, options);
}

void Controller::clearStudioPreview() {
 previews.clearStudioPreview();
}

void Controller::playStudioSample(const QUrl &url) {
 previews.playStudioSample(url);
}

void Controller::previewPdfCompression(const QVariantList &inputs, const QString &pages, int targetKiB, int page) {
 previews.previewPdfCompression(inputs, pages, targetKiB, page);
}

void Controller::clearPdfCompression() {
 previews.clearPdfCompression();
}

QString Controller::savePdfCompression(const QString &output) {
 return recordPreviewExport(previews.savePdfCompression(output), QStringLiteral("PDF 页面工作台"));
}

bool Controller::desktopWallpaperSupported() const {
 return DesktopWallpaper::supported();
}

QString Controller::applyImageWorkbenchWallpaper(int revision) {
 if (!desktopWallpaperSupported())
  return QStringLiteral("设置桌面壁纸仅支持 Windows");
 const auto source = previews.imageExportForWallpaper(revision);
 return source.isEmpty() ? QStringLiteral("预览已改变或失效，请重新确认")
                         : DesktopWallpaper::apply(source);
}

void Controller::previewImageWorkbench(const QString &path, const QVariantMap &edits, int revision) {
 previews.previewImage(path, edits, revision);
}

void Controller::previewPdfReader(const QVariantMap &request) {
 previews.previewReader(request);
}

void Controller::clearWorkbench(const QString &kind) {
 previews.clearWorkbench(kind);
}


QString Controller::saveWorkbench(const QString &kind, const QString &output, int revision) {
 return recordPreviewExport(previews.saveWorkbench(kind, output, revision),
                            kind == "image" ? QStringLiteral("图片工作台") : QStringLiteral("PDF 阅读与批注"));
}

QString Controller::recordPreviewExport(const PreviewService::SavedPreview &saved, const QString &title) {
 if (!saved.error.isEmpty()) return saved.error;

 const QFileInfo file(saved.path);
 const QVariantMap row{{"taskId", TaskStore::newId()}, {"title", title}, {"projectId", m_activeProject},
                          {"state", QStringLiteral("完成")}, {"progress", 1.0},
                          {"message", QStringLiteral("已保存预览 · %1 KiB").arg(file.size() / 1024.0, 0, 'f', 1)},
                          {"directory", file.absolutePath()},
                          {"outputs", QVariantList{taskOutputRow(file, saved.details)}}};
 m_jobs.append(row);
 storeTask(row, {}, false);
 recordProjectTask(row, saved.inputs);
 emit jobsChanged();
 return {};
}

QString Controller::reloadProjects() {
 const auto error = projectCatalog.read(m_projects);
 if (error.isEmpty()) {
  if (std::none_of(m_projects.cbegin(), m_projects.cend(), [&](const QVariant &entry) {
      return entry.toMap().value("id").toString() == m_activeProject;
  })) m_activeProject.clear();
  emit projectsChanged();
 }
 return error;
}

QVariantMap Controller::saveProject(QString id, const QString &name, const QVariantList &inputs) {
 const auto error = projectCatalog.save(id, name, inputs, m_projects);
 if (error.isEmpty()) emit projectsChanged();
 return {{"id", id}, {"error", error}};
}

QVariantMap Controller::relocateProjectInput(const QString &id, const QString &previous, const QUrl &replacement) {
 auto path = localPath(replacement);
 const auto error = projectCatalog.relocateInput(id, previous, path, m_projects);
 if (error.isEmpty()) emit projectsChanged();
 return {{"path", path}, {"error", error}};
}

QString Controller::checkLibraryReferences(const QString &id) {
 return runLibraryCheck(id, &Controller::libraryReferencesChecked,
     [catalog = projectCatalog, id] { return catalog.libraryReferenceIssues(id); });
}

QString Controller::previewLibraryImport(const QString &id, const QStringList &paths, const QString &taskId) {
 const auto task = taskId.isEmpty() ? QVariantMap{} : libraryImportTask(taskId);
 if (!taskId.isEmpty() && task.isEmpty()) return QStringLiteral("来源任务已从历史移除");
 return runLibraryCheck(id, &Controller::libraryImportPreviewed, [catalog = projectCatalog, id, paths, task] {
  return catalog.previewLibraryImport(id, paths, task);
 });
}

QString Controller::confirmLibraryImport(const QString &id, const QVariantList &selection, const QString &taskId) {
 const auto task = taskId.isEmpty() ? QVariantMap{} : libraryImportTask(taskId);
 if (!taskId.isEmpty() && task.isEmpty()) return QStringLiteral("来源任务已从历史移除");
 return projectCatalog.confirmLibraryImport(id, selection, task);
}

QString Controller::previewLibraryRelocation(const QString &id, const QString &oldRoot, const QUrl &newRoot) {
 return runLibraryCheck(id, &Controller::libraryRelocationPreviewed,
     [catalog = projectCatalog, id, oldRoot, path = localPath(newRoot)] {
  return catalog.previewLibraryRelocation(id, oldRoot, path);
 });
}

QString Controller::relocateLibraryReferences(const QString &id, const QString &oldRoot, const QUrl &newRoot,
                                              const QVariantMap &selection) {
 const auto error = projectCatalog.relocateLibraryReferences(id, oldRoot, localPath(newRoot), selection, m_projects);
 if (error.isEmpty()) emit projectsChanged();
 return error;
}

QString Controller::runLibraryCheck(const QString &id, void (Controller::*complete)(const QString &, const QVariantMap &),
                                    std::function<QVariantMap()> work) {
 if (m_checkingLibraryReferences) return QStringLiteral("正在检查资料库引用，请稍后重试");
 m_checkingLibraryReferences = true;
 const auto result = std::make_shared<QVariantMap>();
 auto *check = QThread::create([work = std::move(work), result] { *result = work(); });
 connect(check, &QThread::finished, this, [this, id, complete, result] {
  m_checkingLibraryReferences = false;
  (this->*complete)(id, *result);
 });
 connect(check, &QThread::finished, check, &QObject::deleteLater);
 check->start();
 return {};
}

QString Controller::relinkLibraryReference(const QString &id, const QString &asset, const QString &previous,
                                           const QUrl &replacement) {
 const auto error = projectCatalog.relinkLibraryReference(id, asset, previous, localPath(replacement), m_projects);
 if (error.isEmpty()) emit projectsChanged();
 return error;
}

QVariantMap Controller::projectTaskTrace(const QString &id, const QString &taskId) const {
 const auto latest = std::find_if(m_jobs.cbegin(), m_jobs.cend(), [&](const auto &item) {
  const auto task = item.toMap();
  return task.value("taskId").toString() == taskId && task.value("projectId").toString() == id;
 });
 return projectCatalog.taskTrace(id, taskId, latest == m_jobs.cend() ? QVariantMap{} : latest->toMap());
}

QString Controller::setProjectIndexEnabled(const QString &id, bool enabled) {
 const auto error = projectCatalog.setIndexEnabled(id, enabled, m_projects);
 if (error.isEmpty()) emit projectsChanged();
 return error;
}

QString Controller::searchProject(const QString &id, const QString &query) {
 if (inspecting()) return QStringLiteral("请等待当前检查完成");
 const auto keyword = query.trimmed();
 if (keyword.isEmpty() || keyword.size() > 255) return QStringLiteral("请输入 1–255 字的搜索内容");
 QVariantList projects;
 QVariantMap record;
 const auto readRecord = [&]() -> QString {
  if (const auto error = projectCatalog.read(projects); !error.isEmpty()) return error;
  for (const auto &entry : projects) {
   record = entry.toMap();
   if (record.value("id").toString() == id) return {};
  }
  return QStringLiteral("请先保存项目");
 };
 if (const auto error = readRecord(); !error.isEmpty()) return error;
 std::unique_ptr<QLockFile> lock;
 if (record.value("indexEnabled").toBool()) {
  lock = projectCatalog.lockIndex(id);
  if (!lock) return QStringLiteral("本地正文索引正在使用或目录不可用，请稍后重试");
  if (const auto error = readRecord(); !error.isEmpty()) return error;
  if (!record.value("indexEnabled").toBool()) lock.reset();
 }
 auto paths = record.value("inputs").toStringList();
 for (const auto &entry : record.value("tasks").toList()) {
  const auto task = entry.toMap();
  if (task.value("state") != QStringLiteral("完成")) continue;
  for (const auto &value : task.value("outputs").toList()) {
   const auto output = value.toMap();
   const auto path = output.value("path").toString();
   if (!output.value("folder").toBool() && QDir::isAbsolutePath(path)) paths.append(path);
  }
 }
 paths.removeDuplicates();
 if (paths.isEmpty() && !lock) return QStringLiteral("项目中还没有可搜索的输入或文件产物");
 if (paths.size() > 1200) return QStringLiteral("项目搜索最多接受 1200 个文件或目录引用");
 const auto request = QJsonObject::fromVariantMap({{"projectId", id}, {"paths", paths}, {"query", keyword}});
 if (QJsonDocument(request).toJson(QJsonDocument::Compact).size() > WorkerProtocol::replyLimit)
  return QStringLiteral("项目搜索请求过大");
 projectIndexLock = std::move(lock);
 if (projectIndexLock) projectIndexPath = projectCatalog.indexPath(id);
 inspection.start("search-project", 90000, request);
 return {};
}

QString Controller::searchLibrary(const QString &id, const QVariantMap &filter, const QStringList &shown, const QString &query) {
 const auto keyword = query.trimmed();
 if (keyword.isEmpty() || keyword.size() > 255) return QStringLiteral("请输入 1–255 字的搜索内容");
 return startLibrarySearch(id, filter, shown, "search-project", {{"query", keyword}});
}

QString Controller::findLibraryFiles(const QString &id, const QVariantMap &filter, const QStringList &shown, const QVariantMap &fields) {
 QVariantMap normalized;
 if (const auto error = ProjectCatalog::normalizeFileQuery(fields, normalized); !error.isEmpty()) return error;
 return startLibrarySearch(id, filter, shown, "search-library-files", QJsonObject::fromVariantMap(normalized));
}

QString Controller::openLibraryCollection(const QString &id, const QString &queryId, int recentDays) {
 if (inspecting()) return QStringLiteral("请等待当前检查完成");
 const auto scope = projectCatalog.savedLibraryQueryScope(id, queryId);
 if (scope.contains("error")) return scope.value("error").toString();
 const auto paths = scope.value("paths").toStringList();
 if (paths.isEmpty()) return scope.value("skipped").toInt() > 0
     ? QStringLiteral("集合暂无可用成员：%1 项引用失效或产物已变化").arg(scope.value("skipped").toInt())
     : QStringLiteral("集合暂无匹配来源或标签的成员");
 if (recentDays < 0 || recentDays > 365) return QStringLiteral("动态集合的最近天数需为 0–365");
 auto request = QJsonObject::fromVariantMap(scope.value("fields").toMap());
 request["collectionFields"] = request;
 if (recentDays > 0) {
  const auto start = QDate::currentDate().addDays(1 - recentDays).toString(Qt::ISODate);
  if (start > request.value("startDate").toString()) request["startDate"] = start;
  const auto end = request.value("endDate").toString();
  if (!end.isEmpty() && end < request.value("startDate").toString())
   return QStringLiteral("所选最近天数与保存查询的修改日期范围没有交集");
 }
 request["collectionId"] = queryId;
 request["libraryId"] = id;
 request["filter"] = QJsonObject::fromVariantMap(scope.value("filter").toMap());
 request["shown"] = QJsonArray::fromStringList(scope.value("shown").toStringList());
 request["paths"] = QJsonArray::fromStringList(paths);
 if (QJsonDocument(request).toJson(QJsonDocument::Compact).size() > WorkerProtocol::replyLimit)
  return QStringLiteral("动态集合请求过大");
 inspection.start("search-library-files", 90000, request);
 return {};
}

QString Controller::validateLibraryCollectionHit(const QString &id, const QString &queryId, const QVariantMap &hit) const {
 const auto scope = projectCatalog.savedLibraryQueryScope(id, queryId);
 if (scope.contains("error")) return scope.value("error").toString();
 const auto path = comparableTaskPath(hit.value("path").toString());
 if (path.startsWith("//") || path.startsWith(':') || !isCurrentProjectHit(hit))
  return QStringLiteral("文件已移动或修改，请刷新集合");
 const QFileInfo file(path);
 for (const auto &location : scope.value("paths").toStringList()) {
  const QFileInfo root(location);
  if (file == root || (root.isDir() && isTaskOutput(root, file))) return {};
 }
 return QStringLiteral("文件已离开集合范围或产物已变化，请刷新集合");
}

QString Controller::startLibrarySearch(const QString &id, const QVariantMap &filter, const QStringList &shown,
                                      const QString &command, QJsonObject request) {
 if (inspecting()) return QStringLiteral("请等待当前检查完成");
 studyReview = {};
 auto scope = projectCatalog.librarySearchScope(id, filter, shown);
 std::unique_ptr<QLockFile> lock;
 if (command == "search-project" && scope.value("indexEnabled").toBool()) {
  lock = projectCatalog.lockLibraryIndex(id);
  if (!lock) return QStringLiteral("资料库索引正在使用，请稍后重试");
  scope = projectCatalog.librarySearchScope(id, filter, shown);
  if (!scope.value("indexEnabled").toBool()) lock.reset();
 }
 if (scope.contains("error")) return scope.value("error").toString();
 const auto paths = scope.value("paths").toStringList();
 if (paths.isEmpty() && !lock) {
  if (shown.isEmpty()) return QStringLiteral("当前范围没有可搜索的成员");
  return QStringLiteral("当前范围的 %1 个引用均已失效或产物已变化").arg(shown.size());
 }
 request["libraryId"] = id;
 request["filter"] = QJsonObject::fromVariantMap(filter);
 request["shown"] = QJsonArray::fromStringList(shown);
 request["paths"] = QJsonArray::fromStringList(paths);
 if (command == "search-project") {
  const auto origins = scope.value("origins").toMap();
  QJsonArray timed;
  for (const auto &path : paths)
   if (origins.value(normalizedTaskPathKey(path)).toMap().value("kind") == "transcript") timed.append(path);
  if (!timed.isEmpty()) request["timedPaths"] = timed;
 }
 if (QJsonDocument(request).toJson(QJsonDocument::Compact).size() > WorkerProtocol::replyLimit)
  return QStringLiteral("资料库搜索请求过大");
 projectIndexLock = std::move(lock);
 if (projectIndexLock) libraryIndexPath = projectCatalog.libraryIndexPath(id);
 inspection.start(command, 90000, request);
 return {};
}

QString Controller::validateLibraryHit(const QString &id, const QVariantMap &filter, const QStringList &shown,
                                       const QVariantMap &hit) const {
 const auto scope = projectCatalog.librarySearchScope(id, filter, shown);
 if (scope.contains("error")) return scope.value("error").toString();
 if (!isCurrentProjectHit(hit)) return QStringLiteral("文件已移动或修改，请重新搜索");
 const QFileInfo file(hit.value("path").toString());
 for (const auto &path : scope.value("paths").toStringList()) {
  const QFileInfo root(path);
  if (file == root || (root.isDir() && isTaskOutput(root, file))) return {};
 }
 return QStringLiteral("文件已离开当前搜索范围或产物已变化，请重新搜索");
}

QVariantMap Controller::libraryHitOrigin(const QString &id, const QVariantMap &filter, const QStringList &shown,
                                         const QVariantMap &hit) const {
 if (const auto error = validateLibraryHit(id, filter, shown, hit); !error.isEmpty()) return {{"error", error}};
 const auto scope = projectCatalog.librarySearchScope(id, filter, shown);
 if (scope.contains("error")) return {{"error", scope.value("error")}};
 const auto origins = scope.value("origins").toMap();
 const auto origin = origins.value(normalizedTaskPathKey(hit.value("path").toString())).toMap();
 if (origin.isEmpty()) return {{"error", QStringLiteral("来源记录已变化，请重新搜索")}};
 const QFileInfo source(origin.value("path").toString());
 if (!source.isAbsolute() || !source.isFile() || source.isSymLink() || source.isJunction() ||
     normalizedTaskPathKey(source.canonicalFilePath()) != normalizedTaskPathKey(source.filePath()) ||
     source.size() != origin.value("bytes").toLongLong() ||
     source.lastModified().toMSecsSinceEpoch() != origin.value("modifiedMs").toLongLong())
  return {{"error", QStringLiteral("原件已移动或修改。可以继续查看搜索命中的产物。")}};
 const auto kind = origin.value("kind").toString();
 QVariantMap target{{"kind", kind}, {"path", source.filePath()}};
 if (kind == "pdf") {
  const auto page = hit.value("page").toInt();
  if (page < 1 || page > 300) return {{"error", QStringLiteral("命中页码无效，请重新搜索")}};
  target["page"] = page;
 } else if (kind == "transcript") {
  bool startOk = false, endOk = false;
  const auto start = hit.value("start_ms").toLongLong(&startOk);
  const auto end = hit.value("end_ms").toLongLong(&endOk);
  if (!startOk || !endOk || start < 0 || end <= start || end > 7'205'000)
   return {{"error", QStringLiteral("命中时间无效，请重新搜索")}};
  target["start"] = start / 1000.0;
  target["end"] = end / 1000.0;
  target["track"] = origin.value("track");
 }
 return target;
}

bool Controller::isCurrentProjectHit(const QVariantMap &hit) const {
 const QFileInfo file(hit.value("path").toString());
 return file.isAbsolute() && file.isFile() && !file.isSymLink() && !file.isJunction() &&
        file.size() == hit.value("bytes").toLongLong() &&
        file.lastModified().toMSecsSinceEpoch() == hit.value("modified_ms").toLongLong();
}

void Controller::cancelProjectSearch() {
 if (inspection.command() == "search-project" || inspection.command() == "search-library-files") inspection.cancel();
}

QString Controller::removeProject(const QString &id) {
 const auto error = projectCatalog.remove(id, m_projects);
 if (error.isEmpty()) {
  if (m_activeProject == id) m_activeProject.clear();
  emit projectsChanged();
 }
 return error;
}

bool Controller::activateProject(const QString &id) {
 if (!id.isEmpty() && std::none_of(m_projects.cbegin(), m_projects.cend(), [&](const QVariant &entry) {
     return entry.toMap().value("id").toString() == id;
 })) return false;
 m_activeProject = id;
 emit projectsChanged();
 return true;
}

void Controller::recordProjectTask(const QVariantMap &task, const std::optional<QStringList> &submittedInputs) {
 if (task.value("projectId").toString().isEmpty()) return;
 const auto error = projectCatalog.record(task, submittedInputs, m_projects);
 if (error.isEmpty()) emit projectsChanged();
 else setStatus(QStringLiteral("项目记录：") + error);
}

void Controller::finishEngineCheck(const QJsonValue &result, QString error) {
 const auto checks = result.toObject().toVariantMap();
 if (error.isEmpty() && !result.isObject())
  error = QStringLiteral("引擎诊断结果无效");
 bool saved = false;
 if (error.isEmpty() && saveEngines) {
  error = engineRegistry.saveTested(candidateEngines, checks);
  saved = error.isEmpty();
  if (saved)
   error = QStringLiteral("设置已保存");
 }
 candidateEngines.clear();
 saveEngines = false;
 if (saved)
  reload();
 if (error.isEmpty())
  error = QStringLiteral("测试结束");
 emit enginesChecked(checks, error);
}
QString Controller::presetUsageKey(const QString &identity) const
{
 if (identity.isEmpty() || identity.size() > 128 * 1024) return {};
 return QString::fromLatin1(QCryptographicHash::hash(identity.toUtf8(), QCryptographicHash::Sha256).toHex());
}

bool Controller::submitPreset(const QString &identity, const QString &tool, const QVariantList &steps,
                              const QVariantList &inputs, const QVariantMap &params, const QString &output)
{
 const auto key = presetUsageKey(identity);
 // Templates are the only input-free preset. Markdown drafts are internal
 // and intentionally never stored in a preset.
 if (key.isEmpty() || (inputs.isEmpty() != (tool == "doc.template")) || output.trimmed().isEmpty() ||
     (steps.isEmpty() == tool.isEmpty()) || steps.size() > 32)
  return false;
 QVariantMap request{{"inputs", inputs}, {"output", output}, {"_presetUsageKey", key}};
 QString title;
 if (steps.isEmpty()) {
  const auto spec = toolRegistry.find(tool);
  if (spec.isEmpty()) return false;
  request.insert("tool", tool);
  request.insert("params", params);
  title = spec.value("label", tool).toString();
 } else {
  request.insert("steps", steps);
  title = QStringLiteral("工作流 (%1 步)").arg(steps.size());
 }
 const auto before = m_jobs.size();
 enqueue(QJsonObject::fromVariantMap(request), title);
 return m_jobs.size() > before;
}

QString Controller::submit(QString tool,QVariantList inputs,QVariantMap params,QString output){
 if (tool == "network.douyin") {
  setStatus(tr("请在网络媒体中确认所选作品后下载。"));
  return {};
 }
 const auto spec = toolRegistry.find(tool);
 if(tool.isEmpty() || (inputs.isEmpty() && spec.value("minimum", 1).toInt() != 0) ||
    output.trimmed().isEmpty()){setStatus(QStringLiteral("请选择工具、输入和输出目录"));return {};}
 const auto title = spec.value("label", tool).toString();
 const auto before = m_jobs.size();
 const auto taskId = TaskStore::newId();
 enqueue(QJsonObject::fromVariantMap({{"tool",tool},{"inputs",inputs},{"params",params},{"output",output}}),
         title, -1, taskId);
 return m_jobs.size() > before ? taskId : QString{};
}

QString Controller::submitImageTargetRetry(int index, const QVariantList &outputs, const QString &output)
{
 if (index < 0 || index >= m_jobs.size() || outputs.isEmpty() || outputs.size() > 256 || output.trimmed().isEmpty())
  return QStringLiteral("请选择 1–256 项超出目标的图片与有效输出目录");
 const auto job = m_jobs.at(index).toMap();
 if (job.value("state").toString() != "完成" || job.value("toolId").toString() != "image.compress")
  return QStringLiteral("仅可重试已完成的图片压缩任务");
 QVariantList paths;
 QVariantList checks;
 QSet<QString> seen;
 QString format;
 qint64 target = 0;
 const auto items = resultItems(index);
 for (const auto &value : outputs) {
  const auto selected = value.toString();
  const auto item = std::find_if(items.cbegin(), items.cend(), [&](const QVariant &entry) {
   return entry.toMap().value("path").toString() == selected;
  });
  if (item == items.cend()) return QStringLiteral("选中的图片不属于此任务");
  const auto row = item->toMap();
  const auto detail = row.value("imageTargetRetry").toMap();
  if (!row.value("canReuse").toBool() || detail.isEmpty())
   return QStringLiteral("选中的图片已变化或不是超出目标的结果");
  const auto currentTarget = row.value("target_bytes").toLongLong();
  const auto currentFormat = detail.value("format").toString();
  if (currentTarget <= 0 || currentTarget % 1024 || currentTarget > 10'000'000LL * 1024 ||
      (!paths.isEmpty() && (format != currentFormat || target != currentTarget)))
   return QStringLiteral("原压缩任务的目标无法复用");
  format = currentFormat;
  target = currentTarget;
  const auto source = detail.value("path").toString();
  const auto key = normalizedTaskPathKey(source);
  if (seen.contains(key)) continue;
  const QFileInfo file(source);
  const auto size = detail.value("bytes").toLongLong();
  const auto modified = detail.value("modifiedMs").toLongLong();
  if (!file.isAbsolute() || !file.isFile() || file.isSymLink() || file.isJunction() ||
      file.size() != size || !file.lastModified().isValid() || file.lastModified().toMSecsSinceEpoch() != modified)
   return QStringLiteral("原图已移走或变化，请手动重新选择原图");
  seen.insert(key);
  paths.append(source);
  checks.append(QVariantMap{{"bytes", size}, {"modified_ms", modified}});
 }
 if (paths.isEmpty()) return QStringLiteral("没有可重试的原图");
 const QVariantMap params{{"format", format}, {"quality", 60}, {"target_kib", target / 1024},
                          {"keep_oversize", true}, {"retry_sources", checks}};
 const auto before = m_jobs.size();
 enqueue(QJsonObject::fromVariantMap({{"tool", "image.compress"}, {"inputs", paths},
                                    {"params", params}, {"output", output}}),
         QStringLiteral("重试压缩所选原图"));
 return m_jobs.size() > before ? QString{} : QStringLiteral("未能添加重试任务");
}

QVariantMap Controller::checkStudyArchiveRecord(const QString &library, const QString &path) const
{
 return StudyArchiveRecord::inspect(m_jobs, projectCatalog.libraryView(), library, path);
}

QString Controller::submitScanRetry(int index, const QString &report, const QVariantList &paths, const QString &output)
{
 if (paths.isEmpty() || paths.size() > 12 || output.trimmed().isEmpty())
  return QStringLiteral("请选择要重试的文件和输出目录");
 for (const auto &value : resultItems(index)) {
  const auto item = value.toMap();
  if (!item.value("available").toBool() || !item.contains("scanFailures") || item.value("path").toString() != report)
   continue;
  QStringList failures;
  for (const auto &failure : item.value("scanFailures").toList())
   failures.append(failure.toMap().value("path").toString());
  auto scanSources = item.value("scanSources").toStringList();
  for (const auto &entry : paths) {
   const auto path = entry.toString();
   if (!failures.contains(path)) return QStringLiteral("只可重试该任务中未完成的 PDF");
   if (!scanSources.contains(path)) scanSources.append(path);
  }
  const auto hash = item.value("scanReportSha256").toString();
  if (hash.isEmpty() && (item.value("sizeChanged").toBool() ||
      (item.contains("modifiedMs") && QFileInfo(report).lastModified().toMSecsSinceEpoch() != item.value("modifiedMs").toLongLong())))
   return QStringLiteral("扫描入库记录已变化，请恢复原记录后重试，或重新提交源 PDF");
  const auto selection = QString::fromUtf8(QJsonDocument(QJsonArray::fromVariantList(paths)).toJson(QJsonDocument::Compact));
  const QJsonObject params{{"retry_paths", selection}, {"retry_report_sha256", hash}};
  enqueue(QJsonObject{{"tool", "pdf.scan_library"}, {"inputs", QJsonArray{report}}, {"params", params}, {"output", output}},
          QStringLiteral("扫描 PDF 一键入库"), -1, {}, scanSources);
  return {};
 }
 return QStringLiteral("扫描入库记录已移走或删除");
}

void Controller::submitWorkflow(QVariantList steps,QVariantList inputs,QString output){if(steps.isEmpty()||inputs.isEmpty()||output.trimmed().isEmpty()){setStatus(QStringLiteral("请提供工作流、输入及输出目录"));return;}enqueue(QJsonObject::fromVariantMap({{"steps",steps},{"inputs",inputs},{"output",output}}),QStringLiteral("工作流 (%1 步)").arg(steps.size()));}

QString Controller::submitGraph(const QVariantMap &workflow, const QVariantList &inputs, const QString &output)
{
 return submitGraphJob(workflow, inputs, output, {});
}

QString Controller::submitReviewedGraph(const QVariantMap &workflow, const QVariantList &inputs,
                                        const QString &output, const QString &snapshot)
{
 const auto idle = flowReview.take(QJsonObject::fromVariantMap(workflow), QJsonArray::fromVariantList(inputs), snapshot);
 if (!idle) return QStringLiteral("工作流、输入或依赖与本次复核不一致，请重新预演。");
 return submitGraphJob(workflow, inputs, output, {}, {}, *idle);
}

QString Controller::submitGraphSample(const QVariantMap &workflow, const QVariantList &samples)
{
 return workflowSamples.prepareAndSubmit(workflow, samples,
     [this, &workflow](const QVariantList &snapshots, const QString &output) {
      return submitGraphJob(workflow, snapshots, output, {}, QStringLiteral("工作流样本试跑"));
     });
}


QString Controller::runExtension(const QString &id, const QVariantList &inputs, const QString &output)
{
 const auto manifest = extensionStore.runnable(id);
 if (manifest.contains("error")) return manifest.value("error").toString();
 if (inputs.isEmpty()) return QStringLiteral("请先在工作台选择输入文件");
 for (const auto &input : inputs) {
  const QFileInfo file(input.toString());
  if (!file.isAbsolute() || !file.isFile() || file.isSymLink() || file.isJunction())
   return QStringLiteral("声明式工具插件需要可用的普通输入文件");
 }
 QVariantList nodes;
 QString previous = "input";
 for (const auto &entry : manifest.value("steps").toList()) {
  auto node = entry.toMap();
  const auto next = QStringLiteral("step-%1").arg(nodes.size() + 1);
  node["id"] = next;
  node["kind"] = "tool";
  node["from"] = QStringList{previous};
  nodes.append(node);
  previous = next;
 }
 return submitGraphJob({{"version", 1}, {"nodes", nodes}}, inputs, output, {},
                       QStringLiteral("插件 · %1 (%2)").arg(manifest.value("name").toString(), manifest.value("version").toString()));
}

bool Controller::nativePluginsAvailable() const
{
#ifdef Q_OS_WIN
 return QFileInfo(QDir(QCoreApplication::applicationDirPath()).filePath("OmnoraExtensionIsolation.exe")).isFile();
#else
 return false;
#endif
}

QString Controller::manageNativePlugins(const QString &action, const QVariantMap &fields)
{
 if (!nativePluginsAvailable()) return QStringLiteral("Windows 签名插件隔离宿主不可用");
 if (inspecting()) return QStringLiteral("正在处理另一项检查，请稍后重试");
 auto request = QJsonObject::fromVariantMap(fields);
 request.insert("action", action);
 inspection.start("manage-native-plugins", 25000, request);
 return {};
}

QString Controller::runNativePlugin(const QString &id, const QString &packageSha256, const QVariantList &inputs,
                                     const QString &output, const QString &filename, const QString &grantId)
{
 if (!nativePluginsAvailable()) return QStringLiteral("Windows 签名插件隔离宿主不可用");
 if (inputs.size() != 1) return QStringLiteral("签名插件需要在工作台选择一个文件");
 const QFileInfo source(inputs.first().toString());
 if (!source.isAbsolute() || !source.isFile() || source.isSymLink() || source.isJunction() ||
     source.size() <= 0 || source.size() > 1024 * 1024)
  return QStringLiteral("请选择不超过 1 MiB 的非空普通文件");
 static const QRegularExpression idFormat("^[a-z][a-z0-9-]{0,23}(?:\\.[a-z][a-z0-9-]{0,23}){1,3}$");
 static const QRegularExpression hashFormat("^[a-f0-9]{64}$");
 static const QRegularExpression grantFormat("^[a-f0-9]{32}$");
 if (!idFormat.match(id).hasMatch() || !hashFormat.match(packageSha256).hasMatch() ||
     (!grantId.isEmpty() && !grantFormat.match(grantId).hasMatch()) ||
     !QDir::isAbsolutePath(output) || filename.trimmed().isEmpty() || filename.size() > 120)
  return QStringLiteral("请选择有效的签名插件、输出目录和产物名称");
 const auto count = m_jobs.size();
 const QJsonObject plugin{{"id", id}, {"package_sha256", packageSha256}, {"filename", filename}, {"grant_id", grantId}};
 enqueue({{"native_plugin", plugin}, {"inputs", QJsonArray::fromVariantList(inputs)}, {"output", output}},
         QStringLiteral("签名插件 · ") + id);
 return m_jobs.size() > count ? QString{} : QStringLiteral("任务未能提交");
}

QString Controller::configureFlow(const QVariantMap &configuration)
{
 const auto error = flowSchedule.configure(configuration);
 if (error.isEmpty()) lastTriggerError.clear();
 return error;
}

QVariantMap Controller::flowRule() const
{
 auto data = flowSchedule.settings();
 auto rules = data.value("rules").toList();
 QHash<QString, QVariantMap> taskById;
 for (const auto &value : m_jobs) {
  const auto job = value.toMap();
  taskById.insert(job.value("taskId").toString(), job);
 }
 for (auto &entry : rules) {
  auto rule = entry.toMap();
  auto activity = rule.value("activity").toList();
  for (auto &value : activity) {
   auto event = value.toMap();
   if (event.value("kind") == "submitted") {
    const auto job = taskById.value(event.value("task").toString());
    event.insert("state", job.value("state"));
    if (job.contains("feedback")) event.insert("feedback", job.value("feedback"));
   }
   value = event;
  }
  rule.insert("activity", activity);
  entry = rule;
 }
 data.insert("rules", rules);
 return data;
}

QString Controller::snoozeFlowRule(const QString &id, qint64 until)
{
 return flowSchedule.snooze(id, until, QDateTime::currentMSecsSinceEpoch());
}

QString Controller::flowRuleAction(const QString &id, const QString &operation)
{
 return flowSchedule.action(id, operation);
}

void Controller::previewGraph(const QVariantMap &workflow, const QVariantList &inputs)
{
 if (inspection.busy()) {
  emit flowPreviewReady({}, QStringLiteral("当前还有其他检查正在运行"));
  return;
 }
 if (TaskStore::hasPassword(QJsonObject::fromVariantMap(workflow))) {
  emit flowPreviewReady({}, QStringLiteral("工作流不能保存密码或自定义遮盖词"));
  return;
 }
 const auto request = QJsonObject::fromVariantMap({{"workflow", workflow}, {"inputs", inputs}});
 inspection.start("preview-workflow", 45'000, request);
}

QString Controller::flowTemplate(const QString &name) const
{
 QFile source(QStringLiteral(":/flow_templates.json"));
 if (!source.open(QIODevice::ReadOnly)) return {};
 const auto data = QJsonDocument::fromJson(source.readAll()).object().value(name);
 return data.isObject() ? QString::fromUtf8(QJsonDocument(data.toObject()).toJson(QJsonDocument::Compact)) : QString{};
}

bool Controller::keepInTray() const
{
 return QSettings().value(QStringLiteral("automation/keepInTray"), false).toBool();
}

void Controller::setKeepInTray(bool enabled)
{
 if (keepInTray() == enabled || !flowSchedule.settings().value("writable").toBool()) return;
 QSettings().setValue(QStringLiteral("automation/keepInTray"), enabled);
 emit keepInTrayChanged();
}

QString Controller::flowOutputRoot(const QString &taskId, QString *state) const
{
 static const QRegularExpression idPattern("^[a-f0-9]{32}$");
 if (!idPattern.match(taskId).hasMatch())
  return {};
 for (const auto &item : m_jobs) {
  const auto job = item.toMap();
  if (job.value("taskId").toString() != taskId || !job.value("graph").toBool())
   continue;
  if (state) *state = job.value("state").toString();
  const QFileInfo output(job.value("commitRoot").toString());
  if (!output.isAbsolute() || !output.isDir())
   return {};
  const QDir root(output.absoluteFilePath());
  for (const auto &prefix : {QStringLiteral("Omnora-"), QStringLiteral(".omnora-flow-")}) {
   const QFileInfo directory(root.filePath(prefix + taskId));
   if (directory.isDir() && isTaskOutput(output, directory))
    return directory.absoluteFilePath();
  }
  break;
 }
 return {};
}

QVariantList Controller::flowNodes(const QString &taskId) const
{
 QString taskState;
 const auto directory = flowOutputRoot(taskId, &taskState);
 if (directory.isEmpty()) return {};
 const QFileInfo file(QDir(directory).filePath(".flow-nodes.json"));
 if (!file.isFile() || !isTaskOutput(QFileInfo(directory), file)) return {};
 QFile report(file.absoluteFilePath());
 if (!report.open(QIODevice::ReadOnly) || report.size() > 16 * 1024 * 1024) return {};
 const auto document = QJsonDocument::fromJson(report.read(16 * 1024 * 1024 + 1)).object();
 if (document.value("version").toInt() != 1) return {};
 auto list = document.value("nodes").toArray().toVariantList();
 if (taskState != QStringLiteral("运行中") && taskState != QStringLiteral("等待")) {
  for (auto &entry : list) {
   auto node = entry.toMap();
   if (node.value("state").toString() != "running") continue;
   node["state"] = "interrupted";
   entry = node;
  }
 }
 return list;
}

QVariantMap Controller::flowNodeIssuePage(const QString &taskId,const QString &nodeId,const QString &group,int page) const
{
 const QVariantMap unavailable{{"error",QStringLiteral("这页失败详情已变化或不可读取；请刷新节点记录。")}};
 static const QRegularExpression nodePattern(R"(\A[a-z][a-z0-9_-]{0,31}\z)"), groupPattern(R"(\A[0-9a-f]{32}\z)");
 if (page < 0 || page > 4096 || !nodePattern.match(nodeId).hasMatch() || !groupPattern.match(group).hasMatch())
  return unavailable;
 const auto root=flowOutputRoot(taskId);
 if (root.isEmpty()) return unavailable;
 const QFileInfo info(QDir(root).filePath(QStringLiteral(".flow-issues-%1-%2.json").arg(nodeId).arg(page)));
 if (!info.isFile() || !isTaskOutput(QFileInfo(root), info) || info.size() > 128*1024) return unavailable;
 QFile file(info.absoluteFilePath());
 if (!file.open(QIODevice::ReadOnly)) return unavailable;
 const auto payload=QJsonDocument::fromJson(file.read(128*1024+1)).object();
 if (payload.value("version")!=1 || payload.value("group")!=group || payload.value("page").toInt(-1)!=page) return unavailable;
 const auto raw=payload.value("items").toArray();
 if (raw.isEmpty() || raw.size()>40) return unavailable;
 QStringList rows;
 for (const auto &value:raw) {
  if (!value.isString() || value.toString().isEmpty() || value.toString().size()>800) return unavailable;
  rows << TaskFeedback::scrub(value.toString());
 }
 return {{"items",rows}};
}

bool Controller::revealFlowOutput(const QString &taskId, const QString &relative)
{
 const auto directory = flowOutputRoot(taskId);
 if (directory.isEmpty() || QDir::isAbsolutePath(relative) || relative != QDir::cleanPath(relative) ||
     relative.contains(':') || relative.contains('\\') || relative.contains(QChar::Null))
  return false;
 const QFileInfo item(QDir(directory).filePath(relative));
 return isTaskOutput(QFileInfo(directory), item) &&
        QDesktopServices::openUrl(QUrl::fromLocalFile(item.isDir() ? item.absoluteFilePath() : item.absolutePath()));
}

QString Controller::approveFlow(const QString &taskId, const QString &nodeId, const QString &token)
{
 const auto nodes = flowNodes(taskId);
 for (int index = 0; index < m_jobs.size(); ++index) {
  const auto job = m_jobs.at(index).toMap();
  if (job.value("taskId") != taskId || job.value("state") != QStringLiteral("待人工确认") ||
      !retryRequests.contains(index)) continue;
  for (const auto &value : nodes) {
   const auto node = value.toMap();
   if (node.value("id") != nodeId || node.value("state") != "approval_required" || token.isEmpty() ||
       node.value("review_token") != token) continue;
   auto request = retryRequests.value(index);
   request.insert("workflow_approval", QJsonObject{{"node", nodeId}, {"token", token}});
   return enqueue(request, job.value("title").toString(), index) ? QString{}
         : QStringLiteral("批准尚未提交：") + taskStore.error();
  }
 }
 return QStringLiteral("确认状态已变化，请重新打开执行记录");
}

bool Controller::hasFlowReport(const QString &taskId) const
{
 const auto directory = flowOutputRoot(taskId);
 if (directory.isEmpty() || QFileInfo(directory).fileName() != QStringLiteral("Omnora-") + taskId) return false;
 const QFileInfo report(QDir(directory).filePath(QStringLiteral("工作流报告.json")));
 return report.isFile() && isTaskOutput(QFileInfo(directory), report);
}

bool Controller::openFlowReport(const QString &taskId)
{
 return hasFlowReport(taskId) &&
        QDesktopServices::openUrl(QUrl::fromLocalFile(QDir(flowOutputRoot(taskId)).filePath(QStringLiteral("工作流报告.json"))));
}

QString Controller::submitGraphJob(const QVariantMap &workflow, const QVariantList &inputs, const QString &output,
                                  const QString &jobId, const QString &title, const QStringList &idleNodes)
{
 static const QRegularExpression idPattern("^[a-f0-9]{32}$");
 if (!jobId.isEmpty()) {
  if (!idPattern.match(jobId).hasMatch()) return QStringLiteral("自动任务编号无效");
  if (taskStore.contains(jobId)) return {};
 }
 const auto graph = QJsonObject::fromVariantMap(workflow);
 const auto nodes = graph.value("nodes").toArray();
 if (graph.value("version").toInt() != 1 || nodes.isEmpty() || nodes.size() > 32 || inputs.isEmpty() ||
     inputs.size() > 1000 || output.trimmed().isEmpty() || !QDir::isAbsolutePath(output))
  return QStringLiteral("请选择输入、绝对输出路径和有效的工作流节点");
 if (TaskStore::hasPassword(graph))
  return QStringLiteral("工作流不能保存密码或自定义遮盖词");
 for (const auto &entry : nodes) {
  const auto node = entry.toObject();
  if (node.value("kind") != "tool") continue;
  const auto spec = toolRegistry.find(node.value("tool").toString());
  if (spec.isEmpty() || node.value("tool") == "folder.batch" ||
      (!spec.value("missing_engines").toList().isEmpty() && !idleNodes.contains(node.value("id").toString())))
   return QStringLiteral("工具或其处理引擎不可用：") + node.value("tool").toString();
  for (const auto &param : spec.value("params").toList())
   if (param.toMap().value("kind") == "password")
    return QStringLiteral("密码工具不能加入可恢复的工作流");
 }
 auto request = QJsonObject::fromVariantMap({{"workflow", workflow}, {"inputs", inputs}, {"output", output}});
 if (!idleNodes.isEmpty()) request.insert("reviewed_idle_nodes", QJsonArray::fromStringList(idleNodes));
 if (QJsonDocument(request).toJson(QJsonDocument::Compact).size() > 1024 * 1024)
  return QStringLiteral("工作流请求过大");
 const auto before = m_jobs.size();
 enqueue(request, title.isEmpty() ? QStringLiteral("自动化工作流（%1 个节点）").arg(nodes.size()) : title, -1, jobId);
 return m_jobs.size() > before ? QString{} : QStringLiteral("任务历史无法写入，工作流未启动");
}

static void addTaskDisplayDetails(QVariantMap &row, const QJsonObject &request)
{
 const auto inputs = request.value("inputs").toArray();
 row.insert("toolId", request.contains("native_plugin") ? QStringLiteral("native_plugin") : request.value("tool").toString());
 const auto anonymous = request.value("params").toObject().value("anonymous").toVariant().toString();
 const bool hideName = request.value("tool") == "image.privacy_clean" && (anonymous == "true" || anonymous == "1");
 row.insert("inputName", inputs.isEmpty() || hideName ? QString{} : QFileInfo(inputs.first().toString()).fileName());
 row.insert("inputCount", inputs.size());
 if (request.contains("workflow") || request.contains("steps") || request.value("tool") == "folder.batch")
  row.insert("automated", true);
}

QVariantMap Controller::inputMetadata(const QString &path) const
{
 // A disconnected UNC server can stall QFileInfo::exists() on the GUI thread.
 // Unknown metadata is not denial: asynchronous admission/worker remain authoritative.
 if (comparableTaskPath(path).startsWith("//")) return {};
 const QFileInfo info(path);
 if (!info.isAbsolute() || !info.exists()) return {};
 const bool regular = info.isFile();
 return {{"name", info.fileName()}, {"directory", info.isDir()}, {"file", regular},
         {"suffix", info.suffix().toUpper()}, {"bytes", regular ? info.size() : -1},
         {"modifiedMs", regular ? info.lastModified().toMSecsSinceEpoch() : -1}};
}

bool Controller::enqueue(QJsonObject json, QString title, int existing, const QString &jobId,
                         const QStringList &scanSources, const QString &batchParentId) {
 const auto n = json.value("inputs").toArray().size();
 const auto spec = toolRegistry.find(json.value("tool").toString());
 const auto retrySources = json.value("params").toObject().value("retry_sources");
 if (n >= 2 && n <= BatchFeedback::maxItems && spec.value("independentBatch").toBool() &&
     !json.contains("steps") && !json.contains("workflow") && !json.contains("native_plugin") &&
     (retrySources.isUndefined() || (retrySources.isString() && retrySources.toString().isEmpty())) &&
     !TaskStore::hasPassword(json))
  json["independent_batch"] = true;
 if (json.value("tool").toString() == "folder.batch" && batchSession(json).isEmpty()) {
  auto params = json.value("params").toObject();
  params["session"] = TaskStore::newId();
  json["params"] = params;
 }
 const bool retrying = existing >= 0;
 const auto id = retrying ? m_jobs.at(existing).toMap().value("taskId").toString()
                          : jobId.isEmpty() ? TaskStore::newId() : jobId;
 auto project = retrying ? m_jobs.at(existing).toMap().value("projectId").toString() : m_activeProject;
 if (!retrying && json.value("tool") == "network.douyin" && json.contains("_mediaProject"))
  project = json.take("_mediaProject").toString();
 if (!batchParentId.isEmpty()) {
  auto parent = std::find_if(m_jobs.cbegin(), m_jobs.cend(), [&](const auto &entry) {
   return entry.toMap().value("taskId").toString() == batchParentId;
  });
  if (retrying || parent == m_jobs.cend()) return false;
  project = parent->toMap().value("projectId").toString();
 }
 QVariantMap row{{"taskId", id}, {"title", title}, {"state", "等待"}, {"progress", 0.0}, {"projectId", project},
                       {"message", ""}, {"directory", ""}};
 addTaskDisplayDetails(row, json);
 if (json.value("tool") == "network.douyin") attachMediaInfo(row, json);
 const auto presetKey = json.value("_presetUsageKey").toString();
 if (!presetKey.isEmpty()) row.insert("presetUsageKey", presetKey);
 auto tools = TaskHistoryReview::diagnosticToolIds(json);
 tools.removeIf([this](const auto &id) { return toolRegistry.find(id).isEmpty(); });
 row.insert("diagnosticTools", tools);
 row.insert("diagnosticVersion", QCoreApplication::applicationVersion());
 if (json.contains("workflow") || (retrying && m_jobs.at(existing).toMap().value("graph").toBool()))
  row.insert("graph", true);
 const auto output = QDir::fromNativeSeparators(json.value("output").toString());
 if (json.value("tool") != "folder.batch" && QDir::isAbsolutePath(output) && !TaskStore::hasPassword(json)) {
  row.insert("commitRoot", QDir::cleanPath(output));
  json.insert("output_commit_id", id);
 }
 if (!batchParentId.isEmpty()) row.insert("batchSourceId", batchParentId);
 const bool saved = batchParentId.isEmpty() ? storeTask(row, json, true, retrying)
                                            : taskStore.claimFailedBatch(batchParentId, {row, json});
 // Never restart an old attempt without its atomic ledger claim, including when SQLite is unavailable.
 if (!saved && (retrying || !batchParentId.isEmpty() || json.contains("workflow")))
  return false;
 const int index = retrying ? existing : m_jobs.size();
 if (taskDrafts.forget(id)) emit draftTasksChanged();
 if (retrying) {
  retryRequests.remove(index);
  scanQualitySources.remove(index);
  m_jobs[index] = row;
 } else {
  m_jobs.append(row);
 }
 if (TaskStore::hasPassword(json)) recordProjectTask(TaskStore::redactedView(row, json));
 else recordProjectTask(row, json.value("inputs").toVariant().toStringList() + scanSources);
 pending.enqueue({index, std::move(json)});
 emit jobsChanged();
 startNext();
 return true;
}
void Controller::update(int index, QVariantMap values, const QJsonObject *request, bool inFlight) {
 if (index < 0 || index >= m_jobs.size()) return;
 TaskFeedback::attach(values, request ? *request : QJsonObject{});
 auto row = m_jobs.at(index).toMap();
 if (values.value("state").toString() == "完成" && !row.contains("completedMs"))
  values.insert("completedMs", QDateTime::currentMSecsSinceEpoch());
 for (auto it = values.cbegin(); it != values.cend(); ++it)
  row.insert(it.key(), it.value());
 if (request)
  storeTask(row, *request, inFlight);
 if (request && !inFlight)
  recordProjectTask(TaskStore::redactedView(row, *request));
 m_jobs[index] = row;
 emit jobsChanged();
}
QueuePolicy::Capacity Controller::queueCapacity() const
{
 QueuePolicy::Capacity result{static_cast<qsizetype>(workers.size()), 0, false};
 QueuePolicy::sampleMemory(result);
 if (engineRegistry.hasBundledEngines() && !pending.isEmpty())
  QueuePolicy::sampleTempSpace(result);
 for (const auto &slot : workers)
  if (slot.index >= 0) {
   ++result.running;
   result.exclusiveRunning |= slot.heavy;
  }
 return result;
}

void Controller::updateQueueReasons()
{
 const auto capacity = queueCapacity();
 bool hasPrior = false;
 for (const auto &request : pending) {
  const auto budget = QueuePolicy::temporaryBudget(request.json);
  const auto state = QueuePolicy::waitingReason(
      capacity, request.paused, hasPrior, QueuePolicy::requiresExclusive(request.json), budget);
  auto reason = QueuePolicy::reasonText(state);
  if (state == QueuePolicy::WaitReason::LowTempSpace)
   reason += QStringLiteral("，启动至少需要 %1 MiB，当前可用 %2 MiB").arg(budget).arg(capacity.tempFreeMiB);
  if (!request.paused) hasPrior = true;
  if (m_jobs.at(request.index).toMap().value("message").toString() != reason)
   update(request.index, {{"message", reason}});
 }
}

void Controller::startNext()
{
 memoryRetry.stop();
 for (auto &slot : workers) {
  if (slot.index >= 0)
   continue;
  const auto capacity = queueCapacity();
  const auto next = QueuePolicy::next(pending.cbegin(), pending.cend(), capacity,
      [](const Request &item) { return item.paused; },
      [](const Request &item) -> const QJsonObject & { return item.json; });
  if (next == pending.cend()) {
   const auto first = std::find_if(pending.cbegin(), pending.cend(), [](const auto &item) { return !item.paused; });
   if (first != pending.cend()) {
    const auto state = QueuePolicy::waitingReason(capacity, false, false,
        QueuePolicy::requiresExclusive(first->json), QueuePolicy::temporaryBudget(first->json));
    if (state == QueuePolicy::WaitReason::LowMemory || state == QueuePolicy::WaitReason::LowTempSpace)
     memoryRetry.start();
   }
   break;
  }
  const bool heavy = QueuePolicy::requiresExclusive(next->json);
  startJob(slot, pending.takeAt(next - pending.cbegin()), heavy);
  if (heavy) break;
 }
 updateQueueReasons();
}

void Controller::startJob(WorkerSlot &slot, Request request, bool heavy)
{
 slot.index = request.index;
 slot.heavy = heavy;
 slot.request = std::move(request.json);
 const auto tool = slot.request.value("tool").toString();
 slot.draft = tool == "network.douyin" || tool.isEmpty() || TaskStore::hasPassword(slot.request)
     ? TaskDrafts::Entry{} : TaskDrafts::capture(slot.request, toolRegistry.find(tool));
 slot.reply = {};
 slot.cancelTimedOut = false;
 slot.temp = std::make_unique<QTemporaryDir>();
 if (!slot.temp->isValid()) {
  finishJob(slot, {{"state", "失败"}, {"message", "无法建立临时目录"}, {"errorCode", "temp_directory_failed"}});
  return;
 }
 TaskWorkerLifecycle::addWireFields(slot.request, slot.temp->path());
 if (tool == "network.douyin") {
  startNetworkMedia(slot);
  return;
 }
 configure(slot.worker);
 slot.worker.setArguments(TaskWorkerLifecycle::arguments());
 slot.worker.startManaged();
}

void Controller::readWorkerOutput(WorkerSlot &slot, bool finished) {
 const auto chunk = slot.worker.readAllStandardOutput();
 if (slot.index < 0 || !slot.reply.error().isEmpty()) return;
 slot.reply.read(chunk, finished, slot.request.contains("workflow"), [&slot](double fraction, const QString &message) {
  if (slot.cancelDeadline.isActive()) return;
  slot.pendingProgress = {{"progress", fraction}, {"message", message}};
  if (!slot.progressTimer.isActive())
   slot.progressTimer.start();
 });
 if (!slot.reply.error().isEmpty() && !finished) slot.worker.killTree();
}
void Controller::finalize(WorkerSlot &slot, int code, QProcess::ExitStatus exitStatus)
{
 if (slot.index < 0) return;
 readWorkerOutput(slot, true);
 const auto values = TaskCompletion::resolve(slot.request, slot.reply.outcome(), slot.reply.error(),
     code, exitStatus, slot.cancelTimedOut, [this, &slot]() -> QVariantMap {
      const auto receipt = CommittedOutput::read(m_jobs.at(slot.index).toMap());
      return receipt ? receipt.recoveredState() : QVariantMap{};
     });
 finishJob(slot, values);
}
void Controller::finishJob(WorkerSlot &slot, QVariantMap values){
 slot.cancelDeadline.stop();
 slot.progressTimer.stop();
 slot.pendingProgress.clear();
 auto request = std::exchange(slot.request, {});
 TaskWorkerLifecycle::removeTransientFields(request);
 const bool media = request.value("tool") == "network.douyin";
 if (media && values.value("state") == "完成") {
  values["mediaID"] = slot.reply.outcome().value("mediaID").toString();
  const auto quality = slot.reply.outcome().value("quality").toString();
  if (!quality.isEmpty()) values["message"] = tr("已保存 · ") + quality;
 }
 const bool canResume = resumable(request);
 values.insert("pauseRequested", false);
 const auto state = values.value("state").toString();
 const auto retention = TaskCompletion::retention(state, request.value("tool").toString(),
                                                  canResume, TaskStore::hasPassword(request));
 if (retention == TaskCompletion::Retention::Approval) {
  retryRequests.insert(slot.index, request);
 } else if (retention == TaskCompletion::Retention::ScanSource) {
  // Keep the source reference for page review without enabling task retry.
  const auto inputs = request.value("inputs").toArray();
  if (inputs.size() == 1) scanQualitySources.insert(slot.index, inputs.first().toString());
 } else if (retention == TaskCompletion::Retention::Retry || (media && state == "已取消")) {
  retryRequests.insert(slot.index, request);
  values.insert("canRetry",true);
  const auto retry = BatchFeedback::retry(request, values);
  if (!retry.isEmpty()) values.insert("canRetryFailed", true);
  values.insert("canResume", canResume);
 }
 const int finished=slot.index;
 const auto draft = std::exchange(slot.draft, {});
 const bool failed = state == QStringLiteral("失败") && values.value("canRetry").toBool();
 const auto source = m_jobs.at(finished).toMap();
 const auto id = source.value("taskId").toString();
 slot.index=-1;
 if (media) releaseMediaScratch(std::move(slot.temp));
 else slot.temp.reset();
 update(finished,values,&request);
 // Jobs-changed observers may have cleared history or queued another attempt.
 const auto current = m_jobs.value(finished).toMap();
 if (!draft.tool.isEmpty() && current.value("taskId") == id && current.value("state") == state &&
     (state == QStringLiteral("完成") || (failed && taskStore.isCurrentFailure(id)))) {
  taskDrafts.remember(id, source.value("projectId").toString(), draft, failed);
  emit draftTasksChanged();
 }
 QTimer::singleShot(0,this,&Controller::startNext);
}
void Controller::cancel(int index) {
 const auto found = std::find_if(workers.begin(), workers.end(), [index](const auto &slot) { return slot.index == index; });
 if (found != workers.end() && found->temp) {
  auto &slot = *found;
  using namespace TaskWorkerLifecycle;
  if (!canSignal(Intent::Cancel, {}, true, !slot.reply.outcome().isEmpty(), slot.cancelDeadline.isActive())) return;
  const auto failure = writeMarker(Intent::Cancel, slot.temp->path());
  if (failure.isEmpty()) {
   slot.progressTimer.stop();
   slot.pendingProgress.clear();
   slot.cancelDeadline.start(cancelGraceMs);
   update(index, {{"message", "已请求取消，等待安全退出"}});
  } else {
   setStatus(QStringLiteral("无法请求取消：") + failure);
  }
  return;
 }
 for (qsizetype i = 0; i < pending.size(); ++i) {
  if (pending.at(i).index != index) continue;
  const auto request = pending.takeAt(i).json;
  QVariantMap row{{"state", "已取消"}, {"message", "取消排队"}, {"errorCode", "cancelled"}};
  if ((resumable(request) || request.value("tool") == "network.douyin") && !TaskStore::hasPassword(request)) {
   retryRequests.insert(index, request);
   row.insert("canRetry", true);
   row.insert("canResume", resumable(request));
  }
  update(index, row, &request);
  startNext();
  return;
 }
}

void Controller::pauseRunningBatch(int index)
{
 const auto found = std::find_if(workers.begin(), workers.end(), [index](const auto &slot) { return slot.index == index; });
 using namespace TaskWorkerLifecycle;
 if (found == workers.end() || !canSignal(Intent::PauseBatch, found->request.value("tool").toString(),
     bool(found->temp), !found->reply.outcome().isEmpty(), found->cancelDeadline.isActive())) return;
 const auto failure = writeMarker(Intent::PauseBatch, found->temp->path());
 if (!failure.isEmpty()) {
  setStatus(QStringLiteral("无法请求批处理暂停：") + failure);
  return;
 }
 update(index, {{"pauseRequested", true}, {"message", "当前文件处理完后暂停"}});
}

void Controller::pauseQueued(int index, bool paused)
{
 auto next = std::find_if(pending.begin(), pending.end(), [index](const auto &job) { return job.index == index; });
 if (next == pending.end() || next->paused == paused)
  return;
 next->paused = paused;
 update(index, {{"paused", paused}, {"message", paused ? QStringLiteral("已暂停排队") : QString{}}});
 startNext();
}

void Controller::retry(int index)
{
 if (index < 0 || index >= m_jobs.size()) return;
 const auto error = retryTask(m_jobs.at(index).toMap().value("taskId").toString());
 if (!error.isEmpty()) setStatus(error);
}

QString Controller::retryTask(const QString &taskId)
{
 for (int index = 0; index < m_jobs.size(); ++index) {
  const auto row = m_jobs.at(index).toMap();
  if (taskId.isEmpty() || row.value("taskId") != taskId) continue;
  const auto state = row.value("state").toString();
  if (state == QStringLiteral("待人工确认"))
   return QStringLiteral("此任务需要人工确认，请在执行记录中审阅。未重新排队。");
  if (row.contains("batch") && row.value("batch").toMap().value("failed").toInt() > 0) {
   if (row.contains("batchRetriedAs") || !row.value("canRetryFailed").toBool())
    return QStringLiteral("这批失败项目已重新排队或记录不再可用。未重复提交。");
   const auto retry = BatchFeedback::retry(retryRequests.value(index), row);
   if (retry.isEmpty()) return QStringLiteral("无法核对原始失败项目及参数，未重新排队。");
   const auto child = TaskStore::newId();
   if (!enqueue(retry, row.value("title").toString(), -1, child, {}, taskId))
    return QStringLiteral("未重新排队：") + taskStore.error();
   // enqueue can deliver jobsChanged synchronously; SQL consumption above is the
   // authority, even if observers re-enter or a second window clicks first.
   if (index < m_jobs.size() && m_jobs.at(index).toMap().value("taskId") == taskId) {
    auto old = m_jobs.at(index).toMap();
    old["batchRetriedAs"] = child; old["canRetry"] = false; old["canRetryFailed"] = false;
    m_jobs[index] = old;
    retryRequests.remove(index);
    emit jobsChanged();
   }
   return {};
  }
  if (!row.value("canRetry").toBool() || !retryRequests.contains(index) ||
      (state != QStringLiteral("失败") && state != QStringLiteral("已中断") &&
       state != QStringLiteral("已取消") && state != QStringLiteral("可继续")))
   return QStringLiteral("此任务当前不可重试。未重新排队。");
  if (!enqueue(retryRequests.value(index), row.value("title").toString(), index))
   return QStringLiteral("未重新排队：") + taskStore.error();
  return {};
 }
 return QStringLiteral("找不到所选任务，可能已清除。未重新排队。");
}

qint64 Controller::latestTaskEventTime(const QString &taskId) const
{
 return taskStore.latestEventTime(taskId);
}
QString Controller::readWorkflow(const QUrl &url){
 QFile file(localPath(url));
 if(!file.open(QIODevice::ReadOnly)||file.size()>1024*1024){setStatus(QStringLiteral("无法读取工作流文件或文件过大"));return {};}
 return QString::fromUtf8(file.readAll());
}
bool Controller::writeWorkflow(const QUrl &url,const QString &text){
 QSaveFile file(localPath(url));
 const auto data=text.toUtf8();
 if(!file.open(QIODevice::WriteOnly)||file.write(data)!=data.size()||!file.commit()){
  setStatus(QStringLiteral("保存工作流失败：")+file.errorString());
  return false;
 }
 return true;
}
void Controller::openFolder(QString path){if(QFileInfo(path).isDir())QDesktopServices::openUrl(QUrl::fromLocalFile(path));}
void Controller::loadHistory() {
 QSettings settings;
 QList<TaskStore::Record> legacy;
 for (const auto &value : settings.value("jobs").toList()) {
  auto row = value.toMap();
  if (row.isEmpty()) continue;
  row["taskId"] = TaskStore::newId();
  legacy.append({row, {}});
 }
 settings.beginGroup("resume");
 for (const auto &key : settings.childKeys()) {
  const auto request = QJsonObject::fromVariantMap(settings.value(key).toMap());
  if (batchSession(request) != key || request.value("output").toString().isEmpty()) continue;
  legacy.append({{{"taskId", TaskStore::newId()}, {"title", "文件夹批处理"}, {"state", "可继续"}, {"progress", 0.0},
                  {"message", "从已保存的结果接着处理"}, {"canRetry", true}}, request});
 }
 const auto rows = taskStore.migrate(legacy) ? taskStore.load() : legacy;
 if (!taskStore.error().isEmpty())
  reportHistoryError(taskStore.error());
 for (const auto &record : rows) {
  auto row = record.view;
  if (!row.contains("feedback")) TaskFeedback::attach(row, record.request);
  if (record.request.contains("workflow")) row.insert("graph", true);
  if (!record.request.isEmpty()) addTaskDisplayDetails(row, record.request);
  const bool retryable = !record.request.isEmpty() && !TaskStore::hasPassword(record.request);
  row.insert("canRetry", retryable && row.value("state") != QStringLiteral("待人工确认"));
  row.insert("canResume", retryable && resumable(record.request));
  if (row.contains("batch")) row.insert("canRetryFailed", retryable &&
      !BatchFeedback::retry(record.request, row).isEmpty());
  if (record.request.value("tool") == "pdf.scan_quality" && row.value("state") == QStringLiteral("完成")) {
   const auto inputs = record.request.value("inputs").toArray();
   if (inputs.size() == 1) scanQualitySources.insert(m_jobs.size(), inputs.first().toString());
  }
  if (retryable)
   retryRequests.insert(m_jobs.size(), record.request);
  m_jobs.append(row);
 }
}
void Controller::reportHistoryError(const QString &error) {
 const auto message = QStringLiteral("任务历史保存或读取失败：") + error;
 if (m_historyWarning == message) return;
 m_historyWarning = message;
 emit historyWarningChanged();
}
bool Controller::storeTask(const QVariantMap &row, const QJsonObject &request, bool inFlight, bool claimRetry) {
 const auto tool = request.value("tool").toString();
 const auto params = request.value("params").toObject();
 const bool inlineDraft = (tool == "doc.markdown" && !params.value("draft").toString().isEmpty()) ||
                          (tool == "subtitle.edit" && !params.value("cues").toString().isEmpty());
 auto persisted = row;
 for (const auto *key : {"toolId", "inputName", "inputCount"})
  persisted.remove(key);
 const TaskStore::Record record{persisted, inlineDraft ? QJsonObject{} : request};
 if (claimRetry ? taskStore.claimRetry(record) : taskStore.save(record, inFlight)) {
  emit taskEventsChanged(row.value("taskId").toString());
  return true;
 }
 // A stale, refused retry has a local action notice. It did not corrupt history.
 if (!claimRetry) reportHistoryError(taskStore.error());
 return false;
}
QVariantList Controller::taskEvents(const QString &taskId) {
 auto rows = taskStore.events(taskId);
 for (auto &item : rows) {
  auto view = item.toMap();
  TaskFeedback::attach(view);
  item = view;
 }
 return rows;
}

QString Controller::taskDiagnostic(const QString &taskId) {
 return TaskHistoryReview::diagnostic(m_jobs, taskId,
     [this](const QString &id) { return taskStore.events(id); },
     [this](const QString &id) { return toolRegistry.find(id); },
     [this](qsizetype index) { return retryRequests.value(int(index)); }, hasBundledEngines());
}

void Controller::startToolPreflight(const QString &ticket, const QVariantList &steps,
                                    const QVariantList &inputs, const QString &output, bool independent)
{
 const QJsonObject request{{"_ticket", ticket}, {"steps", QJsonArray::fromVariantList(steps)},
                           {"inputs", QJsonArray::fromVariantList(inputs)}, {"output",output},
                           {"independent_batch",independent}};
 if (toolAdmission.busy()) {
  nextToolCheck = request;
  toolAdmission.cancel();
 } else toolAdmission.start("check-tool-inputs", 45000, request);
}
void Controller::cancelToolPreflight() { nextToolCheck={}; toolAdmission.cancel(); }

QVariantMap Controller::jobPreflight(const QStringList &toolIds, const QVariantList &inputs, const QString &output) const
{
 return inspectJobPreflight(toolIds, inputs, output, [this](const QString &id) { return toolRegistry.find(id); });
}

QString Controller::taskDiagnosticBatch(const QStringList &taskIds)
{
 return TaskHistoryReview::diagnosticBatch(m_jobs, taskIds,
     [this](const QString &id) { return taskStore.events(id); });
}

QString Controller::applicationLogPreview(int limit, bool problemsOnly, bool summaryOnly, const QString &format) const
{
 if (!TaskHistoryReview::validLogLimit(limit)) return {};
 return TaskHistoryReview::applicationLog(
     taskStore.recentLogEvents(limit + 1, problemsOnly), toolRegistry.tools(), limit, problemsOnly, summaryOnly, format);
}

QString Controller::copyApplicationLogSummary(const QString &preview, int limit, bool problemsOnly)
{
 const auto report = applicationLogPreview(limit, problemsOnly, true, "txt");
 if (report.isEmpty() || report != preview)
  return QStringLiteral("摘要或所选范围已变化，请刷新预览后再复制。");
 return copyText(report);
}

static QString writeReviewedLog(const QUrl &destination, const QString &report, const QString &format)
{
 const auto path = destination.isLocalFile() ? destination.toLocalFile() : QString{};
 if (path.isEmpty() || !destination.host().isEmpty() || comparableTaskPath(path).startsWith("//") ||
     destination.hasQuery() || destination.hasFragment())
  return QStringLiteral("请选择本地文件位置");
 const auto failure = QStringLiteral("无法保存应用日志，请检查文件夹权限或选择新文件名。");
 return format == "txt" ? ReportExports::writeNewTextReport(QFileInfo(path), report.toUtf8(), failure)
                        : ReportExports::writeNewJsonReport(QFileInfo(path), report.toUtf8(), failure);
}

QString Controller::exportApplicationLog(const QString &preview, const QUrl &destination,
                                         int limit, bool problemsOnly, bool summaryOnly, const QString &format) const
{
 const auto report = applicationLogPreview(limit, problemsOnly, summaryOnly, format);
 if (report.isEmpty() || report != preview)
  return QStringLiteral("任务记录、引擎状态或格式已变化，请刷新预览后再保存。");
 return writeReviewedLog(destination, report, format);
}

QVariantMap Controller::taskLogPreview(const QString &taskId, int limit, bool problemsOnly,
                                       bool summaryOnly, const QString &format) const
{
 if (!TaskHistoryReview::validLogLimit(limit)) return {};
 return TaskHistoryReview::taskLog(taskStore.recentLogEvents(limit + 1, problemsOnly, taskId),
                                   toolRegistry.tools(), m_jobs, taskId, limit, problemsOnly, summaryOnly, format);
}

QString Controller::copyTaskLogSummary(const QString &taskId, const QVariantMap &reviewed,
                                       int limit, bool problemsOnly)
{
 const auto current = taskLogPreview(taskId, limit, problemsOnly, true, "txt");
 if (current.isEmpty() || current != reviewed)
  return QStringLiteral("所选任务或摘要已变化，请刷新预览后再复制。");
 return copyText(current.value("text").toString());
}

QString Controller::exportTaskLog(const QString &taskId, const QVariantMap &reviewed, const QUrl &destination,
                                  int limit, bool problemsOnly, bool summaryOnly, const QString &format) const
{
 const auto current = taskLogPreview(taskId, limit, problemsOnly, summaryOnly, format);
 if (current.isEmpty() || current != reviewed)
  return QStringLiteral("所选任务、范围或内容已变化，请刷新预览后再保存。");
 return writeReviewedLog(destination, current.value("text").toString(), format);
}

QString Controller::exportTaskDiagnosticBatch(const QStringList &taskIds, const QUrl &destination)
{
 const auto report = taskDiagnosticBatch(taskIds);
 if (report.isEmpty()) return QStringLiteral("所选任务已变化，或没有选择有效任务（最多 50 项）");
 const auto path = localPath(destination);
 if (comparableTaskPath(path).startsWith("//")) return QStringLiteral("请选择本地 JSON 文件位置");
 return ReportExports::writeNewJsonReport(QFileInfo(path), report.toUtf8(),
     QStringLiteral("无法保存所选任务诊断，请检查权限或选择新文件名"));
}

QString Controller::exportTaskDiagnostic(const QString &taskId, const QUrl &destination) {
 const auto report = taskDiagnostic(taskId).toUtf8();
 if (report.isEmpty()) return QStringLiteral("当前任务没有可导出的诊断");
 return ReportExports::writeNewJsonReport(QFileInfo(localPath(destination)), report,
     QStringLiteral("无法保存任务诊断，请检查权限或选择新文件名"));
}

QString Controller::exportLibraryMaintenanceReport(const QVariantMap &snapshot, const QUrl &destination,
                                                    bool includePaths) const {
 const auto report = ReportExports::libraryMaintenanceReport(snapshot, includePaths);
 if (report.isEmpty()) return QStringLiteral("当前没有可保存的报告");
 if (report.size() > 16 * 1024 * 1024) return QStringLiteral("报告过大，请保存不含路径的摘要");
 const auto path = localPath(destination);
 if (comparableTaskPath(path).startsWith("//"))
  return QStringLiteral("请选择本地 JSON 文件位置");
 return ReportExports::writeNewJsonReport(QFileInfo(path), report,
     QStringLiteral("无法保存资料库报告，请检查权限或选择新文件名"));
}
void Controller::clearHistory(){
 if(busy())return;
 if (!taskStore.clearHistory()) {
  reportHistoryError(taskStore.error());
  return;
 }
 QSettings settings;
 settings.remove("jobs");
 settings.remove("resume");
 settings.sync();
 if (settings.status() != QSettings::NoError)
  reportHistoryError(QStringLiteral("无法清除旧版历史备份"));
 m_jobs.clear();
 taskDrafts.clear();
 emit draftTasksChanged();
 retryRequests.clear();
 scanQualitySources.clear();
 workflowSamples.clear();
 emit jobsChanged();
}
