#pragma once

#include "desktopselftest.h"
#include <QJSValue>

namespace SelfTest {
// Shared test helpers; not used by the application outside of self-tests.
bool invokeQml(QJSValue object, const char *method, const QJSValueList &arguments = {});
bool runTask(Controller &controller, const std::function<bool()> &start, int timeout = 8000);
bool verifyRenameRecheck(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyTaskDrafts(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                      const std::function<bool(const QString &)> &capture);
bool verifyDocumentViewer(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                          const std::function<bool(const QString &)> &capture);
bool verifyInputAssistance(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                           const std::function<bool(const QString &)> &capture);
bool verifyResultReading(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                         const std::function<bool(const QString &)> &capture);
bool verifyLibrarySuite(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
} // namespace SelfTest
