"""Storage-owned page data for the small Flea 0.4.3 presentation adapter.

The official place protocol still supplies real directory entries. This sidecar
adds presentation only; it never proxies file operations or mounts devices.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import time

from PIL import Image, ImageDraw
from storage import APP, human, inventory, palette, render, safe_name

URI = f'plugin://{APP}/'


def usage_lines(total, used, available, uk=True):
    """GB are decimal; available uses f_bavail, excluding reserved blocks."""
    if not total or used is None or available is None:
        return None
    gb = lambda value: f'{value / 10**9:.1f} ' + ('ГБ' if uk else 'GB')
    return (
        f'{"Зайнято" if uk else "Used"}: {gb(used)} ({used / total:.0%})',
        f'{"Доступно" if uk else "Available"}: {gb(available)} ({available / total:.0%})',
    )


def drive_usage(drive, uk):
    known = [p for p in drive.parts if p.mount and p.fs_total
             and p.used_bytes is not None and p.available_bytes is not None]
    if not known:
        return 'Використання невідоме' if uk else 'Usage unknown'
    # A mount can be shared by partitions of one multi-device filesystem.
    unique = {p.mount: p for p in known}.values()
    lines = usage_lines(sum(p.fs_total for p in unique),
                        sum(p.used_bytes for p in unique),
                        sum(p.available_bytes for p in unique), uk)
    return '\n'.join(lines)


def ordered_drives(drives):
    return sorted(drives, key=lambda d: (not any(p.mount for p in d.parts), -d.size, d.name))


def ordered_parts(parts):
    return sorted(parts, key=lambda p: (p.name == 'unallocated', not bool(p.mount), -p.size, p.name))


def partition_icon(part, colors, settings):
    fg, _, accent = colors
    image = Image.new('RGBA', (96, 64))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((2, 3, 93, 60), radius=5, outline=(*fg, 230), width=2)
    draw.rectangle((8, 9, 87, 54), fill=(*fg, 30))
    if part.used is None:
        for x in range(10, 86, 9):
            draw.line((x, 11, x, 52), fill=(*fg, 100), width=2)
    elif part.used > 0:
        if settings.get('rect_fill') == 'horizontal':
            box = (8, 9, 8 + round(79 * part.used), 54)
        else:
            box = (8, 54 - round(45 * part.used), 87, 54)
        draw.rectangle(box, fill=(*accent, 210))
    return image


def asset(image, folder):
    import io
    output = io.BytesIO()
    image.save(output, format='PNG')
    data = output.getvalue()
    name = hashlib.sha256(data).hexdigest()[:24] + '.png'
    path = folder / name
    if not path.exists():
        temporary = folder / (name + '.tmp')
        temporary.write_bytes(data)
        os.replace(temporary, path)
    return name


def build_pages(drives, folder, settings):
    uk = settings.get('language', 'uk') == 'uk'
    colors = palette(settings)
    overview = {'title': 'Накопичувачі' if uk else 'Storage', 'items': []}
    pages = {URI: overview}
    rows = []
    for drive in ordered_drives(drives):
        key = safe_name(drive.name)
        target = URI + key
        icon = asset(render(drive, colors, settings=settings, artwork=True), folder)
        info = f'{drive.kind} · {human(drive.size)} · /dev/{drive.name}'
        title = drive.model if settings.get('show_model') else f'{drive.kind} · {drive.name}'
        stats = drive_usage(drive, uk)
        scope = 'змонтовані ФС' if uk else 'mounted filesystems'
        lines = stats.splitlines()
        # Three text lines fit Flea's existing large tile; no extra UI patch is needed.
        item = {'name': key, 'title': title + ' · ' + human(drive.size),
                'subtitle': ('ФС · ' if uk else 'FS · ') + lines[0],
                'status': lines[1] if len(lines) > 1 else '',
                'icon': icon, 'target': target, 'size': drive.size}
        overview['items'].append(item)
        page = {'title': drive.model, 'subtitle': info + '\n' + scope.capitalize() + ':\n' + stats, 'icon': icon,
                'detail': True, 'items': [],
                'empty': 'Розділів немає' if uk else 'No partitions'}
        pages[target] = page
        rows.append({'id': key, 'label': f'{drive.kind} · {human(drive.size)}',
                     'glyph': 'drive', 'opens': target})
        for part in ordered_parts(drive.parts):
            unallocated = part.name == 'unallocated'
            title = ('Нерозподілено' if uk else 'Unallocated') if unallocated else part.label
            status = ('Не змонтовано' if uk else 'Not mounted') if not part.mount else part.mount
            used = ('Невідомо' if uk else 'Unknown') if part.used is None else f'{part.used:.0%}'
            lines = usage_lines(part.fs_total, part.used_bytes, part.available_bytes, uk) if part.mount else None
            page['items'].append({
                'name': safe_name(part.name), 'title': f'{title} · {human(part.size)}',
                'subtitle': lines[0] if lines else f'{part.fstype or "—"} · {used}',
                'status': (lines[1] + f' · {part.fstype or "—"}') if lines else ('' if unallocated else status),
                'icon': asset(partition_icon(part, colors, settings), folder),
                'target': part.mount or '', 'size': part.size,
            })
            if settings.get('sidebar_partitions') and part.mount:
                rows.append({'id': f'{key}-{part.name}', 'label': f'↳ {title}',
                             'glyph': 'folder', 'opens': part.mount})
    overview['empty'] = 'Накопичувачів немає' if uk else 'No drives'
    return pages, rows[:64]


def refresh_native(root, settings=None, drives=None):
    settings = settings or {}
    root.mkdir(parents=True, exist_ok=True)
    folder = root / 'assets'
    folder.mkdir(exist_ok=True)
    # Each pane has its own plugin process; serialize sidecar publication.
    with (root / 'native.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pages, rows = build_pages(inventory() if drives is None else drives, folder, settings)
        document = {'version': 1, 'pages': pages}
        data = json.dumps(document, ensure_ascii=False)
        index = root / 'pages.json'
        if not index.exists() or index.read_text() != data:
            temporary = root / 'pages.json.tmp'
            temporary.write_text(data)
            os.replace(temporary, index)
        live = {item['icon'] for page in pages.values() for item in page['items']}
        live.update(page['icon'] for page in pages.values() if 'icon' in page)
        # Keep recently replaced pictures alive for frames already in flight.
        for path in folder.glob('*.png'):
            if path.name not in live and path.stat().st_mtime < time.time() - 3600:
                path.unlink()
    return pages, rows


def list_entries(root, path, settings=None, drives=None):
    if not isinstance(path, str) or not path.startswith('/'):
        raise ValueError('Invalid Storage path')
    if any(piece in ('.', '..') for piece in path.split('/')):
        raise ValueError('Invalid Storage path')
    uri = URI + path.strip('/')
    pages, _ = refresh_native(root, settings, drives)
    if uri not in pages:
        raise ValueError('Storage device is unavailable. Open mounted partitions from Storage.')
    return [{'name': item['name'], 'kind': 'dir', 'size': item['size'], 'mtime': 0}
            for item in pages[uri]['items']]
