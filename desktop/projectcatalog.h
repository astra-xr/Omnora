#pragma once

#include <QString>
#include <QLockFile>
#include <QStringList>
#include <QVariant>
#include <functional>
#include <memory>
#include <optional>

class ProjectCatalog final {
public:
    explicit ProjectCatalog(const QString &directory);
    QString read(QVariantList &projects) const;
    QString save(QString &id, const QString &name, const QVariantList &inputs, QVariantList &projects) const;
    QString relocateInput(const QString &id, const QString &previous, QString &replacement, QVariantList &projects) const;
    QString remove(const QString &id, QVariantList &projects) const;
    QString indexPath(const QString &id) const;
    std::unique_ptr<QLockFile> lockIndex(const QString &id) const;
    QString setIndexEnabled(const QString &id, bool enabled, QVariantList &projects) const;
    QString record(const QVariantMap &task, const std::optional<QStringList> &submittedInputs,
                   QVariantList &projects) const;
    QVariantMap taskTrace(const QString &id, const QString &taskId, const QVariantMap &latestTask) const;
    QVariantMap libraryView() const;
    QVariantMap createLibrary(const QString &name) const;
    QString removeLibrary(const QString &id) const;
    QString addLibraryMembers(const QString &id, const QStringList &paths, const QString &projectId, const QString &taskId) const;
    QString addLibraryTaskResults(const QString &id, const QStringList &paths, const QVariantMap &task) const;
    QVariantMap previewLibraryImport(const QString &id, const QStringList &paths, const QVariantMap &task) const;
    QString confirmLibraryImport(const QString &id, const QVariantList &selection, const QVariantMap &task) const;
    QString removeLibraryMember(const QString &id, const QString &asset) const;
    QString libraryCatalogRevision() const;
    QString removeReviewedLibraryMember(const QString &id, const QString &asset, const QString &path,
                                        const QStringList &tags, const QString &revision) const;
    QVariantMap libraryReferenceIssues(const QString &id) const;
    QString relinkLibraryReference(const QString &id, const QString &asset, const QString &previous,
                                   QString replacement, QVariantList &projects) const;
    QVariantMap previewLibraryRelocation(const QString &id, QString oldRoot, QString newRoot) const;
    QString relocateLibraryReferences(const QString &id, QString oldRoot, QString newRoot,
                                      const QVariantMap &selection, QVariantList &projects) const;
    QString removeCheckedLibraryMembers(const QString &id, const QVariantMap &paths) const;
    QString changeMemberTag(const QString &id, const QString &asset, const QString &label, bool add) const {
        return changeMemberTags(id, {asset}, label, add);
    }
    QString changeMemberTags(const QString &id, const QStringList &assets, const QString &label, bool add) const;
    QString rememberLibraryWorkflow(const QString &id, const QString &path, const QString &previewedText = {}) const;
    QString relocateLibraryWorkflow(const QString &id, const QString &oldPath, const QString &newPath) const;
    QString setLibraryWorkflowLabel(const QString &id, const QString &path, const QString &label) const;
    QString forgetLibraryWorkflow(const QString &id, const QString &path) const;
    QVariantMap libraryWorkflow(const QString &id, const QString &path) const;
    static QVariantMap readLocalWorkflow(const QString &path);
    QVariantMap saveLibraryQuery(const QString &id, const QString &name, const QVariantMap &filter, const QVariantMap &fields) const;
    QString removeLibraryQuery(const QString &id, const QString &queryId) const;
    QVariantMap savedLibraryQueryScope(const QString &id, const QString &queryId) const;
    static QString normalizeFileQuery(const QVariantMap &fields, QVariantMap &normalized);
    static QVariantList filterMembers(const QVariantList &members, const QVariantMap &filter);
    QVariantMap libraryInputs(const QString &id, const QString &asset = {}, const QVariantMap &filter = {},
                              const std::optional<QStringList> &shown = std::nullopt) const;
    QVariantMap selectedLibraryInputs(const QString &id, const QVariantMap &filter, const QStringList &shown,
                                     const QVariantMap &selection) const;
    QVariantMap libraryInputReceipt(const QString &id, const QVariantMap &filter, const QStringList &shown,
                                    const QVariantMap &selection) const;
    QVariantMap librarySearchScope(const QString &id, const QVariantMap &filter, const QStringList &shown) const;
    QString libraryIndexPath(const QString &id) const;
    std::unique_ptr<QLockFile> lockLibraryIndex(const QString &id) const;
    QString configureLibraryIndex(const QString &id, bool enabled, bool clear) const;

private:
    QString addLibraryReferences(const QString &id, const QStringList &paths, const QString &projectId,
                                 const QString &taskId, const QVariantMap &task = {}) const;
    std::unique_ptr<QLockFile> lockCache(const QString &path) const;
    QVariantMap resolveLibraryInputs(const QString &id, const QString &asset, const QVariantMap &filter,
                                     const std::optional<QStringList> &shown, bool skipUnavailable,
                                     const QVariantMap *selection = nullptr, bool localOnly = false,
                                     QStringList *inputStamps = nullptr) const;
    struct State {
        QVariantList projects, libraries;
        QVariantMap assets;
    };
    static QVariantMap stageLibraryImport(State &state, const QString &id, const QStringList &paths,
                                          const QString &projectId, const QString &taskId,
                                          const QVariantMap &task, bool review);
    static QString relocateInput(State &state, const QString &id, const QString &previous, const QString &replacement,
                                 bool apply = true);
    static QString relinkLibraryAsset(State &state, const QString &asset, const QString &replacement, bool apply);
    static QVariantMap relocationCandidate(State &state, const QString &asset, const QString &oldRoot,
                                           const QString &newRoot);
    struct MemberReview { QString path; QStringList tags; QString revision; };
    QString removeLibraryReferences(const QString &id, const QStringList &assets, const QVariantMap &checked = {},
                                    const std::optional<MemberReview> &reviewedMember = std::nullopt) const;
    QString readState(State &state) const;
    QString edit(const std::function<QString(State &)> &change, QVariantList *projects = nullptr) const;
    QString update(QVariantList &projects, const std::function<QString(QVariantList &)> &change) const;
    const QString m_directory;
};
