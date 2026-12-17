#pragma once

#include <QClipboard>
#include <QMimeData>
#include <QPointer>

// An empty string means this particular write was accepted by Qt. This is
// not proof that another application can paste; the opt-in process test is.
namespace ClipboardText {
inline QString check(const QPointer<QMimeData> &submitted, const QMimeData *current, const QString &text)
{
    // A failed OleSetClipboard can destroy the submitted object immediately.
    // Never fetch text from somebody else's MIME provider, even if it might
    // contain the same excerpt left behind by an earlier successful copy.
    if (!submitted)
        return QStringLiteral("未能确认剪贴板写入。请在已解锁的桌面稍后重试。");
    if (current != submitted.data())
        return QStringLiteral("剪贴板已变更或暂时不可用，请重新复制。");
    if (current->text() != text)
        return QStringLiteral("剪贴板文字校验失败，请重新复制。");
    return {};
}

inline QString write(QClipboard *clipboard, const QString &text)
{
    if (text.size() > 500'000)
        return QStringLiteral("文字过长，请选取较短的内容后再复制。");
    if (text.isEmpty() || text.contains(QChar::Null))
        return QStringLiteral("文字为空或含有不能完整复制的空字符。");
    if (!clipboard)
        return QStringLiteral("当前会话无法使用剪贴板，请在已解锁的桌面重试。");
    QPointer<QMimeData> submitted = new QMimeData;
    submitted->setText(text);
    clipboard->setMimeData(submitted.data(), QClipboard::Clipboard); // ownership transferred
    return check(submitted, submitted ? clipboard->mimeData(QClipboard::Clipboard) : nullptr, text);
}
} // namespace ClipboardText
