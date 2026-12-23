#pragma once
#include <QDir>
#include <QFileInfo>
#include <QTemporaryDir>
#include <QThread>
#include <QThreadPool>
#include <memory>

// A browser helper may release its files just after Windows closes the worker job.
// Retain ownership of this one QTemporaryDir across retries, never scan the system temp tree.
inline void releaseMediaScratch(std::unique_ptr<QTemporaryDir> scratch)
{
    if (!scratch || !scratch->isValid()) return;
    QThreadPool::globalInstance()->start([dir = std::move(scratch)] {
        const QString path = dir->path();
        for (int i = 0; i < 10; ++i) {
            const QFileInfo info(path);
            if (info.isSymLink() || info.isJunction()) {
                dir->setAutoRemove(false);
                return;
            }
            if (!info.exists() || QDir(path).removeRecursively()) {
                dir->setAutoRemove(false);
                return;
            }
            QThread::msleep(250);
        }
    });
}
