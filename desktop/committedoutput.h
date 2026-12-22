#pragma once

#include <QVariant>

namespace CommittedOutput {
struct Receipt {
    QString path;
    QString directory;
    QVariantList files;
    QVariantMap batch;

    explicit operator bool() const { return !path.isEmpty(); }
    QVariantMap recoveredState() const;
    bool matches(const QVariantMap &result) const;
};

Receipt read(const QVariantMap &task);
void acknowledge(const QVariantMap &task);
}
