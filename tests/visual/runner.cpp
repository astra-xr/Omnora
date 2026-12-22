#include <QtQuickTest/quicktest.h>
#include <QInputMethodEvent>
#include <QQmlContext>
#include <QQmlEngine>
#include "LabOptics.h"
class Setup : public QObject {
    Q_OBJECT
public:
    // Inject a real Qt preedit/commit without assuming an installed OS IME.
    Q_INVOKABLE bool inputMethod(QObject *field, const QString &preedit, const QString &commit) {
        if (!field || !field->property("inputMethodComposing").isValid()) return false;
        QInputMethodEvent event(preedit, {});
        if (!commit.isEmpty()) event.setCommitString(commit);
        QCoreApplication::sendEvent(field, &event);
        return field->property("inputMethodComposing").toBool() == !preedit.isEmpty();
    }
public slots:
    void applicationAvailable() { registerLabOptics(); }
    void qmlEngineAvailable(QQmlEngine *engine) {
        engine->rootContext()->setContextProperty("nativeTextInputProbe", this);
    }
};
QUICK_TEST_MAIN_WITH_SETUP(visualsandbox, Setup)
#include "runner.moc"
