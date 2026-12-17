.pragma library

function entry(provider, id) {
    return id && provider && typeof provider.helpEntry === "function" ? provider.helpEntry(id) || {} : {}
}

function tip(provider, tool, parameter, content) {
    if (tool && parameter?.key && typeof provider?.helpTip === "function")
        return provider.helpTip(tool, parameter.key) || ""
    return content?.tips?.[parameter?.key] || ""
}

function pageTip(content, key, label) {
    return content?.tips?.[key] ||
           (content?.params || []).find(p => p.key === key || (!p.key && p.label === label))?.detail || ""
}

function groups(provider, tool, help) {
    const sections = []
    const add = (title, rows, style = "plain") => {
        if (rows?.length) sections.push({title, rows, style})
    }
    add(qsTr("操作步骤"), help.steps, "numbered")
    add(qsTr("使用场景"), help.scenarios, "bullets")
    const formats = (tool && typeof provider?.helpFormat === "function" ? provider.helpFormat(tool) : "") || help.formats
    add(qsTr("支持格式"), Array.isArray(formats) ? formats : formats ? [formats] : [])
    if (tool && typeof provider?.helpParameters === "function") {
        const parameters = provider.helpParameters(tool) || []
        const visible = parameters.filter(p => p.kind !== "internal")
        add(qsTr("参数说明"), visible.length ? visible
            .map(p => ({label: p.label, text: p.kind === "password" ? p.tip : p.detail || p.tip}))
            .filter(p => p.text).map(p => p.label + "：" + p.text) :
            [qsTr("此功能没有需另外填写的参数。")])
    }
    else {
        // When the tool catalogue cannot be loaded, the bundled help remains
        // useful. Show authored tips by their stable key, not runtime defaults.
        const fields = (help.params || []).filter(p => p.label && p.detail).map(p => p.label + "：" + p.detail)
        if (!fields.length) {
            for (const key of Object.keys(help.tips || {}))
                if (help.tips[key]) fields.push(key + "：" + help.tips[key])
        }
        add(qsTr("参数说明"), fields)
    }
    add(qsTr("注意事项"), help.cautions, "warning")
    add(qsTr("使用限制"), help.limits, "bullets")
    return sections
}
