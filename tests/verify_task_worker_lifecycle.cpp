#include "taskworkerlifecycle.h"
#include "workerprotocol.h"
#include <QDir>
#include <QFileInfo>
#include <QJsonDocument>
#include <QTemporaryDir>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

int main()
{
    using namespace TaskWorkerLifecycle;
    QTemporaryDir temp;
    CHECK(temp.isValid());
    const auto args = arguments();
    CHECK(args == (QStringList{"-B", "-m", "formabox", "run", "--request", "-"}));
    CHECK(cancelGraceMs == 5000 && progressIntervalMs == 50);
    QJsonObject request{{"_presetUsageKey", "ui-only"}, {"tool", "pdf.decrypt"},
        {"params", QJsonObject{{"password", "fixture-only"}}},
        {"workflow_approval", QJsonObject{{"node", "review"}, {"token", "fixture-token"}}}};
    addWireFields(request, temp.path());
    const auto wire = QJsonDocument::fromJson(encodeRequest(request)).object();
    CHECK(!wire.contains("_presetUsageKey") && request.contains("_presetUsageKey"));
    CHECK(wire.value("cancel") == temp.filePath("cancel") &&
          wire.value(WorkerProtocol::versionField).toInt() == WorkerProtocol::version);
    CHECK(!args.join(' ').contains("fixture") && wire.value("params").toObject().value("password") == "fixture-only");
    CHECK(wire.contains("workflow_approval"));
    removeTransientFields(request);
    CHECK(!request.contains("cancel") && !request.contains("workflow_approval") && request.contains("_presetUsageKey"));

    const auto cancel = Intent::Cancel, pause = Intent::PauseBatch;
    CHECK(canSignal(cancel, "file.hash", true, false, false));
    CHECK(!canSignal(cancel, "file.hash", false, false, false));
    CHECK(!canSignal(cancel, "file.hash", true, true, false));
    CHECK(!canSignal(cancel, "file.hash", true, false, true));
    CHECK(!canSignal(pause, "file.hash", true, false, false));
    CHECK(canSignal(pause, "folder.batch", true, false, false));
    CHECK(!canSignal(pause, "folder.batch", true, false, true));
    CHECK(!writeMarker(cancel, temp.filePath("absent")).isEmpty());
    CHECK(!QFileInfo::exists(temp.filePath("absent")));
    CHECK(writeMarker(pause, temp.path()).isEmpty() && QFileInfo::exists(temp.filePath("cancel.pause")));
    CHECK(!QFileInfo::exists(temp.filePath("cancel")));
    CHECK(writeMarker(cancel, temp.path()).isEmpty() && QFileInfo::exists(temp.filePath("cancel")));
    CHECK(QFileInfo::exists(temp.filePath("cancel.pause")));
}
