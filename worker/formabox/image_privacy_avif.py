"""Bounded ISO BMFF rewriting for single-image AVIF files."""

from dataclasses import dataclass
import struct

from .image_privacy_formats import Block
from .image_privacy_metadata import Field, display_value, process_block


class UnsupportedAvif(ValueError):
    pass


def require(condition):
    if not condition:
        raise UnsupportedAvif('AVIF 的项目或容器结构超出安全清理范围')


@dataclass(frozen=True)
class Box:
    kind: bytes
    start: int
    body: int
    end: int


def boxes(data, start, end):
    result = []
    while start < end:
        require(end - start >= 8 and len(result) < 256)
        size, kind = struct.unpack_from('>I4s', data, start)
        require(8 <= size <= end - start)
        result.append(Box(kind, start, start + 8, start + size))
        start += size
    return result


def box_bytes(kind, body):
    return struct.pack('>I4s', len(body) + 8, kind) + body


class Reader:
    def __init__(self, data):
        self.data = data
        self.at = 0

    def take(self, size):
        end = self.at + size
        require(end <= len(self.data))
        value = self.data[self.at:end]
        self.at = end
        return value

    def number(self, size):
        return int.from_bytes(self.take(size), 'big')

    def header(self, versions):
        version, flags = self.number(1), self.number(3)
        require(version in versions)
        return version, flags

    def done(self):
        require(self.at == len(self.data))


@dataclass(frozen=True)
class Item:
    kind: bytes
    role: str
    name: bytes
    named_at: int
    info: Box


@dataclass(frozen=True)
class Extent:
    start: int
    end: int
    record: bytes
    length_size: int


def inform(data, info):
    reader = Reader(data[info.body:info.end])
    version, flags = reader.header((0, 1))
    require(flags == 0)
    count_size = 2 if version == 0 else 4
    count = reader.number(count_size)
    records = boxes(data, info.body + reader.at, info.end)
    require(count == len(records) and 1 <= count <= 64)
    items = {}
    for record in records:
        reader = Reader(data[record.body:record.end])
        version, flags = reader.header((2, 3))
        require(record.kind == b'infe' and flags in (0, 1))
        identity = reader.number(2 if version == 2 else 4)
        require(identity and identity not in items and reader.number(2) == 0)
        kind = reader.take(4)
        named_at = record.body + reader.at
        name, separator, tail = data[named_at:record.end].partition(b'\0')
        require(separator and len(name) <= 256)
        if kind == b'mime':
            require(tail in (b'application/rdf+xml\0', b'application/rdf+xml\0\0'))
            role = 'xmp'
        else:
            require(kind in (b'av01', b'Exif') and not tail)
            role = 'exif' if kind == b'Exif' else ''
        items[identity] = Item(kind, role, name, named_at, record)
    return items, count_size


def locations(data, table, media, item_data):
    reader = Reader(data[table.body:table.end])
    version, flags = reader.header((0, 1, 2))
    first, second = reader.number(1), reader.number(1)
    offset_size, length_size = divmod(first, 16)
    base_size, index_size = divmod(second, 16)
    require(flags == 0 and index_size == 0 and length_size in (4, 8) and
            offset_size in (0, 4, 8) and base_size in (0, 4, 8))
    id_size = 4 if version == 2 else 2
    count = reader.number(id_size)
    require(1 <= count <= 64)
    result = {}
    for _ in range(count):
        start_at = reader.at
        item = reader.number(id_size)
        method = reader.number(2) if version else 0
        require(method in (0, 1) and item and item not in result and reader.number(2) == 0)
        base = reader.number(base_size)
        require(reader.number(2) == 1)
        offset, length = reader.number(offset_size), reader.number(length_size)
        ranges = media if method == 0 else ([item_data] if item_data else [])
        start = base + offset + (item_data.body if method == 1 and item_data else 0)
        require(length > 0 and any(area.body <= start < start + length <= area.end for area in ranges))
        result[item] = Extent(start, start + length, reader.data[start_at:reader.at], length_size)
    reader.done()
    return result, id_size


RENDER_PROPERTIES = frozenset((b'ispe', b'pixi', b'av1C', b'colr', b'auxC', b'irot', b'imir', b'clap',
                               b'pasp', b'clli', b'mdcv', b'a1lx', b'a1op', b'lsel'))


def properties(data, container, image_ids):
    table = boxes(data, container.body, container.end)
    require([box.kind for box in table] == [b'ipco', b'ipma'])
    props = boxes(data, table[0].body, table[0].end)
    require(props and all(prop.kind in RENDER_PROPERTIES for prop in props))
    reader = Reader(data[table[1].body:table[1].end])
    version, flags = reader.header((0, 1))
    require(flags in (0, 1))
    size, mask = (2, 0x7fff) if flags else (1, 0x7f)
    count = reader.number(4)
    require(count == len(image_ids))
    result = {}
    associated = set()
    for _ in range(count):
        identity, amount = reader.number(2 if version == 0 else 4), reader.number(1)
        require(identity in image_ids and identity not in result)
        indices = [reader.number(size) & mask for _ in range(amount)]
        require(len(set(indices)) == len(indices) and all(0 < index <= len(props) for index in indices))
        associated.update(indices)
        result[identity] = [props[index - 1] for index in indices]
    reader.done()
    require(len(associated) == len(props))
    return result


def references(data, table, items, primary, image_ids):
    if table is None:
        require(len(items) == 1)
        return {}
    reader = Reader(data[table.body:table.end])
    version, flags = reader.header((0, 1))
    require(flags == 0)
    id_size = 2 if version == 0 else 4
    result = {}
    for record in boxes(data, table.body + 4, table.end):
        reader = Reader(data[record.body:record.end])
        identity = reader.number(id_size)
        require(identity in items and identity != primary and identity not in result and
                record.kind == (b'auxl' if identity in image_ids else b'cdsc') and
                reader.number(2) == 1 and reader.number(id_size) == primary)
        reader.done()
        result[identity] = record
    require(set(result) == set(items) - {primary})
    return result


def gaps(regions, extents):
    ordered = sorted(extents.values(), key=lambda value: value.start)
    require(all(a.end <= b.start for a, b in zip(ordered, ordered[1:])))
    for region in regions:
        point = region.body
        for extent in ordered:
            if region.body <= extent.start < region.end:
                yield point, extent.start
                point = extent.end
        yield point, region.end


class AvifContainer:
    def __init__(self, data):
        self.data = data
        top = boxes(data, 0, len(data))
        require(top and top[0].kind == b'ftyp' and
                all(box.kind in (b'ftyp', b'meta', b'mdat', b'free', b'skip') for box in top))
        require(8 <= top[0].end - top[0].body <= 256)
        brands = data[top[0].body:top[0].end]
        compatible = [brands[at:at + 4] for at in range(8, len(brands), 4)]
        require(len(brands) % 4 == 0 and
                b'avif' in [brands[:4], *compatible] and b'avis' not in [brands[:4], *compatible] and
                sum(box.kind == b'ftyp' for box in top) == 1)
        metas = [box for box in top if box.kind == b'meta']
        require(len(metas) == 1)
        self.meta, = metas
        index = top.index(self.meta) + 1
        self.following = top[index] if index < len(top) else None
        require(data[self.meta.body:self.meta.body + 4] == bytes(4))
        children = boxes(data, self.meta.body + 4, self.meta.end)
        self.parts = parts = {box.kind: box for box in children}
        require(len(parts) == len(children) and {b'hdlr', b'pitm', b'iloc', b'iinf', b'iprp'} <= parts.keys()
                and parts.keys() <= {b'hdlr', b'pitm', b'iloc', b'iinf', b'iprp', b'iref', b'idat', b'free'})
        handler = parts[b'hdlr']
        head = data[handler.body:handler.end]
        require(len(head) >= 25 and head[:24] == bytes(8) + b'pict' + bytes(12) and
                head[-1:] == b'\0' and b'\0' not in head[24:-1])
        self.handler_name = head[24:-1]
        primary_box = parts[b'pitm']
        reader = Reader(data[primary_box.body:primary_box.end])
        version, flags = reader.header((0, 1))
        primary = reader.number(2 if version == 0 else 4)
        reader.done()
        self.items, self.info_width = inform(data, parts[b'iinf'])
        roles = [item.role for item in self.items.values() if item.role]
        require(len(roles) == len(set(roles)))
        media = [box for box in top if box.kind == b'mdat']
        item_data = parts.get(b'idat')
        self.extents, self.loc_width = locations(data, parts[b'iloc'], media, item_data)
        image_ids = {identity for identity, item in self.items.items() if item.kind == b'av01'}
        require(flags == 0 and primary in image_ids and 1 <= len(image_ids) <= 2 and
                self.extents.keys() == self.items.keys())
        self.refs = references(data, parts.get(b'iref'), self.items, primary, image_ids)
        self.properties = properties(data, parts[b'iprp'], image_ids)
        for identity in image_ids - {primary}:
            alpha = [data[prop.body:prop.end] for prop in self.properties[identity] if prop.kind == b'auxC']
            require(alpha == [bytes(4) + b'urn:mpeg:mpegB:cicp:systems:auxiliary:alpha\0'])
        padding = list(gaps([*media, *([item_data] if item_data else [])], self.extents))
        padding.extend((box.body, box.end) for box in top + children if box.kind in (b'free', b'skip'))
        self.padding = [(start, end) for start, end in padding if data[start:end].strip(b'\0')]

    def clean(self, check, choices=None, *, full=False):
        data = self.data
        removing_names = choices is not None and (full or 'description' in choices)
        fields = [Field('description', 'AVIF 处理程序名称', display_value(self.handler_name), 'comment')] if self.handler_name else []
        display = {prop.kind for props in self.properties.values() for prop in props}
        if b'colr' in display:
            fields.append(Field('render', 'AVIF 色彩配置', '保留', 'container'))
        if display.intersection((b'irot', b'imir')):
            fields.append(Field('render', 'AVIF 容器方向', '保留', 'container'))
        if self.padding:
            fields.append(Field('unknown', 'AVIF 未引用的数据或填充', '', 'container'))
        edited = bytearray(data) if choices is not None else None
        removed, lengths = set(), {}
        for identity, item in self.items.items():
            check()
            if item.name:
                fields.append(Field('description', f'AVIF 项目名称 {identity}', display_value(item.name), 'comment'))
            if not item.role:
                continue
            extent = self.extents[identity]
            payload = data[extent.start:extent.end]
            if item.role == 'exif':
                offset = 4 + int.from_bytes(payload[:4], 'big')
                require(4 <= offset < len(payload) and payload[4:offset] in (b'', b'Exif\0\0'))
                block = Block(item.kind, payload[offset:], item.role)
            else:
                block = Block(item.kind, payload, item.role)
            revised, found = process_block(block, choices, full=full)
            fields.extend(found)
            if edited is None:
                continue
            if revised is None:
                removed.add(identity)
                edited[extent.start:extent.end] = bytes(len(payload))
            else:
                encoded = (bytes(4) if item.role == 'exif' else b'') + revised.data
                if encoded != payload and len(encoded) <= len(payload):
                    edited[extent.start:extent.end] = encoded.ljust(len(payload), b'\0')
                    lengths[identity] = len(encoded)
        if edited is None:
            return fields, None
        if 'unknown' in choices:
            for start, end in self.padding:
                edited[start:end] = bytes(end - start)
        children = []
        for kind, box in self.parts.items():
            if kind == b'iinf':
                prefix = data[box.body:box.body + 4] + (len(self.items) - len(removed)).to_bytes(self.info_width, 'big')
                entries = []
                for identity, item in self.items.items():
                    if identity not in removed:
                        entry = data[item.info.body:item.named_at] + (b'\0' if removing_names else item.name + b'\0')
                        entry += data[item.named_at + len(item.name) + 1:item.info.end]
                        entries.append(box_bytes(b'infe', entry))
                children.append(box_bytes(kind, prefix + b''.join(entries)))
            elif kind == b'iloc':
                prefix = data[box.body:box.body + 6] + (len(self.items) - len(removed)).to_bytes(self.loc_width, 'big')
                rows = []
                for identity, extent in self.extents.items():
                    if identity not in removed:
                        width = extent.length_size
                        rows.append(extent.record[:-width] + lengths.get(identity, extent.end - extent.start).to_bytes(width, 'big'))
                children.append(box_bytes(kind, prefix + b''.join(rows)))
            elif kind == b'iref':
                rows = [data[reference.start:reference.end] for identity, reference in self.refs.items()
                        if identity not in removed]
                if rows:
                    children.append(box_bytes(kind, data[box.body:box.body + 4] + b''.join(rows)))
            elif kind == b'hdlr' and removing_names:
                children.append(box_bytes(kind, data[box.body:box.body + 24] + b'\0'))
            else:
                children.append(bytes(edited[box.start:box.end]))
        meta = box_bytes(b'meta', bytes(4) + b''.join(children))
        slack = self.meta.end - self.meta.start - len(meta)
        # Keep absolute media offsets unchanged by padding at the former end of meta.
        if 0 < slack < 8:
            # Grow the next media box's leading gap when a complete padding box would not fit.
            if self.following and self.following.kind == b'mdat':
                length = self.following.end - self.following.start + slack
                edited[self.meta.start:self.following.body] = meta + struct.pack('>I4s', length, b'mdat') + bytes(slack)
                return fields, bytes(edited)
            return fields, bytes(data)
        require(slack >= 0)
        if slack:
            meta += box_bytes(b'free', bytes(slack - 8))
        # Keep padding at top level so the rebuilt meta retains its closed schema.
        edited[self.meta.start:self.meta.end] = meta
        return fields, bytes(edited)
