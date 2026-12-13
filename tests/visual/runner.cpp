#include <QtQuickTest/quicktest.h>
#include "LabOptics.h"
class Setup : public QObject {
    Q_OBJECT
public slots:
    void applicationAvailable() { registerLabOptics(); }
};
QUICK_TEST_MAIN_WITH_SETUP(visualsandbox, Setup)
#include "runner.moc"
