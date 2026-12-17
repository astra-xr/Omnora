#include "controller.h"
#include "clipboardtext.h"

#include <QClipboard>
#include <QDir>
#include <QGuiApplication>
#include <QImage>
#include <QMimeData>
#include <QTemporaryDir>
#include <QTemporaryFile>

QString Controller::copyText(const QString &text)
{
    return ClipboardText::write(QGuiApplication::clipboard(), text);
}

QVariantMap Controller::pasteClipboardInput() const
{
    // Only the explicit paste action calls this. Do not inspect the clipboard
    // at startup, on change, or while refreshing any UI.
    const auto *clipboard = QGuiApplication::clipboard();
    const auto *content = clipboard ? clipboard->mimeData(QClipboard::Clipboard) : nullptr;
    const auto error = [](const QString &message) -> QVariantMap { return {{"error", message}}; };
    if (!content)
        return error(QStringLiteral("剪贴板没有可粘贴的图片或纯文本"));

    QImage image;
    QByteArray text;
    if (content->hasImage()) {
        image = qvariant_cast<QImage>(content->imageData());
        if (image.isNull())
            return error(QStringLiteral("无法读取剪贴板图片"));
        if (qint64(image.width()) * image.height() > 16'000'000)
            return error(QStringLiteral("剪贴板图片超过 1600 万像素，请先保存为文件再导入"));
    } else if (content->hasText() && !content->hasUrls()) {
        const auto raw = content->text();
        if (raw.trimmed().isEmpty())
            return error(QStringLiteral("剪贴板没有可粘贴的图片或纯文本"));
        constexpr qsizetype maxTextBytes = 4 * 1024 * 1024;
        if (raw.size() > maxTextBytes)
            return error(QStringLiteral("剪贴板文本超过 4 MiB，请先保存为文件再导入"));
        text = raw.toUtf8();
        if (text.size() > maxTextBytes)
            return error(QStringLiteral("剪贴板文本超过 4 MiB，请先保存为文件再导入"));
    } else {
        return error(QStringLiteral("只支持粘贴图片或纯文本；文件请拖入或使用文件选择器"));
    }

    // A private temporary directory retains copies while tasks can use them,
    // including when the user removes a file from the current input list.
    static QTemporaryDir copies(QDir::temp().filePath(QStringLiteral("omnora-clipboard-XXXXXX")));
    static qint64 sessionBytes = 0;
    static int sessionFiles = 0;
    if (!copies.isValid())
        return error(QStringLiteral("无法创建剪贴板临时目录"));
    constexpr qint64 maxTotalBytes = 192 * 1024 * 1024;
    if (sessionFiles >= 64 || sessionBytes >= maxTotalBytes)
        return error(QStringLiteral("本次会话的剪贴板临时副本已达上限，请在任务结束后重启万象"));
    const auto pattern = image.isNull() ? QStringLiteral("clipboard-XXXXXX.txt")
                                        : QStringLiteral("clipboard-XXXXXX.png");
    QTemporaryFile copy(QDir(copies.path()).filePath(pattern));
    if (!copy.open() || (image.isNull() ? copy.write(text) != text.size() : !image.save(&copy, "PNG"))
        || !copy.flush())
        return error(QStringLiteral("无法保存剪贴板临时副本"));
    const qint64 size = copy.size();
    if (size > maxTotalBytes - sessionBytes)
        return error(QStringLiteral("本次会话的剪贴板临时副本已达上限，请在任务结束后重启万象"));
    ++sessionFiles;
    sessionBytes += size;
    copy.setAutoRemove(false);
    return {{"path", copy.fileName()}};
}
