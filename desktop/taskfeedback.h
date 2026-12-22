#pragma once
// Canonical local presentation for a failed job, validation or trigger. Never
// copy arbitrary engine stderr, request JSON, paths, IDs or clipboard contents.
#include <QJsonArray>
#include <QJsonObject>
#include <QRegularExpression>
#include <QSet>
#include <QVariantMap>
#include <algorithm>

namespace TaskFeedback {
inline bool isIssue(const QString &state) {
    return state == QStringLiteral("失败") || state == QStringLiteral("部分成功") ||
           state == QStringLiteral("已中断") || state == QStringLiteral("已取消");
}
inline bool knownCode(const QString &code) {
    static const QSet<QString> codes{"invalid_argument","invalid_request","invalid_encoding","invalid_container",
        "invalid_image","invalid_pdf","pdf_encrypted","file_busy","file_not_found","file_conflict",
        "invalid_path","permission_denied","insufficient_space","io_error","missing_dependency","timeout",
        "engine_failed","unsupported_protocol","protocol_error","invalid_output","process_exit_failed",
        "process_crashed","process_start_failed","temp_directory_failed","cancel_timeout","cancelled",
        "approval_required","batch_paused","batch_partial","batch_failed","partial_failure","batch_partial_failure",
        "interrupted","task_failed","preflight_failed","trigger_failed","page_out_of_range","invalid_input"};
    return codes.contains(code);
}
inline QString hint(const QString &code, const QString &reason = {}) {
    if (reason.contains(QStringLiteral("页码")) && (reason.contains(QStringLiteral("范围")) || reason.contains(QStringLiteral("越界"))))
        return QStringLiteral("把页码改为这份 PDF 实际存在的页；例如只有 1 页时填写 1，然后重新执行。");
    if (code == "file_not_found") return QStringLiteral("找不到文件。检查文件是否移走、改名，或存储设备是否断开。");
    if (code == "file_busy" || code == "permission_denied") return QStringLiteral("访问受限。请确认输入可读、输出目录可写；关闭占用文件的程序后再试。");
    if (code == "file_conflict") return QStringLiteral("先核对已有结果，再选新名称或新的输出目录；不要覆盖原件。");
    if (code == "invalid_path") return QStringLiteral("重新选择本机上的输入文件与可写的输出目录。");
    if (code == "insufficient_space") return QStringLiteral("空间不足。检查输出盘和临时目录所在磁盘的可用空间。");
    if (code == "io_error" || code == "temp_directory_failed") return QStringLiteral("检查磁盘空间、设备连接和临时目录权限。");
    if (code == "missing_dependency" || code == "process_start_failed") return QStringLiteral("到设置的引擎页检查依赖是否可用，确认后再执行。");
    if (code == "invalid_pdf" || code == "invalid_container" || code == "invalid_image") return QStringLiteral("先用阅读器打开原件；若原件打不开，请重新获取或导出一份完整副本。");
    if (code == "pdf_encrypted") return QStringLiteral("请用有权使用的密码打开原件，或改用可正常打开的副本。");
    if (code == "invalid_encoding") return QStringLiteral("核对文件的实际编码，选择对应编码或使用以 UTF-8 保存的副本。");
    if (code == "invalid_argument" || code == "invalid_request" || code == "preflight_failed")
        return QStringLiteral("按提示检查对应参数、文件类型和数量，修改后再试。");
    if (code == "unsupported_protocol" || code == "protocol_error") return QStringLiteral("通信异常。检查应用和处理引擎版本是否匹配。");
    if (code == "timeout") return QStringLiteral("处理超时。检查资源占用，必要时分批处理。");
    if (code == "interrupted" || code == "cancel_timeout") return QStringLiteral("任务中断或取消超时。先检查输出，避免重复执行。");
    if (code == "cancelled") return QStringLiteral("任务已取消，不代表处理失败。");
    if (code == "approval_required") return QStringLiteral("请在任务列表核对待确认的文件，再决定是否继续。");
    if (code == "invalid_output") return QStringLiteral("结果未通过完整性检查，请保留原件，不要使用未经验证的输出。");
    if (code == "engine_failed" || code == "process_crashed" || code == "process_exit_failed") return QStringLiteral("检查引擎状态，并确认输入能在对应的阅读器或播放器中打开。");
    if (code.startsWith("batch_") || code == "partial_failure") return QStringLiteral("查看逐项原因，修正后仅重试失败项目。");
    if (code == "trigger_failed") return QStringLiteral("打开此规则，核对输入目录、输出目录和触发条件后再试。");
    return QStringLiteral("核对输入和参数。若问题重现，可复制下面的错误信息供排查。");
}
inline void secrets(const QJsonValue &value, QStringList &list, int depth = 0) {
    if (depth > 16) return;
    if (value.isArray()) { for (const auto &item : value.toArray()) secrets(item, list, depth + 1); return; }
    const auto obj = value.toObject();
    static const QSet<QString> keys{"password","token","authorization","secret","passphrase","apikey","api_key",
        "draft","cues","replacement","pattern","find","replace","watermark","output","source","path","directory","cancel"};
    for (auto i=obj.begin(); i!=obj.end(); ++i) {
        const auto k = i.key().toLower();
        if (keys.contains(k) && i.value().isString() && !i.value().toString().isEmpty()) list << i.value().toString();
        else if ((k=="inputs" || k=="files" || k=="paths") && i.value().isArray()) {
            for (const auto &p:i.value().toArray()) if (p.isString() && !p.toString().isEmpty()) list << p.toString();
        } else if (i.value().isObject() || i.value().isArray()) secrets(i.value(),list,depth+1);
    }
}
inline QString scrub(QString text, const QJsonObject &request={}) {
    text.truncate(12000);
    QStringList terms; secrets(request, terms);
    terms.removeDuplicates();
    std::sort(terms.begin(),terms.end(),[](const QString &a,const QString &b){return a.size()>b.size();});
    for(const auto &term:terms) text.replace(term,QStringLiteral("[已隐藏]"));
    static const QRegularExpression key(R"rx(\b(password|passphrase|api[_-]?key|token|secret|authorization)\s*[:=]\s*(?:"[^"]*"|'[^']*'|[^\s,;]+))rx",QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression bearer(R"(\bBearer\s+[a-z0-9_./+=:-]+)",QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression path(R"rx((?:https?|file)://[^\s，；）"'<>]+|(?<!\w)(?:[A-Za-z]:[\\/]|\\\\|/)[^\s，；）"'<>]*)rx",QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression controls(QStringLiteral("[\\x00-\\x08\\x0b-\\x1f\\x7f\\x{202a}-\\x{202e}\\x{2066}-\\x{2069}]"));
    return text.replace(key,QStringLiteral("\\1=[已隐藏]")).replace(bearer,QStringLiteral("Bearer [已隐藏]"))
        .replace(path,QStringLiteral("[路径已隐藏]")).replace(controls,QStringLiteral(" ")).trimmed().left(1000);
}
// Clipboard is an explicit share boundary. Derive it from safe facts instead
// of guessing that scrubbing arbitrary prose removed every possible basename,
// inline document fragment, username or parameter. Keep the full local reason
// visible; the clipboard still carries useful page/JSON/numeric bounds.
inline QString shareReason(const QString &code,const QString &reason) {
    static const QRegularExpression line(QStringLiteral("第\\s*(\\d{1,9})\\s*行.{0,4}?第\\s*(\\d{1,9})\\s*列"));
    static const QRegularExpression range(QStringLiteral("(?<![0-9])(-?[0-9]{1,12}(?:[.][0-9]{1,8})?)\\s*[–—~～至]\\s*(-?[0-9]{1,12}(?:[.][0-9]{1,8})?)(?![0-9])"));
    if (reason.contains("JSON") && reason.contains("语法")) {
        const auto m=line.match(reason);
        return m.hasMatch()?QStringLiteral("JSON 语法错误：第 %1 行，第 %2 列").arg(m.captured(1),m.captured(2)):QStringLiteral("JSON 语法错误");
    }
    if (reason.contains("页码") && (reason.contains("范围") || reason.contains("越界") || reason.contains("超过"))) {
        const auto m=range.match(reason);
        return m.hasMatch()?QStringLiteral("页码超出范围，有效范围 %1–%2").arg(m.captured(1),m.captured(2)):QStringLiteral("PDF 页码超出范围或区间无效");
    }
    if (reason.contains("已加密") || code=="pdf_encrypted") return QStringLiteral("无法读取加密文档，请核对密码或提供已授权的可读副本");
    if ((code=="invalid_argument" || code=="invalid_request") && reason.contains("范围")) {
        const auto m=range.match(reason);
        if(m.hasMatch()) return QStringLiteral("参数超出允许范围：%1–%2").arg(m.captured(1),m.captured(2));
    }
    static const QHash<QString,QString> labels{{"insufficient_space","输出盘或临时盘的可用空间不足"},{"file_not_found","找不到输入文件或目录"},
        {"file_busy","文件被占用"},{"file_conflict","目标位置已有文件或目录，未覆盖"},{"permission_denied","文件读写权限不足或文件被占用"},
        {"missing_dependency","所需引擎或依赖不可用"},{"invalid_argument","输入内容或工具参数不符合要求"},{"invalid_request","操作请求不符合工具要求"},
        {"invalid_path","文件或目录路径无效"},{"invalid_pdf","无法解析 PDF"},{"invalid_input","输入文件不能正常读取"},
        {"invalid_container","文档容器无效"},{"invalid_image","无法解码图片"},{"invalid_encoding","文件编码不兼容"},
        {"engine_failed","处理引擎未能完成操作"},{"timeout","操作超时"},{"batch_partial","批次部分成功，至少一项失败"},
        {"batch_failed","整个批次未成功"},{"cancelled","用户已取消任务"},{"trigger_failed","自动化规则触发失败"}};
    return labels.value(code,QStringLiteral("操作未完成；具体现场文字仅在本机显示"));
}
inline QString copy(const QVariantMap &info) {
    return info.value("shareReason").toString()+"\n"+info.value("suggestion").toString()+"\n"+info.value("detail").toString();
}
inline QVariantMap make(const QString &rawCode, const QString &raw, const QString &rawType={},
                        const QJsonObject &request={}, const QString &field={}) {
    const auto code=knownCode(rawCode)?rawCode:QStringLiteral("unknown_error");
    auto reason=scrub(raw,request);
    static const QSet<QString> generic{"失败","处理异常","处理失败","任务失败","Error","Failed","error"};
    if (reason.isEmpty() || generic.contains(reason)) {
        // A genuine absence of information is different from hiding a known cause.
        if (code=="file_not_found") reason=QStringLiteral("所需文件或目录不存在");
        else if (code=="permission_denied") reason=QStringLiteral("文件读写权限不足");
        else if (code=="insufficient_space") reason=QStringLiteral("磁盘空间或配额不足");
        else if (code=="missing_dependency") reason=QStringLiteral("所需的处理引擎或依赖不可用");
        else if (code=="cancelled") reason=QStringLiteral("用户已取消本次任务");
        else reason=QStringLiteral("没有收到更具体的错误原因（%1）").arg(code);
    }
    static const QSet<QString> types{"ValueError","TypeError","RuntimeError","FileNotFoundError","ImportError",
        "ModuleNotFoundError","PermissionError","OSError","FileExistsError","IsADirectoryError","NotADirectoryError",
        "TimeoutError","JSONDecodeError","UnicodeDecodeError","UnicodeEncodeError","InvalidRequest","PdfReadError",
        "PdfStreamError","UnidentifiedImageError","FileNotDecryptedError","WrongPasswordError","BadZipFile",
        "WorkflowFailed","FileBusyError","EmptyFileError","IndexError","KeyError","BatchFailure"};
    QString detail=QStringLiteral("错误代码：%1").arg(code);
    if (types.contains(rawType)) detail+=QStringLiteral("\n异常类型：")+rawType;
    const auto suggestion=hint(code,reason);
    QVariantMap out{{"code",code},{"reason",reason},{"suggestion",suggestion},{"detail",detail},
        {"shareReason",shareReason(code,reason)}};
    out.insert("copyText",copy(out));
    static const QRegularExpression key(R"(\A[a-zA-Z][a-zA-Z0-9_.-]{0,63}\z)");
    if (key.match(field).hasMatch()) out["field"]=field;
    return out;
}
inline void attach(QVariantMap &view, const QJsonObject &request={}) {
    if (!isIssue(view.value("state").toString())) return;
    const auto info=make(view.value("errorCode").toString(),view.value("message").toString(),
                         view.value("errorType").toString(),request);
    view.insert("feedback",info); view.insert("message",info.value("reason")); view.remove("errorType");
}
} // namespace TaskFeedback
