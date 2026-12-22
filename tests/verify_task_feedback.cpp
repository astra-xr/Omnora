#include "taskfeedback.h"
#include <QCoreApplication>
#include <QDebug>
int main(int argc,char **argv) {
    QCoreApplication app(argc,argv);
    using namespace TaskFeedback;
    QVariantMap row{{"state","失败"},{"errorCode","invalid_argument"},{"errorType","ValueError"},
        {"message","页码超出范围：1–1。test SECRET /home/u/a.pdf token=hiddenValue https://example.com/token"}};
    QJsonObject request{{"params",QJsonObject{{"password","test SECRET"}}},{"inputs",QJsonArray{"/home/u/a.pdf"}}};
    attach(row,request);
    const auto feedback=row["feedback"].toMap();
    const auto copied=feedback["copyText"].toString();
    if (!copied.contains("页码超出范围") || !copied.contains("ValueError") || !copied.contains("1–1") ||
        copied.contains("SECRET") || copied.contains("/home/") || copied.contains("hiddenValue") ||
        copied.contains("example.com") || feedback["reason"]!=row["message"]) return 1;
    if (!make("not-registered-private","失败","secret-type")["detail"].toString().endsWith("unknown_error")) return 2;
    if (!make("invalid_pdf","无法读取 PDF")["suggestion"].toString().contains("阅读器")) return 3;
    const auto named=make("batch_partial","第 2 项（Confidential Account.xlsx）：余额或含有 private-123");
    if (named["copyText"].toString().contains("Account") || named["copyText"].toString().contains("private-123") ||
        !named["reason"].toString().contains("Account")) return 5;
    if (!isIssue("部分成功") || isIssue("完成")) return 4;
    qInfo("Specific reason, actionable correction, unknown code/type safety, equality, no raw sensitive diagnostics.");
    return 0;
}
