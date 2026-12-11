#include "taskreplydecoder.h"
#include "workerprotocol.h"
#include <QList>
#include <QPair>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

int main()
{
    using WorkerProtocol::TaskReplyDecoder;
    QList<QPair<double, QString>> events;
    const auto save = [&](double fraction, const QString &message) { events.append({fraction, message}); };
    TaskReplyDecoder split;
    const auto caption = QStringLiteral("处理中文");
    const QByteArray progress = R"({"protocol_version":1,"event":"progress","current":1,"total":2,"message":")" +
                                 caption.toUtf8() + "\"}\r\n";
    for (const auto byte : progress.left(progress.size() - 1))
        split.read(QByteArray(1, byte), false, false, save);
    CHECK(events.isEmpty() && split.error().isEmpty());
    split.read("\n", false, false, save);
    split.read(
        "{\"event\":\"progress\",\"current\":-1,\"total\":2}\n"
        "{\"event\":\"progress\",\"current\":3,\"total\":2}\n"
        "{\"event\":\"progress\"}\n"
        "{\"event\":\"result\"}", false, false, save);
    CHECK(split.outcome().isEmpty() && split.error().isEmpty() && events.size() == 4);
    CHECK(events[0].first == 0.5 && events[0].second == caption &&
          events[1].first == 0.0 && events[2].first == 0.99 && events[3].first == -1.0);
    split.read({}, true, false, save); // EOF without final newline.
    CHECK(split.outcome().value("event") == "result" && split.error().isEmpty());
    split.read("\r\n \t\n", false, false, save);
    CHECK(split.error().isEmpty());
    split.read("{\"event\":\"progress\"}\n", false, false, save);
    CHECK(!split.error().isEmpty() && events.size() == 4);

    const auto decode = [&](const char *line, bool workflow = false) {
        TaskReplyDecoder decoder;
        decoder.read(QByteArray(line), true, workflow, save);
        return decoder;
    };
    for (const auto *line : {"{\"event\":\"error\"}", "{\"event\":\"cancelled\"}",
                             "{\"event\":\"cancelled\",\"protocol_version\":1,\"error_code\":\"cancelled\"}"})
        CHECK(decode(line).error().isEmpty() && !decode(line).outcome().isEmpty());
    CHECK(!decode("{\"event\":\"error\",\"protocol_version\":1}").error().isEmpty());
    CHECK(!decode("{\"event\":\"cancelled\",\"protocol_version\":1,\"error_code\":\"\"}").error().isEmpty());
    const auto versionError = QStringLiteral("工作进程协议版本不兼容");
    CHECK(decode("{\"event\":\"result\",\"protocol_version\":2}").error() == versionError);
    CHECK(decode("{\"event\":\"result\",\"protocol_version\":true}").error() == versionError);
    CHECK(decode("{\"event\":\"result\",\"protocol_version\":\"1\"}").error() == versionError);
    CHECK(decode("{\"event\":\"approval_required\"}", true).error().isEmpty());
    CHECK(!decode("{\"event\":\"approval_required\"}").error().isEmpty());
    CHECK(!decode("{\"event\":\"unknown\"}").error().isEmpty());
    CHECK(!decode("{").error().isEmpty() && !decode("[]").error().isEmpty());
    CHECK(decode("\t\r\n").error().isEmpty() && decode("").outcome().isEmpty());
    CHECK(!decode("{\"event\":\"result\"}\n{\"event\":\"result\"}").error().isEmpty());

    const auto limitError = QStringLiteral("工作进程消息超过 16 MiB");
    // A bounded whitespace line is a benign way to test physical byte counts.
    const QByteArray exact(WorkerProtocol::replyLimit, ' ');
    TaskReplyDecoder bounded;
    bounded.read(exact, false, false, save);
    CHECK(bounded.error().isEmpty());
    bounded.read("\n{\"event\":\"result\"}\n", false, false, save);
    CHECK(bounded.error().isEmpty() && bounded.outcome().value("event") == "result");
    TaskReplyDecoder over;
    over.read(exact, false, false, save);
    over.read(" ", true, false, save);
    CHECK(over.error() == limitError && over.outcome().isEmpty());
    over = {};
    over.read("{\"event\":\"result\"}\n", true, false, save);
    CHECK(over.error().isEmpty() && over.outcome().value("event") == "result");
    std::puts("Worker replies: fragmented UTF-8, EOF, protocol version, terminal ordering and byte caps passed.");
}
