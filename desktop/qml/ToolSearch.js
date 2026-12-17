.pragma library

const keywords = {
    "helpCenter": "帮助中心 使用说明 说明文档 操作指南 使用指南 离线帮助 help manual docs guide",
    "viewer": "文档预览 只读 打开文件 查看文档 阅读 电子书 源代码 文档阅读器 全文查找 十六进制 office word excel powerpoint docx xlsx pptx odt ods odp pdf epub fb2 rtf ebook md markdown json csv tsv txt xml html yaml toml hex source",
    "data.csv_group": "分组统计 分组汇总 按键汇总 计数 精确求和 分组求和 按列合计 group by sum aggregate count csv tsv",
    "data.csv_unpivot": "宽表转长表 取消透视 反透视 列转行 指标展开 melt unpivot csv tsv tidy wide to long",
    "doc.split_markdown": "Markdown 按标题拆分 拆章 分章 拆讲义 拆笔记 章节 索引 围栏 md markdown mdown mkd atx split headings chapters",
    "doc.join_markdown": "合并 Markdown 合订讲义 拼接笔记 合并笔记 章节 拼回 原样拼接 拆章还原 编号 md markdown mdown mkd join merge reassemble chapters",
    "doc.pdf": "office word excel powerpoint doc docx xlsx pptx odt 文档转换 办公转pdf export pdf",
    "pdf.merge": "合并文件 合并文档 拼接 combine join merge",
    "pdf.split_spread": "双页分割 扫描拆页 书籍拆页 跨页拆开 拆左右页 扫描书页 中缝 对开 split spread facing page scan",
    "pdf.booklet": "双面打印 小册子 对折 装订 拼版 骑马订 印刷 booklet imposition print saddle stitch duplex",
    "pdf.split": "拆页 拆分 拆开 分页 split extract pages",
    "pdf.compress_target": "减小pdf体积 压缩PDF 变小 缩小 optimize shrink compress",
    "pdf.ocr": "文字识别 扫描件 转文字 图片文字 可搜索 recognize scan searchable",
    "pdf.scan_library": "学习资料 归档 扫描件 入库 index library",
    "image.compress": "减小照片体积 缩小照片 图片变小 降低文件大小 减少图片大小 压照片 压缩照片 优化图片 jpg jpeg png webp avif photo compress shrink optimize",
    "image.convert": "改图片格式 转PNG 转JPG 转JPEG 转WEBP 转AVIF 格式互转 png jpg jpeg webp avif heic bmp tiff photo format convert",
    "image.privacy_clean": "图片元数据 去除拍摄位置 删除定位 清除定位 移除GPS 去除地理位置 清除EXIF 照片隐私 照片脱敏 gps geotag location metadata exif xmp iptc hide strip remove photo privacy",
    "image.ocr": "截图转文字 识图 识别文字 OCR jpg png webp screenshot recognize",
    "image.id_photo": "报名照片 证件照 photo passport",
    "video.convert": "视频格式互转 转MP4 转MKV 转WEBM mp4 mkv webm mov avi transcode format",
    "video.timeline": "剪视频 视频剪辑 截取 mp4 mov timeline trim edit",
    "video.target_size": "减小视频体积 压小视频 shrink reduce compress",
    "audio.convert": "音频格式互转 提取音轨 视频转音频 转MP3 转WAV mp3 wav flac aac opus audio convert extract",
    "audio.transcribe": "录音转文字 语音识别 字幕 mp3 wav srt whisper speech to text subtitles",
    "audio.concat": "拼接录音 合并录音 mp3 wav combine join",
    "file.rename": "批量改名 文件命名 rename names",
    "file.dedupe_collection": "重复文件 清理重复项 hash duplicate dedup",
    "file.archive": "打包 加压 解压 压缩包 zip 7z tar gz archive unzip",
    "text.encoding": "乱码 utf8 utf-8 gbk bom encoding",
    "text.normalize_newlines": "统一文本换行 行尾 行结束符 回车 转换换行 lf crlf cr line endings newline",
    "data.convert": "转换表格 json yaml yml csv xml 数据格式",
    "data.csv_join": "横向拼表 按键合并 两表关联 主键匹配 组合键 左连接 内连接 vlookup csv tsv join lookup"
}

function normalized(value) {
    return String(value || "").normalize("NFKC").toLowerCase().trim()
}

function alias(toolId) {
    return keywords[toolId] || ""
}

function closeMatch(word, label) {
    if (word.length < 3 || word.length > label.length + 1)
        return false
    // Match a single misspelling or transposed pair in a name before falling back to ordered characters.
    for (const token of label.split(/[\s.·_/-]+/)) {
        if (Math.abs(token.length - word.length) > 1)
            continue
        let left = 0, right = 0, edits = 0
        while (left < word.length && right < token.length && edits < 2) {
            if (word[left] === token[right]) {
                left++
                right++
                continue
            }
            edits++
            if (word.length === token.length) {
                if (word[left] === token[right + 1] && word[left + 1] === token[right]) {
                    left++
                    right++
                }
                left++
                right++
            } else if (word.length > token.length) {
                left++
            } else {
                right++
            }
        }
        if (edits + word.length - left + token.length - right <= 1)
            return true
    }
    let at = 0
    for (const letter of label) {
        if (letter === word[at] && ++at === word.length)
            return label.length <= word.length * 3
    }
    return false
}

// Catalog paths are already canonicalized by ProjectCatalog. Keep equal names
// in distinct libraries (or directories); only collapse duplicate identities.
function workflowFavoriteCommands(libraries) {
    const entries = []
    const seen = new Set()
    for (const library of libraries || []) {
        const labels = library.workflowLabels || {}
        for (const path of library.savedWorkflows || []) {
            const id = JSON.stringify([library.id, path])
            if (!path || seen.has(id))
                continue
            seen.add(id)
            const fileName = path.substring(path.lastIndexOf("/") + 1)
            const label = labels[path] || fileName
            entries.push({
                id, kind: "workflowFavorite", glyph: "star", label, fileName,
                category: "工作流收藏 · " + library.name + (label === fileName ? "" : " · " + fileName),
                libraryId: library.id, path
            })
        }
    }
    return entries
}

function workflowFavoriteScore(entry, text, words) {
    const label = normalized(entry.label)
    const fileName = normalized(entry.fileName)
    let score = label === text ? 48 : fileName === text ? 45 : 0
    for (const word of words) {
        const weight = label.startsWith(word) ? 23 : label.includes(word) ? 19 :
                       fileName.startsWith(word) ? 18 : fileName.includes(word) ? 16 : 0
        if (!weight)
            return 0
        score += weight
    }
    return score
}

function rank(entries, query) {
    const text = normalized(query)
    if (!text)
        return entries
    const words = text.split(/\s+/)
    const code = /^[a-z]+\.[a-z0-9_.-]+$/.test(text)
    const hits = []
    for (let index = 0; index < entries.length; index++) {
        const entry = entries[index]
        if (entry.kind === "workflowFavorite") {
            // A filename such as scan.json can look like a tool identifier.
            const score = workflowFavoriteScore(entry, text, words)
            if (score)
                hits.push({entry, score, index})
            continue
        }
        const id = normalized(entry.id)
        if (code) {
            if (id.startsWith(text))
                hits.push({entry, score: id === text ? 100 : 99, index})
            continue
        }
        const label = normalized(entry.label)
        const tags = normalized((entry.keywords || "") + " " + alias(id))
        const detail = normalized((entry.description || (entry.tool && entry.tool.description) || "") + " " + entry.category)
        let score = label === text ? 50 : tags.includes(text) ? 15 : 0
        let matched = true
        for (const word of words) {
            const weight = label.startsWith(word) ? 24 : label.includes(word) ? 20 :
                           id.includes(word) ? 17 : tags.includes(word) ? 14 :
                           detail.includes(word) ? 9 : closeMatch(word, label + " " + id) ? 2 : 0
            if (!weight) {
                matched = false
                break
            }
            score += weight
        }
        if (matched)
            hits.push({entry, score, index})
    }
    return hits.sort((a, b) => b.score - a.score || a.index - b.index).map(hit => hit.entry)
}
