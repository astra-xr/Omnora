#include "taskstore.h"
#include "batchfeedback.h"
#include <QCoreApplication>
#include <QSqlQuery>
#include <QTemporaryDir>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

static int verifyBatchRetry()
{
    QTemporaryDir dir;
    CHECK(dir.isValid());
    TaskStore owner(dir.path()), peer(dir.path()), stale(dir.path());
    const auto parent = TaskStore::newId(), childId = TaskStore::newId();
    const QJsonObject error{{"index",1},{"name","b.json"},{"code","invalid_argument"},{"message","JSON 语法错误：第 1 行，第 2 列"}};
    const QJsonObject batch{{"total",3},{"succeeded",2},{"failed",1},{"failures",QJsonArray{error}}};
    const QJsonObject req{{"independent_batch",true},{"tool","data.json"},{"output",dir.path()},
        {"inputs",QJsonArray{"a.json","b.json","c.json"}},{"params",QJsonObject{{"compact",true}}},{"output_commit_id",parent}};
    QVariantMap view{{"taskId",parent},{"state","等待"},{"projectId","P"},{"title","JSON"}};
    CHECK(owner.save({view,req},true));
    BatchFeedback::apply(view,batch.toVariantMap());
    view["canRetry"]=true;
    view["outputs"]=QVariantList{QVariantMap{{"path","first.json"}},QVariantMap{{"path","third.json"}}};
    CHECK(owner.save({view,req},false));
    CHECK(stale.load().size()==1 && peer.load().size()==1);
    auto subset=BatchFeedback::retry(req,view);
    CHECK(subset.value("inputs").toArray()==QJsonArray{"b.json"} && !subset.contains("independent_batch"));
    CHECK(subset.value("params")==req.value("params"));
    subset["output_commit_id"]=childId;
    TaskStore::Record next{{{"taskId",childId},{"projectId","P"},{"state","等待"},{"batchSourceId",parent}},subset};
    auto wrong=next;
    wrong.request["inputs"]=QJsonArray{"a.json"};
    CHECK(!peer.claimFailedBatch(parent,wrong)); // aborted claim restores owner's eligibility
    // A child insert may fail after claim/release of the original (writer
    // conflict). The transaction must leave the original retryable.
    const auto occupiedId=TaskStore::newId();
    auto occupied=next;
    occupied.view["taskId"]=occupiedId;
    occupied.request["output_commit_id"]=occupiedId;
    CHECK(owner.save(occupied,true));
    CHECK(!peer.claimFailedBatch(parent,occupied));
    const auto rolledBack=stale.load();
    CHECK(rolledBack.size()==1 && rolledBack.first().request==req && !rolledBack.first().view.contains("batchRetriedAs"));
    CHECK(rolledBack.first().view.value("outputs").toList().size()==2);
    CHECK(peer.claimFailedBatch(parent,next));
    CHECK(!peer.claimFailedBatch(parent,next) && !stale.claimFailedBatch(parent,next));
    auto children=peer.events(childId);
    CHECK(children.size()==1);
    auto history=stale.load();
    CHECK(history.size()==1 && history[0].view.value("batchRetriedAs")==childId && history[0].request.isEmpty());
    CHECK(history[0].view.value("outputs").toList().size()==2 && history[0].view.value("batch")==view.value("batch"));
    CHECK(history[0].view.value("state")==QStringLiteral("部分成功") && stale.events(parent).size()==2);
    auto malformed=batch;
    malformed["failed"]=2;
    CHECK(BatchFeedback::checked(malformed).isEmpty());
    malformed=batch; auto dup=error; dup["index"]=99; malformed["failures"]=QJsonArray{dup};
    CHECK(BatchFeedback::checked(malformed).isEmpty());
    malformed=batch; malformed["failures"]=QJsonArray{QJsonObject{{"index",1},{"name","../b.json"},{"code","x"},{"message","why"}}};
    CHECK(BatchFeedback::checked(malformed).isEmpty());
    return 0;
}

static int verifyRecreatedScheduledId()
{
    QTemporaryDir dir;
    CHECK(dir.isValid());
    TaskStore agent(dir.path()), oldWindow(dir.path()), fresh(dir.path());
    const auto id = TaskStore::newId(); // a persisted scheduler delivery can replay the same ID
    TaskStore::Record failure{{{"taskId", id}, {"state", "失败"}, {"canRetry", true}}, {{"tool", "file.split"}}};
    TaskStore::Record queued = failure;
    queued.view["state"] = "等待";
    CHECK(agent.save(queued, true) && agent.save(failure, false));
    const auto visible = oldWindow.load();
    CHECK(visible.size() == 1 && agent.isCurrentFailure(id) && oldWindow.isCurrentFailure(id));
    const auto first = agent.recentLogEvents(1, true, id);
    CHECK(first && first->size() == 1 && agent.clearHistory());
    CHECK(agent.save(queued, true) && agent.save(failure, false)); // identical snapshot, reused ID and event rowids
    const auto second = agent.recentLogEvents(1, true, id);
    CHECK(second && second->size() == 1 &&
          second->first().toMap().value("sequence") == first->first().toMap().value("sequence"));
    CHECK(!oldWindow.isCurrentFailure(id) && agent.isCurrentFailure(id));
    CHECK(!oldWindow.claimRetry(queued) && agent.events(id).size() == 2);
    const auto current = fresh.load();
    CHECK(current.size() == 1 && current.first().view == visible.first().view && fresh.claimRetry(queued));
    return 0;
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    CHECK(verifyRecreatedScheduledId() == 0);
    CHECK(verifyBatchRetry() == 0);
    QTemporaryDir dir;
    CHECK(dir.isValid());
    TaskStore origin(dir.path()), shown(dir.path()), peer(dir.path()), unseen(dir.path());
    CHECK(origin.available() && shown.available() && peer.available() && unseen.available());

    const auto id = TaskStore::newId();
    const TaskStore::Record failed{{{"taskId", id}, {"state", "失败"}, {"canRetry", true},
                                    {"errorCode", "file_not_found"}}, {{"tool", "file.split"}}};
    const TaskStore::Record queue{{{"taskId", id}, {"state", "等待"}}, failed.request};
    CHECK(origin.save(queue, true) && origin.save(failed, false));
    CHECK(shown.load().size() == 1 && peer.load().size() == 1);
    CHECK(origin.isCurrentFailure(id) && shown.isCurrentFailure(id) && !unseen.isCurrentFailure(id));
    const auto first = shown.events(id);
    CHECK(first.size() == 2 && first.first().toMap().value("timestamp").toLongLong() == shown.latestEventTime(id));
    CHECK(shown.latestEventTime(TaskStore::newId()) == 0 && shown.latestEventTime({}) == 0);
    CHECK(!unseen.claimRetry(queue)); // Possessing the same ID alone is insufficient.
    CHECK(!peer.save(queue, true)); // Normal upsert cannot acquire another released task.
    CHECK(shown.isCurrentFailure(id) && shown.events(id) == first); // review is a read, not a claim
    CHECK(peer.claimRetry(queue));
    CHECK(!peer.isCurrentFailure(id) && !shown.isCurrentFailure(id) && !origin.isCurrentFailure(id));
    CHECK(!peer.claimRetry(queue) && !shown.claimRetry(queue));
    CHECK(peer.save(failed, false));
    CHECK(peer.isCurrentFailure(id) && !shown.isCurrentFailure(id) && !origin.isCurrentFailure(id));
    const auto second = peer.events(id);
    CHECK(second.size() == 4 && second.first().toMap().value("attempt").toInt() == 2);
    CHECK(!shown.claimRetry(queue) && shown.events(id) == second); // identical state, newer attempt
    CHECK(!origin.claimRetry(queue));
    CHECK(shown.load().size() == 1); // intentional fresh observation
    CHECK(shown.claimRetry(queue) && shown.save(failed, false));
    CHECK(shown.events(id).first().toMap().value("attempt").toInt() == 3);
    CHECK(shown.isCurrentFailure(id));
    CHECK(peer.clearHistory() && !shown.isCurrentFailure(id) && !shown.claimRetry(queue));
    CHECK(!shown.contains(id) && shown.events(id).isEmpty() && shown.latestEventTime(id) == 0);

    // Refusing a stale row must not consume the cursor for a different task.
    const auto secondId = TaskStore::newId();
    auto released = failed;
    released.view["taskId"] = secondId;
    auto waiting = queue;
    waiting.view["taskId"] = secondId;
    CHECK(origin.save(released, false) && shown.load().size() == 1);
    const auto beforeFault = shown.events(secondId);
    const auto cn = TaskStore::newId();
    {
        auto db = QSqlDatabase::addDatabase("QSQLITE", cn);
        db.setDatabaseName(dir.filePath("tasks.sqlite"));
        CHECK(db.open());
        QSqlQuery q(db);
        CHECK(q.exec("CREATE TRIGGER reject_requeue BEFORE INSERT ON task_events "
                     "WHEN NEW.state='等待' BEGIN SELECT RAISE(ABORT,'fixture-requeue'); END"));
        CHECK(!shown.claimRetry(waiting) && shown.error().contains("fixture-requeue"));
        CHECK(shown.isCurrentFailure(secondId) && shown.events(secondId) == beforeFault && peer.load().size() == 1); // owner rolled back too
        CHECK(q.exec("DROP TRIGGER reject_requeue"));
        CHECK(shown.claimRetry(waiting) && !peer.claimRetry(waiting));
        db.close();
    }
    QSqlDatabase::removeDatabase(cn);

    // Same-session inline drafts have a deliberately empty persistent request.
    // They may be retried only by the window retaining the live draft in RAM.
    auto draft = failed;
    const auto draftId = TaskStore::newId();
    draft.view["taskId"] = draftId;
    draft.request = {};
    auto draftQueue = queue;
    draftQueue.view["taskId"] = draftId;
    draftQueue.request = {};
    CHECK(origin.save(draft, false));
    CHECK(!peer.load().isEmpty() && !peer.claimRetry(draftQueue));
    CHECK(origin.claimRetry(draftQueue));

    // Even a bad caller setting canRetry must not make a password-bearing task claimable.
    auto secret = failed;
    secret.view["taskId"] = TaskStore::newId();
    secret.request["params"] = QJsonObject{{"password", "ephemeral-fixture-data"}};
    CHECK(origin.save(secret, false));
    secret.view["state"] = "等待";
    CHECK(!origin.isCurrentFailure(secret.view.value("taskId").toString()) && !origin.claimRetry(secret));
    auto mask = failed;
    mask.view["taskId"] = TaskStore::newId();
    mask.request["params"] = QJsonObject{{"terms", "first-token | second-token"}};
    CHECK(TaskStore::hasPassword(mask.request));
    CHECK(!TaskStore::hasPassword(QJsonObject{{"terms", ""}}));
    const auto filtered = TaskStore::redactedView({{"message", "first-token and second-token"}}, mask.request);
    CHECK(!filtered.value("message").toString().contains("token"));
    CHECK(origin.save(mask, false));
    mask.view["state"] = "等待";
    CHECK(!origin.claimRetry(mask));

    const auto legacyId = TaskStore::newId();
    TaskStore::Record legacy{{{"taskId", legacyId}, {"state", "可继续"}, {"canRetry", true}}, {{"tool", "folder.batch"}}};
    CHECK(origin.migrate({legacy}) && !shown.load().isEmpty() && shown.latestEventTime(legacyId) == 0);
    legacy.view["state"] = "等待";
    CHECK(shown.claimRetry(legacy) && shown.latestEventTime(legacyId) > 0);
    std::puts("SQLite retry claim: two windows, newer identical failure, removed/active/double/unseen claims, "
              "rollback, inline drafts, password redaction and legacy resume passed");
}
