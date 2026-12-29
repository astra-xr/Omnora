"""Bounded read-only Shiguang handoff. No network, conversion or task submission."""
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys

SCHEMA = "shiguang.files.v1"
LIMIT = 1 << 20
TEXT = {".txt", ".md", ".srt", ".ass", ".xml", ".json", ".csv"}
IMAGE = {".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
MEDIA = {".mp4", ".m4a", ".mkv", ".flac", ".mp3"}


class HandoffError(ValueError):
    """Messages suitable for the shared redacted details panel."""


def local(raw):
    if not isinstance(raw, str) or raw.startswith(("//", "\\")) or re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", raw):
        raise HandoffError("路径必须是本地绝对路径，不支持网络、设备或控制字符")
    p = Path(raw)
    if not p.is_absolute() or ".." in p.parts or any(":" in s for s in p.parts[1:]):
        raise HandoffError("拒绝相对路径、越界路径和备用数据流")
    if os.name == "nt":
        import ctypes
        if not re.fullmatch(r"[a-zA-Z]:", p.drive) or ctypes.windll.kernel32.GetDriveTypeW(p.anchor) not in (2, 3, 6):
            raise HandoffError("请选择本地磁盘，不支持网络驱动器")
        for part in p.parts[1:]:
            if part.endswith((" ", ".")) or re.search(r'[<>|"?*]', part) or re.fullmatch(
                r"(?i)(con|prn|aux|nul|conin\$|conout\$|com[0-9¹²³]|lpt[0-9¹²³]) *(?:\..*)?", part
            ):
                raise HandoffError("路径包含保留设备名称或无效字符")
    return p


def inspect(p):
    for part in [*reversed(p.parents), p]:
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise HandoffError("不能导入链接、联接或重解析点")
    return info


def checked(p, root):
    if root and root not in p.parents:
        raise HandoffError("文件位于所选下载目录之外")
    info = inspect(p)
    if not stat.S_ISREG(info.st_mode) or not info.st_size:
        raise HandoffError("文件为空或并非普通文件")
    real = p.resolve(strict=True)
    if root and root not in real.parents:
        raise HandoffError("文件实际位置超出所选范围")
    return real, info


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise HandoffError("清单包含重复字段")
        obj[key] = value
    return obj


def is_movie(stream, size, audio):
    position = 0
    tracks = payload = False
    for _ in range(4096):
        if position + 8 > size:
            break
        stream.seek(position)
        header = stream.read(16)
        length, name = int.from_bytes(header[:4], "big"), header[4:8]
        if not position and name != b"ftyp":
            return False
        extra = length == 1
        length = int.from_bytes(header[8:], "big") if extra else length or size - position
        if length < (16 if extra else 8) or position + length > size:
            return False
        if name == b"mdat" and length > 16:
            payload = True
        if name == b"moov":
            if length > 32 * LIMIT or tracks:
                return False
            stream.seek(position)
            box = stream.read(length)
            tracks = b"trak" in box and (b"soun" if audio else b"vide") in box
        position += length
    return tracks and payload and position == size


def content(stream, ext, size):
    head = stream.read(4096)
    stream.seek(0)
    if head.startswith((b"MZ", b"\x7fELF", b"#!", b"PK\x03\x04")):
        return False
    if ext in (".mp4", ".m4a"):
        return is_movie(stream, size, ext == ".m4a")
    if ext == ".mkv":
        return head.startswith(b"\x1aE\xdf\xa3") and b"matroska" in head and b"\x18S\x80g" in head
    if ext == ".flac":
        return head.startswith(b"fLaC") and head[4:8] in (b"\x00\x00\x00\x22", b"\x80\x00\x00\x22") and size > 42
    if ext == ".mp3":
        if head.startswith(b"ID3") and len(head) >= 10:
            if any(n > 127 for n in head[6:10]):
                return False
            stream.seek(10 + sum(n << shift for n, shift in zip(head[6:10], [21, 14, 7, 0])))
            head = stream.read(16)
        return len(head) >= 4 and head[0] == 255 and head[1] & 0xe6 == 0xe2 and head[2] & 0xf0 not in (0, 240)
    if ext in IMAGE:
        from PIL import Image
        if size > 64 * LIMIT:
            return False
        with Image.open(stream, formats=[IMAGE[ext]]) as image:
            image.verify()
        return True
    if size > 16 * LIMIT:
        raise HandoffError("附带文本超过 16 MiB，请单独添加")
    text = stream.read(16 * LIMIT + 1).decode("utf-8-sig")
    if "\0" in text or not text.strip():
        return False
    if ext == ".json":
        data = json.loads(text, object_pairs_hook=unique)
        return isinstance(data, (dict, list)) and not (isinstance(data, dict) and "schema" in data)
    if ext == ".xml":
        # Validate without building an XML tree or allowing entity declarations.
        from xml.parsers import expat
        parser = expat.ParserCreate()

        def reject_dtd(*_):
            raise HandoffError("XML 不允许包含文档类型或外部实体")

        parser.StartDoctypeDeclHandler = reject_dtd
        parser.ExternalEntityRefHandler = reject_dtd
        try:
            parser.Parse(text, True)
        except expat.ExpatError:
            return False
    if ext == ".srt":
        return bool(re.search(r"\d+:\d\d:\d\d[,.]\d+ --> \d+:\d\d:\d\d", text))
    if ext == ".ass":
        return "[Events]" in text and "[Script Info]" in text
    if ext == ".csv":
        return len(next(csv.reader(io.StringIO(text)))) > 1
    return True


def preview(manifest, folder=""):
    root = None
    if folder:
        root = local(folder)
        if root.parent == root or not stat.S_ISDIR(inspect(root).st_mode):
            raise HandoffError("请选择具体的下载文件夹，不要选择整个磁盘")
        root = root.resolve(strict=True)
    path = local(manifest)
    if not path.name.lower().endswith(".omnora.json"):
        return {"ordinary": True}
    path, info = checked(path, root)
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise HandoffError("清单超过 1 MiB")
    obj = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(obj, dict) or obj.get("schema") != SCHEMA:
        return {"ordinary": True}
    if not root:
        return {"selectFolder": True}
    if not all(isinstance(obj.get(k), str) and len(obj[k]) <= 4096 and
               not re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", obj[k]) for k in ("title", "source")):
        raise HandoffError("作品标题或来源字段无效")
    items = obj.get("files")
    if not isinstance(items, list) or not 1 <= len(items) <= 64:
        raise HandoffError("清单必须包含 1 至 64 个文件")
    files, seen = [], set()
    stamp = hashlib.sha256(data)
    for index, raw in enumerate(items, 1):
        try:
            p = local(raw)
            ext = p.suffix.lower()
            if ext not in TEXT | MEDIA | IMAGE.keys() or p.name.lower().endswith(".omnora.json"):
                raise HandoffError("不支持此类型或嵌套清单")
            real, info = checked(p, root)
            if real in seen:
                continue
            with real.open("rb") as f:
                if not os.path.samestat(info, os.fstat(f.fileno())) or not content(f, ext, info.st_size):
                    raise HandoffError("实际内容与扩展名不符或文件已改变")
            seen.add(real)
            files.append(real.as_posix())
            stamp.update(repr((real, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)).encode())
        except (OSError, ValueError, csv.Error, SyntaxError, RecursionError) as exc:
            raise HandoffError(f"第 {index} 项 · {reason(exc)}") from None
    return dict(title=obj["title"], source=obj["source"], files=files, stamp=stamp.hexdigest())


def reason(exc):
    if isinstance(exc, FileNotFoundError):
        return "找不到文件，请检查是否已移动或删除"
    if isinstance(exc, HandoffError):
        return str(exc)
    if isinstance(exc, (json.JSONDecodeError, UnicodeError, RecursionError)):
        return "内容格式或 UTF-8 编码错误"
    return "无法读取或识别文件，请检查权限、格式与完整性"


if __name__ == "__main__":
    try:
        request = json.load(sys.stdin)
        result = preview(request["manifest"], request["folder"])
    except Exception as exc:
        result = {"error": reason(exc)}
    print(json.dumps(result, ensure_ascii=False))
