# 拾光文件交接 v1

下载设置选择「生成万象交接清单」后，至少成功保存一项输出且无待处理异常的任务会生成一份 UTF-8 JSON，文件名以 .omnora.json 结尾。以下为示例。

```json
{
  "schema": "shiguang.files.v1",
  "source": "BV1xx411c7mD?p=2",
  "title": "示例 · P2 第二节",
  "files": [
    "D:\\Media\\示例.mp4",
    "D:\\Media\\示例.sub.srt"
  ]
}
```

source 为标准化的 BV 加分 P 或抖音作品链接。files 只含本次成功生成的本地绝对路径，不包含清单本身。清单不携带浏览器凭据、媒体直链或自动运行命令。

万象 3.1.3 本地版提供主动导入与拖放识别。选择具体下载目录，预览后确认追加，工作台不会自动运行任务。详见[网络媒体](../../docs/NETWORK-MEDIA.md)。
