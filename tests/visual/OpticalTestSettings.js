.pragma library

// The preview is independent of Theme and of all user tool / project preferences.
// Each numeric definition declares its UI step, valid domain and unit in one place.
var presetNames = ["原始界面", "轻盈通透", "柔和沉浸", "万象融合"]
var levels = ["关闭", "轻量", "标准", "极致"]
var switches = [
    {key:"glass", name:"液态玻璃"}, {key:"light", name:"沉浸光感"},
    {key:"highlight", name:"动态高光"}, {key:"motion", name:"界面动画"},
    {key:"autoFallback", name:"自动性能降级"}
]
function range(key, name, min, max, step, unit) {
    return {key:key, name:name, min:min, max:max, step:step, unit:unit || "%", kind:"range"}
}
function choice(key, name, names) {
    return {key:key, name:name, min:0, max:names.length - 1, names:names, kind:"choice"}
}
var groups = [
    {name:"玻璃材质", items:[
        choice("opticalMode", "折射方式", ["仅模糊", "凸透边缘", "弯月边缘"]),
        range("opacity", "不透明度", .1, 1, .01),
        range("blur", "模糊半径", 0, 24, 1, "px"),
        range("refraction", "折射强度", 0, 14, .5, "px"),
        range("edgeRange", "折射范围", 4, 48, 1, "px"),
        range("thickness", "玻璃厚度", 0, 1, .01),
        range("reflection", "边缘反射", 0, 1, .01),
        range("gloss", "表面高光", 0, 1, .01),
        {key:"tint", name:"材质色调", kind:"color"},
        range("radius", "圆角半径", 2, 28, 1, "px")
    ]},
    {name:"环境与光影", items:[
        {key:"lightColor", name:"环境光色", kind:"color"},
        range("lightStrength", "环境光强", 0, 1, .01),
        range("spread", "扩散范围", 40, 500, 5, "px"),
        range("decay", "衰减速度", .5, 4, .1, "×"),
        range("dynamic", "动态高光", 0, 1, .01),
        range("pointer", "指针响应", 0, 1, .01),
        range("shadow", "阴影深度", 0, 1, .01),
        range("softness", "阴影柔度", 0, 1, .01)
    ]},
    {name:"交互动效", items:[
        choice("easing", "缓动曲线", ["缓出", "缓入缓出", "线性"]),
        range("speed", "动画速度", .25, 2, .05, "×"),
        range("duration", "持续时间", 0, 400, 5, "ms"),
        range("transition", "过渡强度", 0, 1, .01),
        range("press", "按压反馈", 0, 1, .01)
    ]}
]
function display(def, value) {
    if (def.unit === "%") return Math.round(value * 100) + "%"
    return Number(value.toFixed(2)) + def.unit
}
function preset(index) {
    var values = {
        level:2, glass:true, light:true, highlight:true, motion:true, autoFallback:true,
        opticalMode:1, opacity:.58, blur:10, refraction:6, edgeRange:16, thickness:.52,
        reflection:.45, gloss:.4, tint:"#cbdcf0", radius:15,
        lightColor:"#81adcf", lightStrength:.38, spread:240, decay:1.8, dynamic:.46,
        pointer:.64, shadow:.26, softness:.7,
        easing:0, speed:1, duration:170, transition:.65, press:.48
    }
    if (index === 0) {
        values.level = 0
        values.glass = values.light = values.highlight = values.motion = false
        values.radius = 8
    } else if (index === 1) {
        values.light = false
        values.opacity = .36
        values.tint = "#d9e7f5"
        values.blur = 7
        values.refraction = 8
        values.reflection = .57
        values.lightStrength = .2
        values.shadow = .2
        values.radius = 18
    } else if (index === 2) {
        values.glass = false
        values.lightColor = "#87afac"
        values.lightStrength = .54
        values.spread = 315
        values.opacity = .82
        values.decay = 1.5
        values.softness = .84
        values.shadow = .19
        values.radius = 13
        values.easing = 1
    }
    return values
}

// Validate only parsed JSON values, never merge imported properties into a live object.
function sanitize(input) {
    if (!input || typeof input !== "object" || Array.isArray(input)) return null
    var clean = {}
    var fields = [choice("level", "效果等级", levels)].concat(switches)
    for (var i = 0; i < groups.length; ++i) fields = fields.concat(groups[i].items)
    if (Object.keys(input).length !== fields.length) return null
    for (var j = 0; j < fields.length; ++j) {
        var def = fields[j]
        if (!Object.prototype.hasOwnProperty.call(input, def.key)) return null
        var v = input[def.key]
        if (def.kind === "range" || def.kind === "choice") {
            if (typeof v !== "number" || !isFinite(v) || v < def.min || v > def.max) return null
            if (def.kind === "choice" && Math.floor(v) !== v) return null
        } else if (def.kind === "color") {
            if (typeof v !== "string" || !/^#[0-9a-fA-F]{6}$/.test(v)) return null
        } else if (typeof v !== "boolean") return null
        clean[def.key] = v
    }
    return clean
}
