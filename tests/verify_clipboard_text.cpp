#include "clipboardtext.h"
#include "selftestclipboard.h"

#include <QCoreApplication>
#include <QEventLoop>
#include <QGuiApplication>
#include <QProcess>
#include <QTimer>
#include <QUuid>

static int isolatedChecks()
{
    // These checks must never read or replace the developer's clipboard.
    const auto sample = QStringLiteral("阅读样本\n\n第 14 页");
    if (ClipboardText::write(nullptr, sample).isEmpty() ||
        ClipboardText::write(nullptr, QString(500'001, u'x')) == ClipboardText::write(nullptr, sample) ||
        ClipboardText::write(nullptr, QStringLiteral("a\0b")) == ClipboardText::write(nullptr, sample))
        return 1;
    // The synthetic MIME object stands in for a foreign image/file list. A
    // normal interactive self-test must not even enter the backend callback.
    QMimeData foreign;
    const auto marker = QByteArray::fromHex("00ff8081");
    foreign.setData("application/x-omnora-test-only", marker);
    int visits = 0;
    const auto replacingProbe = [&] { ++visits; foreign.clear(); return false; };
    for (const auto platform : {u"windows", u"xcb", u"wayland", u"cocoa", u"minimal"})
        for (const auto value : {"", "0", "yes", "01", "1 "})
            if (!SelfTest::ExcerptClipboard::whenAllowed(platform, value, "policy", replacingProbe))
                return 5;
    if (visits != 0 || foreign.data("application/x-omnora-test-only") != marker) return 6;
    if (SelfTest::ExcerptClipboard::whenAllowed(u"windows", "1", "explicit", replacingProbe) ||
        visits != 1 || !foreign.formats().isEmpty()) return 7;
    if (!SelfTest::ExcerptClipboard::whenAllowed(u"offscreen", "", "virtual", [&] { ++visits; return true; })
        || visits != 2) return 8;

    QMimeData submitted, other;
    submitted.setText(sample);
    other.setText(sample);
    if (!ClipboardText::check(&submitted, &submitted, sample).isEmpty())
        return 2;
    if (ClipboardText::check(&submitted, &other, sample).isEmpty() ||
        ClipboardText::check(&submitted, nullptr, sample).isEmpty() ||
        ClipboardText::check(&submitted, &submitted, sample + u'!').isEmpty())
        return 3;
    QPointer<QMimeData> lost;
    {
        QMimeData rejected;
        lost = &rejected;
    }
    return ClipboardText::check(lost, &other, sample).isEmpty() ? 4 : 0;
}

int main(int argc, char **argv)
{
    if (argc == 1) {
        QCoreApplication app(argc, argv);
        return isolatedChecks();
    }
    // --system is explicitly opt-in: it replaces the clipboard with a fresh
    // non-sensitive sample. A second process verifies OS transfer, not Qt's
    // in-process copy. Keep the first event loop running for delayed rendering.
    QGuiApplication app(argc, argv);
    const auto platform = app.platformName();
    if (platform == "offscreen" || platform == "minimal") {
        qWarning("System clipboard not tested: use an interactive desktop.");
        return 10;
    }
    const auto args = app.arguments();
    const bool child = args.size() == 3 && args[1] == "--readback";
    if (!child && !(args.size() == 2 && args[1] == "--system"))
        return 11;
    const auto nonce = child ? QUuid(args[2]) : QUuid::createUuid();
    if (nonce.isNull())
        return 12;
    const auto sample = nonce.toString() + QStringLiteral("\n\n来源：阅读 样本.pdf，第 14 页");
    auto *clipboard = app.clipboard();
    if (child)
        return clipboard && clipboard->text() == sample ? 0 : 13;
    if (!ClipboardText::write(clipboard, sample).isEmpty()) {
        qWarning("System clipboard write not confirmed.");
        return 14;
    }
    QProcess probe;
    QEventLoop loop;
    QObject::connect(&probe, &QProcess::finished, &loop, &QEventLoop::quit);
    QObject::connect(&probe, &QProcess::errorOccurred, &loop, &QEventLoop::quit);
    QTimer::singleShot(8'000, &loop, &QEventLoop::quit);
    probe.start(app.applicationFilePath(), {QStringLiteral("--readback"), nonce.toString()});
    if (probe.state() != QProcess::NotRunning)
        loop.exec();
    if (probe.state() != QProcess::NotRunning || probe.error() == QProcess::FailedToStart ||
        probe.exitStatus() != QProcess::NormalExit || probe.exitCode() != 0) {
        qWarning("System clipboard cross-process readback failed.");
        return 15;
    }
    qInfo("System clipboard cross-process readback passed.");
    return 0;
}
