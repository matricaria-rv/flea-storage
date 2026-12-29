"""Flea Storage — read-only inventory and plugin-owned Storage pages."""
from __future__ import annotations
import argparse
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from dataclasses import dataclass, asdict
from PIL import Image, ImageDraw, ImageFont, ImageColor

APP = 'matricaria.storage'
SYS = Path('/sys/class/block')

@dataclass
class Partition:
    name: str
    label: str
    size: int
    mount: str | None = None
    used: float | None = None
    fstype: str = ''
    fs_total: int | None = None
    used_bytes: int | None = None
    available_bytes: int | None = None

@dataclass
class Drive:
    name: str
    model: str
    kind: str
    size: int
    parts: list[Partition]


def command(*args):
    return json.loads(subprocess.check_output(args, timeout=3, text=True))


def flag(value):
    """lsblk/udev booleans may be JSON booleans, integers, or strings."""
    return str(value).lower() in ('true', '1', 'yes')


def usb_properties(name):
    """Optional, read-only evidence; do not retain serials or unrelated properties."""
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
        return {}
    try:
        output = subprocess.check_output(
            ['udevadm', 'info', '--query=property', '--name=/dev/' + name],
            text=True, timeout=1, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return {}
    keys = {'ID_BUS', 'ID_MODEL', 'ID_ATA', 'ID_ATA_ROTATION_RATE_RPM',
            'ID_DRIVE_FLASH', 'ID_DRIVE_THUMB', 'ID_DRIVE_FLASH_SD',
            'ID_DRIVE_FLASH_CF', 'ID_DRIVE_FLASH_MMC', 'ID_DRIVE_FLASH_MS'}
    return {key: value for line in output.splitlines()
            for key, sep, value in [line.partition('=')] if sep and key in keys}


def drive_kind(n, properties=None):
    props = properties or {}
    name, tran, typ = n.get('name',''), (n.get('tran') or props.get('ID_BUS') or '').lower(), n.get('type')
    if typ == 'rom' or name.startswith('sr'): return 'DVD'
    if name.startswith('fd'): return 'FDD'
    if name.startswith('mmcblk'): return 'SD' if flag(n.get('rm')) else 'eMMC'
    if tran == 'nvme' or name.startswith('nvme'): return 'M.2 SSD'
    if tran == 'usb':
        if any(flag(props.get('ID_DRIVE_FLASH_' + card)) for card in ('SD', 'CF', 'MMC', 'MS')):
            return 'SD'
        # ATA passthrough and explicit SSD models identify enclosed drives even
        # when a bridge marks them removable. USB ROTA alone is often wrong.
        rpm = str(props.get('ID_ATA_ROTATION_RATE_RPM', ''))
        if rpm.isdigit(): return 'USB HDD' if int(rpm) > 1 else 'USB SSD'
        model = (n.get('model') or props.get('ID_MODEL') or '').replace('_', ' ')
        if re.search(r'\bHDD\b|hard[ -]?(?:drive|disk)', model, re.I): return 'USB HDD'
        if re.search(r'\b(?:SSD|NVME)\b|M\.2', model, re.I): return 'USB SSD'
        if flag(props.get('ID_ATA')):
            return 'USB HDD' if flag(n.get('rota')) else 'USB SSD' if n.get('rota') is not None else 'USB Drive'
        known_flash = re.search(r'flash(?:\s*(?:drive|disk))?|thumb\s*drive|datatraveler|cruzer|jetflash|jumpdrive|ultra\s*(?:fit|flair)', model, re.I)
        if flag(props.get('ID_DRIVE_THUMB')) or flag(props.get('ID_DRIVE_FLASH')) or known_flash or flag(n.get('rm')):
            return 'USB Flash'
        if n.get('rota') is not None: return 'USB HDD' if flag(n['rota']) else 'USB SSD'
        return 'USB Drive'
    if n.get('rota') is not None:
        return 'HDD' if flag(n['rota']) else 'SATA SSD' if tran in ('sata','ata') else 'SSD'
    return 'Unknown'


def mount_table():
    """Map dm aliases to their single physical partition; avoid guessing RAID ownership."""
    aliases = {}
    for dm in SYS.glob('dm-*'):
        try:
            name = (dm/'dm/name').read_text().strip()
            aliases['/dev/mapper/'+name] = dm.name
            aliases['/dev/'+dm.name] = dm.name
        except OSError: pass
    def physical(name, seen=None):
        seen = set() if seen is None else seen
        if name in seen: return None
        seen.add(name)
        try: slaves = list((SYS/name/'slaves').iterdir())
        except OSError: return name
        if len(slaves) == 1: return physical(slaves[0].name, seen)
        return name if not slaves else None
    result = {}
    try:
        entries = command('findmnt','--json','--list','-o','SOURCE,TARGET,FSTYPE').get('filesystems',[])
    except (OSError, subprocess.SubprocessError, ValueError): return result
    for entry in entries:
        src = (entry.get('source') or '').split('[',1)[0]
        target = entry.get('target')
        if not src.startswith('/dev/') or not target or not target.startswith('/'):
            continue
        name = aliases.get(src, Path(src).name)
        if name.startswith('dm-'): name = physical(name)
        if name:
            previous = result.get(name)
            if previous is None or target == '/' or len(target) < len(previous): result[name] = target
    return result


def filesystem_usage(path):
    if not path: return None
    try:
        s = os.statvfs(path)
        if s.f_blocks <= 0: return None
        block = s.f_frsize or s.f_bsize
        if block <= 0: return None
        total = s.f_blocks * block
        free = max(0, min(s.f_blocks, s.f_bfree)) * block
        available = max(0, min(s.f_blocks, s.f_bfree, s.f_bavail)) * block
        return total, total - free, available
    except OSError: return None


def usage(path):
    stats = filesystem_usage(path)
    return stats[1] / stats[0] if stats else None


def inventory(nodes=None, mounts=None):
    live = nodes is None
    if nodes is None:
        nodes = command('lsblk','--json','--bytes','-o','NAME,PATH,TYPE,ROTA,TRAN,RM,MODEL,SIZE,FSTYPE,LABEL,MOUNTPOINTS').get('blockdevices',[])
    if mounts is None: mounts = mount_table()
    result = []
    def find_mount(n):
        # findmnt selects the root/shortest mount, including decrypted dm aliases.
        if n['name'] in mounts: return mounts[n['name']]
        for m in n.get('mountpoints') or []:
            if m and m.startswith('/'): return m
        for c in n.get('children') or []:
            m = find_mount(c)
            if m: return m
        return None
    def filesystem(n, mount):
        # A mounted LUKS/LVM child owns the filesystem, not its crypto container.
        for child in n.get('children') or []:
            if mount and (mount in (child.get('mountpoints') or []) or find_mount(child) == mount):
                found = filesystem(child, mount)
                if found: return found
        return n.get('fstype') or ''
    for n in nodes:
        name=n.get('name','')
        if n.get('type') not in ('disk','rom') or name.startswith(('loop','zram','ram','dm-','md')): continue
        total=int(n.get('size') or 0)
        if total<=0: continue
        parts=[]
        children=[c for c in n.get('children') or [] if c.get('type')=='part']
        if not children: children=[n]
        for p in children:
            size=int(p.get('size') or 0)
            if size<=0: continue
            mount=find_mount(p)
            label=p.get('label') or ('Omarchy' if mount=='/' else p['name'])
            stats = filesystem_usage(mount)
            parts.append(Partition(p['name'],label,size,mount,
                                   stats[1]/stats[0] if stats else None,filesystem(p,mount),
                                   *(stats or (None,None,None))))
        # Metadata and unallocated space are not free space in a filesystem.
        leftover=total-sum(p.size for p in parts)
        if leftover>max(total*.002,1024*1024): parts.append(Partition('unallocated','—',leftover))
        props = usb_properties(name) if live and n.get('tran') == 'usb' else {}
        result.append(Drive(name,(n.get('model') or name).strip(),drive_kind(n, props),total,parts))
    return result


def human(n):
    for unit, divisor in [('TB',10**12),('GB',10**9),('MB',10**6),('KB',10**3)]:
        if n >= divisor: return f'{n/divisor:.3g} {unit}'
    return f'{n} B'


def palette(settings=None):
    settings=settings or {}
    config=Path(os.getenv('XDG_CONFIG_HOME',Path.home()/'.config'))
    fg,bg,accent='#d6d8dc','#222428','#9aaaba'
    state=Path(os.getenv('XDG_STATE_HOME',Path.home()/'.local/state'))
    for p in [config/'omarchy/current/theme/colors.toml', state/'omarchy/current/theme/colors.toml', config/'flea/colors.toml']:
        try: content=p.read_text()
        except OSError: continue
        def get(name,default):
            m=re.search(r'^\s*'+name+r'\s*=\s*[\"\'](#[0-9a-fA-F]{6})[\"\']',content,re.M)
            return m.group(1) if m else default
        fg,bg,accent=get('foreground',fg),get('background',bg),get('accent',get('color4',accent))
    if settings.get('color_mode')=='mono':accent=fg
    elif settings.get('color_mode')=='custom' and re.fullmatch(r'#[0-9a-fA-F]{6}',str(settings.get('custom_color',''))):accent=settings['custom_color']
    return tuple(ImageColor.getrgb(v) for v in (fg,bg,accent))


@lru_cache(maxsize=64)
def font(size):
    for candidate in ['/usr/share/fonts/TTF/DejaVuSans.ttf','/usr/share/fonts/dejavu/DejaVuSans.ttf','/usr/share/fonts/liberation/LiberationSans-Regular.ttf']:
        try: return ImageFont.truetype(candidate,size)
        except OSError: pass
    return ImageFont.load_default(size=size)


def split_rect(parts, rect):
    """Binary area-proportional treemap, switching axis to keep shapes compact."""
    if len(parts)==1: return [(parts[0],rect)]
    x,y,w,h=rect; total=sum(p.size for p in parts)
    cut=min(range(1,len(parts)),key=lambda i:abs(sum(p.size for p in parts[:i])-total/2))
    ratio=sum(p.size for p in parts[:cut])/total
    if w>=h: a,b=(x,y,w*ratio,h),(x+w*ratio,y,w*(1-ratio),h)
    else: a,b=(x,y,w,h*ratio),(x,y+h*ratio,w,h*(1-ratio))
    return split_rect(parts[:cut],a)+split_rect(parts[cut:],b)


def render(drive, colors, language='uk', detail=False, settings=None, artwork=False):
    settings=settings or {}
    fg,bg,accent=colors
    W,H=640, (max(720,580+50*len(drive.parts)) if detail else 640)
    im=Image.new('RGBA',(W,H)); dr=ImageDraw.Draw(im)
    line=(*fg,255); soft=(*fg,205); track=(*fg,35); fill=(*accent,190); unknown=(*fg,110)
    def text(x,y,s,size=21,color=line,anchor='mm',contrast=False):
        dr.text((x,y),str(s),font=font(size),fill=color,anchor=anchor,stroke_width=2 if contrast else 0,stroke_fill=(*bg,230))
    def box(b,r=8,outline=line,width=3): dr.rounded_rectangle(tuple(map(round,b)),r,outline=outline,width=width)
    def hatch(mask):
        layer=Image.new('RGBA',im.size); draw=ImageDraw.Draw(layer)
        for x in range(-H,W+H,13): draw.line((x,0,x+H,H),fill=unknown,width=2)
        im.alpha_composite(Image.composite(layer,Image.new('RGBA',im.size),mask))
    def annulus(cx,cy,outer,inner,a,b,color):
        if b<=a:return
        count=max(2,int((b-a)/2)+1)
        angles=[math.radians(a+(b-a)*i/(count-1)) for i in range(count)]
        pts=[(cx+outer*math.cos(q),cy+outer*math.sin(q)) for q in angles]+[(cx+inner*math.cos(q),cy+inner*math.sin(q)) for q in reversed(angles)]
        if color is None:
            mask=Image.new('L',im.size); ImageDraw.Draw(mask).polygon(pts,fill=255); hatch(mask)
        else: dr.polygon(pts,fill=color)
    def circular(cx,cy,outer,inner):
        s=sum(p.size for p in drive.parts); a=-90
        if not s:return
        for p in drive.parts:
            span=360*p.size/s; gap=min(1.2,span*.17); lo,hi=a+gap,a+span-gap
            annulus(cx,cy,outer,inner,lo,hi,track)
            if p.used is None: annulus(cx,cy,outer,inner,lo,hi,None)
            elif p.used>0:
                if settings.get('circular_fill')=='radial':annulus(cx,cy,math.sqrt(inner*inner+p.used*(outer*outer-inner*inner)),inner,lo,hi,fill)
                else:annulus(cx,cy,outer,inner,lo,lo+(hi-lo)*p.used,fill)
            annulus(cx,cy,outer,inner,hi,min(a+span,hi+0.15),soft)
            if span>47 and settings.get('labels',True):
                theta=math.radians((lo+hi)/2); radius=(outer+inner)/2
                tx,ty=cx+radius*math.cos(theta),cy+radius*math.sin(theta)
                value='—' if p.used is None else f'{p.used:.0%}'
                text(tx,ty-15,p.label[:11],23,contrast=True)
                text(tx,ty+15,value,24,contrast=True)
            a+=span
    def rectangular(rect, vertical=False):
        if not drive.parts:return
        for p,(x,y,w,h) in split_rect(sorted(drive.parts,key=lambda p:-p.size),rect):
            gap=min(3,w*.18,h*.18); b=(round(x+gap),round(y+gap),round(x+w-gap),round(y+h-gap))
            if b[2]<=b[0] or b[3]<=b[1]:continue
            dr.rectangle(b,fill=track)
            if p.used is None:
                mask=Image.new('L',im.size); ImageDraw.Draw(mask).rectangle(b,fill=255); hatch(mask)
            elif p.used>0:
                if not vertical and settings.get('rect_fill')=='horizontal':dr.rectangle((b[0],b[1],round(b[0]+(b[2]-b[0])*p.used),b[3]),fill=fill)
                else:dr.rectangle((b[0],round(b[3]-(b[3]-b[1])*p.used),b[2],b[3]),fill=fill)
            if w>80 and h>59 and settings.get('labels',True):
                name=p.label[:max(3,int(w/13))]; text(x+w/2,y+h/2-14,name,22,contrast=True)
                text(x+w/2,y+h/2+14,('—' if p.used is None else f'{p.used:.0%}'),23,contrast=True)
    if drive.kind in ('HDD','USB HDD','FDD','DVD'):
        cx,cy=320,225; outer=160 if drive.kind!='DVD' else 180
        if drive.kind in ('HDD','USB HDD'):
            box((116,25,524,420),5)
            for x,y,sx,sy in [(116,25,1,1),(524,25,-1,1),(116,420,1,-1),(524,420,-1,-1)]:
                dr.line((x,y+sy*25,x+sx*25,y),fill=soft,width=3)
        elif drive.kind=='FDD':
            dr.line([(124,420),(124,120),(219,25),(516,25),(516,420),(124,420)],fill=line,width=3,joint='curve')
        dr.ellipse((cx-outer-7,cy-outer-7,cx+outer+7,cy+outer+7),outline=line,width=3)
        circular(cx,cy,outer,44 if drive.kind!='DVD' else 66)
        dr.ellipse((cx-32,cy-32,cx+32,cy+32),outline=line,width=3)
        dr.ellipse((cx-7,cy-7,cx+7,cy+7),fill=soft)
    elif drive.kind=='M.2 SSD':
        dr.line([(175,25),(284,25),(284,38),(298,49),(342,49),(356,38),(356,25),(465,25),(465,420),(238,420),(238,390),(218,390),(218,420),(175,420),(175,25)],fill=line,width=3,joint='curve')
        box((190,65,450,365),5,soft,2); rectangular((197,72,246,286))
        for x in range(256,455,15): dr.line((x,390,x,417),fill=soft,width=3)
    elif drive.kind in ('USB', 'USB Flash'):
        box((230,25,410,345),5); rectangular((242,40,156,290), vertical=True); box((246,345,394,420),2)
        for x in (269,343): box((x,369,x+28,390),2,soft,3)
    elif drive.kind=='SD':
        dr.line([(175,420),(175,110),(260,25),(465,25),(465,420),(175,420)],fill=line,width=3,joint='curve'); rectangular((194,119,252,281))
    else:
        box((132,25,508,420),25); box((149,42,491,373),13,soft,2); rectangular((158,51,316,313))
    if artwork:
        return im.crop((0, 0, 640, 440))
    text(320,451,f'{drive.kind}  ·  {human(drive.size)}',32)
    if detail or settings.get('show_model',False):text(320,487,drive.model[:43],21,soft)
    if detail:
        for i,p in enumerate(drive.parts):
            y=530+i*50
            name=p.label if p.label!='—' else ('Нерозподілено' if language=='uk' else 'Unallocated')
            text(40,y,name[:23],18,line,'lm'); text(600,y,human(p.size)+'  ·  '+('—' if p.used is None else f'{p.used:.0%}'),18,line,'rm')
            dr.rectangle((40,y+15,600,y+19),fill=track)
            if p.used is not None: dr.rectangle((40,y+15,40+560*p.used,y+19),fill=fill)
    else:
        # Fit the artwork to the thumbnail rather than wasting a large square margin.
        # Preserve aspect ratio and transparency; sizes control padding, not Flea's tile size.
        bounds=im.getbbox()
        if bounds:
            crop=im.crop(bounds)
            max_side={'compact':440,'normal':530,'large':600}.get(settings.get('scale','large'),600)
            factor=max_side/max(crop.size)
            crop=crop.resize((max(1,round(crop.width*factor)),max(1,round(crop.height*factor))),Image.Resampling.LANCZOS)
            canvas=Image.new('RGBA',(640,640));canvas.alpha_composite(crop,((640-crop.width)//2,(640-crop.height)//2))
            return canvas
    return im


def render_partition(part,colors,language='uk',settings=None):
    settings=settings or {};fg,bg,accent=colors
    im=Image.new('RGBA',(640,640));d=ImageDraw.Draw(im)
    line=(*fg,255);soft=(*fg,205);track=(*fg,32);fill=(*accent,200)
    def center(y,t,size,color=line):d.text((320,y),t,font=font(size),fill=color,anchor='mm')
    name=part.label if part.label!='—' else ('Нерозподілено' if language=='uk' else 'Unallocated')
    size=42
    while d.textlength(name,font=font(size))>550 and size>20:size-=2
    center(100,name,size)
    center(154,human(part.size),32,soft)
    # One large capacity meter; unknown is explicitly hatched.
    d.rounded_rectangle((70,217,570,410),radius=12,outline=line,width=4)
    inner=(83,230,557,397);d.rectangle(inner,fill=track)
    if part.used is None:
        mask=Image.new('L',im.size);ImageDraw.Draw(mask).rectangle(inner,fill=255)
        layer=Image.new('RGBA',im.size);ld=ImageDraw.Draw(layer)
        for x in range(-640,1280,18):ld.line((x,0,x+640,640),fill=(*fg,100),width=3)
        im.alpha_composite(Image.composite(layer,Image.new('RGBA',im.size),mask))
    elif part.used>0:
        x0,y0,x1,y1=inner
        if settings.get('rect_fill')=='horizontal':d.rectangle((x0,y0,round(x0+(x1-x0)*part.used),y1),fill=fill)
        else:d.rectangle((x0,round(y1-(y1-y0)*part.used),x1,y1),fill=fill)
    value='—' if part.used is None else f'{part.used:.0%}'
    d.text((320,313),value,font=font(71),fill=line,anchor='mm',stroke_width=4,stroke_fill=(*bg,230))
    if part.used is None:status='Невідомо' if language=='uk' else 'Unknown'
    else:status='Зайнято' if language=='uk' else 'Used'
    center(453,status,30)
    # Partition bytes describe allocated space, not exact filesystem capacity.
    center(500,part.fstype or '—',23,soft)
    center(539,('Доступний' if language=='uk' else 'Mounted') if part.mount else ('Не змонтовано' if language=='uk' else 'Not mounted'),25,soft)
    return im


def root_dir():
    return Path(os.getenv('FLEA_STORAGE_ROOT',str(Path(os.getenv('XDG_CACHE_HOME',Path.home()/'.cache'))/'flea-storage'))).absolute()


def safe_name(s): return re.sub(r'[^\w .-]+','_',s).strip(' .')[:80] or 'disk'


def save_png(img,path):
    import io
    buf=io.BytesIO(); img.save(buf,format='PNG'); data=buf.getvalue()
    if path.exists() and not path.is_symlink() and path.read_bytes()==data:return
    tmp=path.with_suffix('.tmp');tmp.write_bytes(data);os.replace(tmp,path)


def overview_name(d):
    return f'{d.kind} - {safe_name(d.name)}.png'


def partition_name(p):
    label=p.label if p.label!='—' else 'Unallocated'
    return f'{safe_name(label)} - {safe_name(p.name)}.png'


def clean_generated(folder,previous,live):
    for name in previous-live:
        if not isinstance(name,str) or Path(name).name!=name or not name.endswith('.png'):continue
        p=folder/name
        if p.is_file() and not p.is_symlink():p.unlink()


def refresh(root,language='uk',drives=None,settings=None):
    settings=settings or {}
    drives=inventory() if drives is None else drives
    overview=root/'overview'; details=root/'drives';overview.mkdir(parents=True,exist_ok=True);details.mkdir(parents=True,exist_ok=True)
    colors=palette(settings);rows=[{'id':'overview','label':'Огляд' if language=='uk' else 'Overview','glyph':'drive','opens':str(overview)}]
    live=set();detail_live={};index=root/'generated.json'
    try:
        state=json.loads(index.read_text())
        if isinstance(state,list):state={'overview':state,'details':{}}
    except (OSError,ValueError,TypeError):state={}
    if not isinstance(state,dict):state={}
    for d in drives:
        key=safe_name(d.name);name=overview_name(d);live.add(name)
        card=render(d,colors,language,settings=settings)
        save_png(card,overview/name)
        folder=details/key;folder.mkdir(exist_ok=True)
        save_png(card,folder/'00 - Overview.png')
        generated={'00 - Overview.png'};detail_live[key]=generated
        rows.append({'id':key,'label':f'{d.kind} · {human(d.size)}','glyph':'drive','opens':str(folder)})
        for p in d.parts:
            name=partition_name(p);generated.add(name)
            save_png(render_partition(p,colors,language,settings),folder/name)
            # v0.1 generated a direct link instead of a card. Only remove links that
            # match this partition's actual mounted path; leave unrelated links alone.
            old=folder/f'{safe_name(p.label)} - {safe_name(p.name)}'
            if p.mount and old.is_symlink() and os.readlink(old)==p.mount:old.unlink()
            if settings.get('sidebar_partitions',False) and p.mount:
                rows.append({'id':f'{key}-{p.name}','label':f'↳ {p.label} · {p.used:.0%}' if p.used is not None else f'↳ {p.label}','glyph':'folder','opens':p.mount})
    prior_details=state.get('details',{})
    if not isinstance(prior_details,dict):prior_details={}
    for key,generated in detail_live.items():
        clean_generated(details/key,set(prior_details.get(key,[])),generated)
    clean_generated(overview,set(state.get('overview',[])),live)
    tmp=index.with_suffix('.tmp');tmp.write_text(json.dumps({'overview':sorted(live),'details':{**prior_details,**{k:sorted(v) for k,v in detail_live.items()}}}));os.replace(tmp,index)
    return rows[:64]


def navigation_target(root,selected,drives):
    """Only previously generated PNG paths can navigate, using fresh mount information."""
    path=Path(selected)
    if not path.is_absolute():return None
    for d in drives:
        folder=root/'drives'/safe_name(d.name)
        if path==root/'overview'/overview_name(d):return folder
        if path==folder/'00 - Overview.png':return root/'overview'
        for p in d.parts:
            if path==folder/partition_name(p):
                if not p.mount:raise ValueError('Розділ не змонтовано / Partition is not mounted.')
                return Path(p.mount)
    return None


def open_storage(root,paths):
    if len(paths)!=1:raise ValueError('Select one Storage card.')
    target=navigation_target(root,paths[0],inventory())
    if target is None or not target.is_dir():raise ValueError('Storage card or mount unavailable.')
    # Flea's CLI opens a native window for a path. Detach from plugin protocol streams.
    subprocess.Popen(['flea',str(target)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)


def emit(obj):print(json.dumps(obj,ensure_ascii=False),flush=True)


def main():
    from native import refresh_native, list_entries
    parser=argparse.ArgumentParser();parser.add_argument('--generate',action='store_true');parser.add_argument('--inventory',action='store_true');parser.add_argument('--output',type=Path);args=parser.parse_args()
    root=args.output.absolute() if args.output else root_dir()
    if args.inventory:print(json.dumps([asdict(d) for d in inventory()],ensure_ascii=False,indent=2));return
    if args.generate:
        pages, rows = refresh_native(root)
        emit({'rows': rows, 'pages': str(root/'pages.json')});return
    settings={};language='uk'
    for line in sys.stdin:
        try:
            msg=json.loads(line);op=msg.get('op')
            if op=='hello':settings=msg.get('settings',{});language=settings.get('language','uk');emit({'op':'ready','protocolVersion':1})
            elif op=='settings':settings.update(msg.get('settings',{}));language=settings.get('language',language);refresh_native(root,settings);emit({'op':'done'})
            elif op=='section':emit({'op':'section','rows':refresh_native(root,settings)[1]})
            elif op=='list':emit({'op':'list','entries':list_entries(root,msg.get('path','/'),settings)})
            elif op=='run' and msg.get('action')=='open-storage':open_storage(root,msg.get('paths',[]));emit({'op':'done'})
            elif op=='cancel':break
            else:emit({'op':'error','message':'Unsupported operation'})
        except Exception as e:emit({'op':'error','message':str(e)[:300]})

if __name__=='__main__':main()
