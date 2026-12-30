#pragma once
#include <array>
#include <QObject>
#include <QUrl>
#include <QProcess>
#include <QVariant>
#include <QQueue>
#include <QHash>
#include <QTemporaryDir>
#include <QTimer>
#include <QWindow>
#include <QJsonObject>
#include <memory>
#include "networkmedia.h"
#include "engineregistry.h"
#include "workflowsamples.h"
#include "taskreplydecoder.h"
#include "extensionstore.h"
#include "flowschedule.h"
#include "flowreviewreceipt.h"
#include "inspectionrunner.h"
#include "documentviewerservice.h"
#include "inputassistservice.h"
#include "folderintakeservice.h"
#include "librarycomparison.h"
#include "previewservice.h"
#include "projectcatalog.h"
#include "studyreview.h"
#include "taskstore.h"
#include "taskdrafts.h"
#include "toolregistry.h"
#include "toolhelpsearch.h"
namespace QueuePolicy { struct Capacity; }

class Controller final : public QObject {
 Q_OBJECT
 Q_PROPERTY(QVariantList tools READ tools NOTIFY toolsChanged)
 Q_PROPERTY(QVariantList jobs READ jobs NOTIFY jobsChanged)
 Q_PROPERTY(QStringList draftTaskIds READ draftTaskIds NOTIFY draftTasksChanged)
 Q_PROPERTY(QString status READ status NOTIFY statusChanged)
 Q_PROPERTY(QString historyWarning READ historyWarning NOTIFY historyWarningChanged)
 Q_PROPERTY(bool busy READ busy NOTIFY jobsChanged)
 Q_PROPERTY(QString outputDefault READ outputDefault CONSTANT)
 Q_PROPERTY(bool systemDark READ systemDark NOTIFY systemThemeChanged)
 Q_PROPERTY(QObject *networkMedia READ networkMedia CONSTANT)
 Q_PROPERTY(QObject *documentViewer READ documentViewer CONSTANT)
 Q_PROPERTY(QObject *inputAssist READ inputAssist CONSTANT)
 Q_PROPERTY(QObject *folderIntake READ folderIntake CONSTANT)
 Q_PROPERTY(bool inspecting READ inspecting NOTIFY inspectionChanged)
 Q_PROPERTY(QVariantList presets READ presets NOTIFY presetsChanged)
 Q_PROPERTY(QStringList favorites READ favorites NOTIFY favoritesChanged)
 Q_PROPERTY(bool hasFavoriteOrder READ hasFavoriteOrder NOTIFY favoritesChanged)
 Q_PROPERTY(bool hasBundledEngines READ hasBundledEngines CONSTANT)
 Q_PROPERTY(QVariantList engineOptions READ engineOptions CONSTANT)
 Q_PROPERTY(QVariantList projects READ projects NOTIFY projectsChanged)
 Q_PROPERTY(QString activeProject READ activeProject NOTIFY projectsChanged)
 Q_PROPERTY(bool keepInTray READ keepInTray WRITE setKeepInTray NOTIFY keepInTrayChanged)
public:
 QObject *networkMedia() { return &mediaService; }
 Q_INVOKABLE void checkHandoff(int request, QString manifest, QString folder);
 Q_INVOKABLE QVariantMap submitNetworkMedia(const QVariantList &entries, bool compat, QString output);
 explicit Controller(const QString &taskDirectory, QObject *parent=nullptr);
 ~Controller() override;
 QVariantList tools() const {return toolRegistry.tools();}
 Q_INVOKABLE QVariantMap helpEntry(const QString &id) const;
 Q_INVOKABLE QVariantList helpTopics(const QString &query, const QString &kind,
                                     const QString &group, int limit) const;
 Q_INVOKABLE QString helpFormat(const QVariantMap &tool) const;
 Q_INVOKABLE QVariantList helpParameters(const QVariantMap &tool) const;
 Q_INVOKABLE QString helpTip(const QVariantMap &tool, const QString &key) const;
 QVariantList jobs() const {return m_jobs;}
 QStringList draftTaskIds() const { return taskDrafts.ids(m_activeProject); }
 Q_INVOKABLE QVariantMap reviewTaskDraft(const QString &id, const QVariantList &inputs) const {
  auto result = taskDrafts.review(id, m_activeProject, inputs);
  if (result.value("fromFailure").toBool() && !taskStore.isCurrentFailure(id)) return {};
  return result;
 }
 QString status() const {return m_status;}
 QString historyWarning() const { return m_historyWarning; }
 bool busy() const;
 QString outputDefault() const;
 bool systemDark() const;
 QObject *documentViewer() { return &viewer; }
 QObject *inputAssist() { return &inputAssistance; }
 QObject *folderIntake() { return &folderIntakeService; }
 bool inspecting() const { return inspection.busy(); }
 QVariantList presets() const { return m_presets; }
 QStringList favorites() const { return m_favorites; }
 QVariantList projects() const { return m_projects; }
 QString activeProject() const { return m_activeProject; }
 Q_INVOKABLE QString reloadProjects();
 Q_INVOKABLE QVariantMap libraryView() const { return projectCatalog.libraryView(); }
 Q_INVOKABLE QString exportLibraryConfiguration(const QUrl &target) const {
  return LibraryComparison::exportConfiguration(projectCatalog.libraryView(), localPath(target));
 }
 Q_INVOKABLE QVariantMap compareLibraryConfigurations(const QUrl &before, const QUrl &after) const {
  return LibraryComparison::compareConfigurations(localPath(before), localPath(after));
 }
 Q_INVOKABLE QVariantMap compareLibraryReferences(const QString &left, const QString &right) const {
  return LibraryComparison::compareReferences(projectCatalog.libraryView(), left, right);
 }
 Q_INVOKABLE QString checkLibraryReferences(const QString &id);
 Q_INVOKABLE QString previewLibraryImport(const QString &id, const QStringList &paths, const QString &taskId);
 Q_INVOKABLE QString confirmLibraryImport(const QString &id, const QVariantList &selection, const QString &taskId);
 Q_INVOKABLE QString previewLibraryRelocation(const QString &id, const QString &oldRoot, const QUrl &newRoot);
 Q_INVOKABLE QString exportLibraryMaintenanceReport(const QVariantMap &snapshot, const QUrl &destination,
                                                      bool includePaths) const;
 Q_INVOKABLE QString relocateLibraryReferences(const QString &id, const QString &oldRoot, const QUrl &newRoot,
                                               const QVariantMap &selection);
 Q_INVOKABLE QString relinkLibraryReference(const QString &id, const QString &asset, const QString &previous, const QUrl &replacement);
 Q_INVOKABLE QString removeCheckedLibraryMembers(const QString &id, const QVariantMap &paths) {
  return projectCatalog.removeCheckedLibraryMembers(id, paths);
 }
 Q_INVOKABLE QVariantMap extensions() const { return extensionStore.view(); }
 Q_INVOKABLE QString installExtension(const QUrl &source) const { return extensionStore.install(source.toLocalFile()); }
 Q_INVOKABLE QString enableExtension(const QString &id, bool enable) const { return extensionStore.setEnabled(id, enable); }
 Q_INVOKABLE QString uninstallExtension(const QString &id) const { return extensionStore.remove(id); }
 Q_INVOKABLE QString runExtension(const QString &id, const QVariantList &inputs, const QString &output);
 Q_INVOKABLE bool nativePluginsAvailable() const;
 Q_INVOKABLE QString manageNativePlugins(const QString &action, const QVariantMap &fields);
 Q_INVOKABLE QString runNativePlugin(const QString &id, const QString &packageSha256, const QVariantList &inputs,
                                     const QString &output, const QString &filename, const QString &grantId);
 Q_INVOKABLE QString previewImagePrivacy(const QString &action, const QVariantMap &fields);
 Q_INVOKABLE QString readImagePrivacyReport(int jobIndex, const QString &path);
 Q_INVOKABLE QVariantMap createLibrary(const QString &name) { return projectCatalog.createLibrary(name); }
 Q_INVOKABLE QString removeLibrary(const QString &id) { return projectCatalog.removeLibrary(id); }
 Q_INVOKABLE QString addLibraryMembers(const QString &id, const QStringList &paths, const QString &projectId,
                                       const QString &taskId) { return projectCatalog.addLibraryMembers(id, paths, projectId, taskId); }
 Q_INVOKABLE QString removeLibraryMember(const QString &id, const QString &asset) { return projectCatalog.removeLibraryMember(id, asset); }
 Q_INVOKABLE QString libraryCatalogRevision() const { return projectCatalog.libraryCatalogRevision(); }
 Q_INVOKABLE QString removeReviewedLibraryMember(const QString &id, const QString &asset, const QString &path,
                                                const QStringList &tags, const QString &revision) {
  return projectCatalog.removeReviewedLibraryMember(id, asset, path, tags, revision);
 }
 Q_INVOKABLE QVariantMap libraryInputs(const QString &id, const QString &asset) const { return projectCatalog.libraryInputs(id, asset); }
 Q_INVOKABLE QString changeMemberTag(const QString &id, const QString &asset, const QString &label, bool add) {
  return projectCatalog.changeMemberTags(id, {asset}, label, add);
 }
 Q_INVOKABLE QString changeMemberTags(const QString &id, const QStringList &assets, const QString &label, bool add) {
  return projectCatalog.changeMemberTags(id, assets, label, add);
 }
 Q_INVOKABLE QVariantList filterLibraryMembers(const QVariantList &members, const QVariantMap &filter) const {
  return ProjectCatalog::filterMembers(members, filter);
 }
 Q_INVOKABLE QVariantMap libraryInputReceipt(const QString &id, const QVariantMap &filter, const QStringList &shown,
                                           const QVariantMap &selection) const {
  return projectCatalog.libraryInputReceipt(id, filter, shown, selection);
 }
 Q_INVOKABLE QVariantMap filteredLibraryInputs(const QString &id, const QVariantMap &filter, const QStringList &shown) const {
  return projectCatalog.libraryInputs(id, {}, filter, shown);
 }
 Q_INVOKABLE QVariantMap selectedLibraryInputs(const QString &id, const QVariantMap &filter, const QStringList &shown,
                                               const QVariantMap &selection) const {
  return projectCatalog.selectedLibraryInputs(id, filter, shown, selection);
 }
 Q_INVOKABLE QVariantMap saveProject(QString id, const QString &name, const QVariantList &inputs);
 Q_INVOKABLE QVariantMap relocateProjectInput(const QString &id, const QString &previous, const QUrl &replacement);
 Q_INVOKABLE QVariantMap projectTaskTrace(const QString &id, const QString &taskId) const;
 Q_INVOKABLE QString searchProject(const QString &id, const QString &query);
 Q_INVOKABLE QString searchLibrary(const QString &id, const QVariantMap &filter, const QStringList &shown, const QString &query);
 Q_INVOKABLE QString findLibraryFiles(const QString &id, const QVariantMap &filter, const QStringList &shown, const QVariantMap &fields);
 Q_INVOKABLE QString openLibraryCollection(const QString &id, const QString &queryId, int recentDays);
 Q_INVOKABLE QString validateLibraryCollectionHit(const QString &id, const QString &queryId, const QVariantMap &hit) const;
 Q_INVOKABLE QString rememberLibraryWorkflow(const QString &id, const QUrl &file, const QString &previewedText = {}) const {
  return projectCatalog.rememberLibraryWorkflow(id, localPath(file), previewedText);
 }
 Q_INVOKABLE QString relocateLibraryWorkflow(const QString &id, const QString &previous, const QUrl &file) const {
  return projectCatalog.relocateLibraryWorkflow(id, previous, localPath(file));
 }
 Q_INVOKABLE QString setLibraryWorkflowLabel(const QString &id, const QString &path, const QString &label) const {
  return projectCatalog.setLibraryWorkflowLabel(id, path, label);
 }
 Q_INVOKABLE QString forgetLibraryWorkflow(const QString &id, const QString &path) const {
  return projectCatalog.forgetLibraryWorkflow(id, path);
 }
 Q_INVOKABLE QVariantMap libraryWorkflow(const QString &id, const QString &path) const {
  return projectCatalog.libraryWorkflow(id, path);
 }
 Q_INVOKABLE QVariantMap readLocalWorkflow(const QUrl &file) const {
  return ProjectCatalog::readLocalWorkflow(localPath(file));
 }
 Q_INVOKABLE QVariantMap saveLibraryQuery(const QString &id, const QString &name, const QVariantMap &filter, const QVariantMap &fields) const {
  return projectCatalog.saveLibraryQuery(id, name, filter, fields);
 }
 Q_INVOKABLE QString removeLibraryQuery(const QString &id, const QString &queryId) const {
  return projectCatalog.removeLibraryQuery(id, queryId);
 }
 Q_INVOKABLE QString configureLibraryIndex(const QString &id, bool enabled, bool clear) const {
  return projectCatalog.configureLibraryIndex(id, enabled, clear);
 }
 Q_INVOKABLE void discardStudyReview(const QString &revision) { studyReview.discard(revision); }
 Q_INVOKABLE QVariantMap studyReviewPreview(const QVariantMap &selection) const;
 Q_INVOKABLE QString copyStudyReview(const QVariantMap &selection, const QVariantMap &preview);
 Q_INVOKABLE QString saveStudyReview(const QVariantMap &selection, const QVariantMap &preview, const QUrl &destination) const;
 Q_INVOKABLE QString validateLibraryHit(const QString &id, const QVariantMap &filter, const QStringList &shown, const QVariantMap &hit) const;
 Q_INVOKABLE QVariantMap libraryHitOrigin(const QString &id, const QVariantMap &filter, const QStringList &shown, const QVariantMap &hit) const;
 Q_INVOKABLE QString setProjectIndexEnabled(const QString &id, bool enabled);
 Q_INVOKABLE void cancelProjectSearch();
 Q_INVOKABLE bool isCurrentProjectHit(const QVariantMap &hit) const;
 Q_INVOKABLE QString removeProject(const QString &id);
 Q_INVOKABLE bool activateProject(const QString &id);
 Q_INVOKABLE bool setFavorites(const QStringList &ids);
 bool hasFavoriteOrder() const { return m_hasFavoriteOrder; }
 Q_INVOKABLE void previewStudio(const QString &tool, const QVariantList &inputs, const QVariantMap &params,
                                const QVariantMap &options);
 Q_INVOKABLE void clearStudioPreview();
 Q_INVOKABLE void playStudioSample(const QUrl &url);
 Q_INVOKABLE QString copyText(const QString &text);
 Q_INVOKABLE void toggleWindowMaximized(QWindow *window);
 bool hasBundledEngines() const { return engineRegistry.hasBundledEngines(); }
 QVariantList engineOptions() const { return engineRegistry.options(); }
 Q_INVOKABLE QString savePreset(QString name, const QString &tool, const QVariantMap &params,
                                const QVariantList &inputs);
 Q_INVOKABLE QString removePreset(const QString &name);
 Q_INVOKABLE QString saveWorkflowPreset(QString name, const QVariantList &steps, const QVariantList &inputs);
 Q_INVOKABLE QVariantList resultItems(int index) const;
 Q_INVOKABLE bool isDocumentFormat(const QString &name) const;
 Q_INVOKABLE QVariantList readableTaskDocuments(int index, const QString &taskId, const QVariantList &paths) const;
 Q_INVOKABLE QVariantMap taskDocumentPairs(const QString &oldId, const QString &newId) const;
 Q_INVOKABLE QVariantList readableTaskPair(const QString &oldId, const QString &newId, const QString &relative) const;
 Q_INVOKABLE QVariantMap scanQualityPages(int index, const QString &reportPath) const;
 Q_INVOKABLE QVariantMap compareTaskResults(const QString &before, const QString &after) const;
 Q_INVOKABLE QString presetUsageKey(const QString &identity) const;
 Q_INVOKABLE bool submitPreset(const QString &identity, const QString &tool, const QVariantList &steps,
                               const QVariantList &inputs, const QVariantMap &params, const QString &output);
 Q_INVOKABLE QVariantList useResults(int index, const QVariantList &paths) const;
 Q_INVOKABLE QString addTaskResultsToLibrary(const QString &libraryId, const QString &taskId, const QStringList &paths) const;
 Q_INVOKABLE bool openResult(int index, const QString &path);
 Q_INVOKABLE QVariantList taskEvents(const QString &taskId);
 Q_INVOKABLE QString taskDiagnostic(const QString &taskId);
 Q_INVOKABLE QString applicationLogPreview(int limit = 100, bool problemsOnly = false, bool summaryOnly = false,
                                          const QString &format = "json") const;
 Q_INVOKABLE QString exportApplicationLog(const QString &preview, const QUrl &destination,
                                         int limit = 100, bool problemsOnly = false, bool summaryOnly = false,
                                         const QString &format = "json") const;
 Q_INVOKABLE QString copyApplicationLogSummary(const QString &preview, int limit, bool problemsOnly);
 Q_INVOKABLE QVariantMap taskLogPreview(const QString &taskId, int limit, bool problemsOnly,
                                        bool summaryOnly, const QString &format) const;
 Q_INVOKABLE QString copyTaskLogSummary(const QString &taskId, const QVariantMap &reviewed,
                                        int limit, bool problemsOnly);
 Q_INVOKABLE QString exportTaskLog(const QString &taskId, const QVariantMap &reviewed, const QUrl &destination,
                                   int limit, bool problemsOnly, bool summaryOnly, const QString &format) const;
 // Private, read-only worker: the caller must confirm the same UI revision before submitting.
 Q_INVOKABLE void startToolPreflight(const QString &ticket, const QVariantList &steps,
                                     const QVariantList &inputs, const QString &output, bool independent);
 Q_INVOKABLE void cancelToolPreflight();
 Q_INVOKABLE QVariantMap jobPreflight(const QStringList &toolIds, const QVariantList &inputs, const QString &output) const;
 Q_INVOKABLE QString taskDiagnosticBatch(const QStringList &taskIds);
 Q_INVOKABLE QString exportTaskDiagnosticBatch(const QStringList &taskIds, const QUrl &destination);
 Q_INVOKABLE QString exportTaskDiagnostic(const QString &taskId, const QUrl &destination);
 Q_INVOKABLE void previewRename(const QVariantList &inputs, const QVariantMap &params);
 Q_INVOKABLE QVariantMap pasteClipboardInput() const;
 Q_INVOKABLE void reload();
 Q_INVOKABLE QString localPath(const QUrl &url) const;
 Q_INVOKABLE QStringList inputSuffixes(const QVariantList &paths) const;
 Q_INVOKABLE QVariantMap inputMetadata(const QString &path) const;
 Q_INVOKABLE QVariantMap enginePaths() const;
 Q_INVOKABLE void checkEngines(const QVariantMap &paths, bool save);
 Q_INVOKABLE void checkBundledEngines();
 Q_INVOKABLE void previewPdf(const QVariantList &inputs, int remaining);
 Q_INVOKABLE void clearPdfPreview();
 Q_INVOKABLE void previewPdfCompression(const QVariantList &inputs, const QString &pages, int targetKiB, int page);
 Q_INVOKABLE void clearPdfCompression();
 Q_INVOKABLE QString savePdfCompression(const QString &output);
 Q_INVOKABLE bool desktopWallpaperSupported() const;
 Q_INVOKABLE QString applyImageWorkbenchWallpaper(int revision);
 Q_INVOKABLE void previewImageWorkbench(const QString &path, const QVariantMap &edits, int revision);
 Q_INVOKABLE void previewPdfReader(const QVariantMap &request);
 Q_INVOKABLE void clearWorkbench(const QString &kind);
 Q_INVOKABLE QString saveWorkbench(const QString &kind, const QString &output, int revision = -1);
 Q_INVOKABLE QString submit(QString tool,QVariantList inputs,QVariantMap params,QString output);
 Q_INVOKABLE QString submitImageTargetRetry(int index, const QVariantList &outputs, const QString &output);
 Q_INVOKABLE QVariantMap checkStudyArchiveRecord(const QString &library, const QString &path) const;
 Q_INVOKABLE QString submitScanRetry(int index, const QString &report, const QVariantList &paths, const QString &output);
 Q_INVOKABLE void submitWorkflow(QVariantList steps,QVariantList inputs,QString output);
 Q_INVOKABLE QString submitGraph(const QVariantMap &workflow, const QVariantList &inputs, const QString &output);
 Q_INVOKABLE QString submitReviewedGraph(const QVariantMap &workflow, const QVariantList &inputs,
                                         const QString &output, const QString &snapshot);
 Q_INVOKABLE QString submitGraphSample(const QVariantMap &workflow, const QVariantList &samples);
 void resetFlowObservations() { flowSchedule.resetObservations(); }
 Q_INVOKABLE QVariantMap flowRule() const;
 Q_INVOKABLE QString configureFlow(const QVariantMap &configuration);
 Q_INVOKABLE QString snoozeFlowRule(const QString &id, qint64 until);
 Q_INVOKABLE QString flowRuleAction(const QString &id, const QString &operation);
 Q_INVOKABLE QString flowTemplate(const QString &name) const;
 bool keepInTray() const;
 void setKeepInTray(bool enabled);
 Q_INVOKABLE void previewGraph(const QVariantMap &workflow, const QVariantList &inputs);
 Q_INVOKABLE QVariantList flowNodes(const QString &taskId) const;
 Q_INVOKABLE QVariantMap flowNodeIssuePage(const QString &taskId,const QString &nodeId,const QString &group,int page) const;
 Q_INVOKABLE QString approveFlow(const QString &taskId, const QString &nodeId, const QString &token);
 Q_INVOKABLE bool revealFlowOutput(const QString &taskId, const QString &relative);
 Q_INVOKABLE bool hasFlowReport(const QString &taskId) const;
 Q_INVOKABLE bool openFlowReport(const QString &taskId);
 Q_INVOKABLE void cancel(int index);
 Q_INVOKABLE void pauseRunningBatch(int index);
 Q_INVOKABLE void pauseQueued(int index, bool paused);
 Q_INVOKABLE void retry(int index);
 Q_INVOKABLE QString retryTask(const QString &taskId);
 Q_INVOKABLE qint64 latestTaskEventTime(const QString &taskId) const;
 Q_INVOKABLE QString readWorkflow(const QUrl &url);
 Q_INVOKABLE bool writeWorkflow(const QUrl &url, const QString &text);
 Q_INVOKABLE void openFolder(QString path);
 Q_INVOKABLE void clearHistory();
signals:
 void handoffChecked(int request, QVariantMap result);
 void libraryReferencesChecked(const QString &id, const QVariantMap &result);
 void libraryImportPreviewed(const QString &id, const QVariantMap &result);
 void libraryRelocationPreviewed(const QString &id, const QVariantMap &result);
 void toolsChanged(); void jobsChanged(); void statusChanged(); void systemThemeChanged();
 void historyWarningChanged();
 void draftTasksChanged();
 void taskEventsChanged(const QString &taskId);
 void inspectionChanged();
 void toolPreflightReady(const QString &ticket, const QVariantMap &result);
 void presetsChanged();
 void favoritesChanged();
 void projectsChanged();
 void projectSearchReady(QString projectId, QVariantMap result, QString error);
 void librarySearchReady(QString libraryId, QVariantMap result, QString error);
 void libraryCollectionReady(QString libraryId, QString queryId, QVariantMap result, QString error);
 void keepInTrayChanged();
 void studioPreviewReady(QVariantMap preview, QString error);
 void flowPreviewReady(QVariantMap result, QString error);
 void nativePluginsReady(QString action, QVariantMap result, QString error);
 void imagePrivacyReady(QString action, QVariantMap result, QString error);
 void imageWorkbenchReady(int revision, QVariantMap preview, QString error);
 void pdfReaderReady(QString action, QVariantMap result, QString error, QString requestId);
 void enginesChecked(QVariantMap results, QString message);
 void pdfPreviewReady(QVariantList pages, QString error);
 void pdfCompressionReady(QVariantMap preview, QString error);
 void renamePreviewReady(QVariantList rows, QString plan, QString error);
private:
 struct Request {int index; QJsonObject json; bool paused = false;};
 struct WorkerSlot {
  WorkerProcess worker;
  QTimer cancelDeadline;
  QTimer progressTimer;
  QJsonObject request;
  TaskDrafts::Entry draft;
  WorkerProtocol::TaskReplyDecoder reply;
  QVariantMap pendingProgress;
  std::unique_ptr<QTemporaryDir> temp;
  int index = -1;
  bool heavy = false;
  bool cancelTimedOut = false;
 };
 QProcess *handoffProcess = nullptr;
 NetworkMedia mediaService;
 QQueue<QJsonObject> mediaAdmissions;
 void admitNetworkMedia();
 void startNetworkMedia(WorkerSlot &slot);
 static void attachMediaInfo(QVariantMap &row, const QJsonObject &request);
 WorkflowSamples workflowSamples;
 const EngineRegistry engineRegistry;
 ToolRegistry toolRegistry;
 mutable ToolHelpSearch helpSearch;
 mutable bool helpSearchReady = false;
 DocumentViewerService viewer;
 InputAssistService inputAssistance;
 FolderIntakeService folderIntakeService;
 InspectionRunner inspection;
 InspectionRunner toolAdmission;
 QJsonObject nextToolCheck;
 FlowReviewReceipt flowReview;
 PreviewService previews;
 TaskStore taskStore;
 TaskDrafts taskDrafts;
 ProjectCatalog projectCatalog;
 StudyReview studyReview;
 ExtensionStore extensionStore;
 std::unique_ptr<QLockFile> projectIndexLock;
 QString projectIndexPath;
 QString libraryIndexPath;
 FlowSchedule flowSchedule;
 QTimer triggerTimer;
 QTimer memoryRetry;
 QString lastTriggerError;
 QVariantList m_projects;
 bool m_checkingLibraryReferences = false;
 QVariantMap libraryImportTask(const QString &taskId) const;
 QString runLibraryCheck(const QString &id, void (Controller::*complete)(const QString &, const QVariantMap &),
                         std::function<QVariantMap()> work);
 QString m_activeProject;
 void recordProjectTask(const QVariantMap &task, const std::optional<QStringList> &submittedInputs = std::nullopt);
 QString m_historyWarning;
 QVariantList m_jobs;
 QString m_status;
 std::array<WorkerSlot, 2> workers;
 QQueue<Request> pending;
 QVariantList m_presets;
 QStringList m_favorites;
 bool m_hasFavoriteOrder = false;
 QString storePreset(QString name, QVariantMap preset, const QVariantList &inputs);
 QString presetParameters(const QString &tool, const QVariantMap &params, QVariantMap &values) const;
 QString writePresets(const QVariantList &presets);
 QHash<int,QJsonObject> retryRequests;
 QHash<int,QString> scanQualitySources;
 QVariantMap candidateEngines;
 bool saveEngines = false;
 void finishEngineCheck(const QJsonValue &result, QString error);
 QString startLibrarySearch(const QString &id, const QVariantMap &filter, const QStringList &shown,
                            const QString &command, QJsonObject request);
 QString recordPreviewExport(const PreviewService::SavedPreview &saved, const QString &title);
 void attachWorker(WorkerSlot &slot);
 QueuePolicy::Capacity queueCapacity() const;
 void updateQueueReasons();
 void startJob(WorkerSlot &slot, Request request, bool heavy);
 void finishJob(WorkerSlot &slot, QVariantMap values);
 void readWorkerOutput(WorkerSlot &slot, bool finished = false);
 bool storeTask(const QVariantMap &row, const QJsonObject &request, bool inFlight, bool claimRetry = false);
 void reportHistoryError(const QString &error);
 bool enqueue(QJsonObject request, QString title, int existing = -1, const QString &jobId = {},
              const QStringList &scanSources = {}, const QString &batchParentId = {});
 QString submitGraphJob(const QVariantMap &workflow, const QVariantList &inputs, const QString &output, const QString &jobId,
                        const QString &title = {}, const QStringList &idleNodes = {});
 QString flowOutputRoot(const QString &taskId, QString *state = nullptr) const;
 void update(int index, QVariantMap values, const QJsonObject *request = nullptr, bool inFlight = false);
 void setStatus(QString);
 void startNext();
 void finalize(WorkerSlot &slot, int code, QProcess::ExitStatus status);
 void configure(QProcess&, const QVariantMap *overrides = nullptr);
 void loadHistory();
};
