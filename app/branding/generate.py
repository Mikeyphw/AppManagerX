# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate reviewed robot SVG Android resources (offline; no Gradle dependency)."""
import argparse
import copy
import re
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parent / 'src/main/res'
A = 'http://schemas.android.com/apk/res/android'
B = 'http://schemas.android.com/aapt'
S = '{http://www.w3.org/2000/svg}'
ET.register_namespace('android', A)
ET.register_namespace('aapt', B)


def attr(e, **values):
    for k, v in values.items():
        e.set('{' + A + '}' + k, str(v))
    return e


def rect(x, y, w, h, r):
    if r == 0:
        return f'M{x} {y} H{x+w} V{y+h} H{x} Z'
    return (f'M{x+r} {y} H{x+w-r} A{r} {r} 0 0 1 {x+w} {y+r} '
            f'V{y+h-r} A{r} {r} 0 0 1 {x+w-r} {y+h} H{x+r} '
            f'A{r} {r} 0 0 1 {x} {y+h-r} V{y+r} A{r} {r} 0 0 1 {x+r} {y} Z')


def vector(w, h, dw, dh):
    return attr(ET.Element('vector'), width=f'{dw}dp', height=f'{dh}dp',
                viewportWidth=w, viewportHeight=h)


def convert(source, parent, gradients, inherited=None):
    tag = source.tag.removeprefix(S)
    if tag in ('title', 'defs'):
        return
    style = dict(inherited or {})
    for k in ('fill', 'stroke', 'stroke-width', 'stroke-opacity', 'fill-opacity',
              'stroke-linecap', 'stroke-linejoin', 'fill-rule'):
        if k in source.attrib:
            style[k] = source.attrib[k]
    if tag in ('svg', 'g'):
        group = parent
        if 'transform' in source.attrib:
            m = re.fullmatch(r'translate\(([\d.]+) ([\d.]+)\) scale\(([\d.]+)\)', source.attrib['transform'])
            if m is None:
                raise ValueError('Unsupported transform')
            x, y, scale = m.groups()
            group = attr(ET.SubElement(parent, 'group'), translateX=x, translateY=y,
                         scaleX=scale, scaleY=scale)
        for child in source:
            convert(child, group, gradients, style)
        return
    if tag == 'path':
        d = source.attrib['d']
    elif tag == 'rect':
        x, y, w, h, r = (float(source.get(k, '0')) for k in ('x', 'y', 'width', 'height', 'rx'))
        d = rect(x, y, w, h, r)
    elif tag == 'circle':
        x, y, r = (float(source.attrib[k]) for k in ('cx', 'cy', 'r'))
        d = f'M{x-r} {y} A{r} {r} 0 1 0 {x+r} {y} A{r} {r} 0 1 0 {x-r} {y} Z'
    else:
        raise ValueError(f'Unsupported SVG element {tag}')
    e = attr(ET.SubElement(parent, 'path'), pathData=d)
    fill = style.get('fill', '#000000')
    # SVG default fill is black, but open antenna strokes must not acquire a fill.
    if fill.startswith('url('):
        g, bounds = gradients[fill[5:-1]]
        x, y, w, h = bounds
        a = ET.SubElement(e, '{' + B + '}attr', {'name': 'android:fillColor'})
        grad = attr(ET.SubElement(a, 'gradient'), type='linear',
                    startX=x+float(g.get('x1', '0'))*w, startY=y+float(g.get('y1', '0'))*h,
                    endX=x+float(g.get('x2', '1'))*w, endY=y+float(g.get('y2', '0'))*h)
        for stop in g:
            attr(ET.SubElement(grad, 'item'), offset=stop.get('offset', '0'), color=stop.attrib['stop-color'])
    else:
        attr(e, fillColor='#00000000' if fill == 'none' else fill)
    for src, dst in (('stroke', 'strokeColor'), ('stroke-width', 'strokeWidth'),
                     ('stroke-opacity', 'strokeAlpha'), ('fill-opacity', 'fillAlpha'),
                     ('stroke-linecap', 'strokeLineCap'), ('stroke-linejoin', 'strokeLineJoin')):
        if src in style:
            attr(e, **{dst: style[src]})
    if style.get('fill-rule') == 'evenodd':
        attr(e, fillType='evenOdd')


def write(path, node):
    ET.indent(node, space='    ')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'<!-- Generated from app/branding SVGs; do not hand edit. -->\n' + ET.tostring(node, encoding='utf-8') + b'\n')


def generate(res):
    icon = ET.parse(HERE / 'app-icon.svg').getroot()
    status = ET.parse(HERE / 'status-bar-icon.svg').getroot()
    splash = ET.parse(HERE / 'splash.svg').getroot()
    ig = {'bg': (icon.find(S+'defs/'+S+'linearGradient'), (0, 0, 108, 108))}
    sg = {'bg': (splash.find(S+'defs/'+S+'linearGradient'), (0, 0, 1080, 1920))}
    bg = vector(108, 108, 108, 108)
    for child in icon:
        if child.tag in (S+'rect', S+'circle'):
            child = copy.deepcopy(child)
            if child.tag == S+'rect':
                child.set('rx', '0')  # adaptive mask supplies the outer shape
            convert(child, bg, ig)
    write(res/'drawable/ic_amx_launcher_background.xml', bg)
    fg = vector(108, 108, 108, 108)
    for child in icon.findall(S+'g'):
        convert(child, fg, ig)
    write(res/'drawable/ic_launcher_foreground.xml', fg)
    small = vector(24, 24, 24, 24)
    convert(status, small, {})
    write(res/'drawable-anydpi-v24/ic_default_notification.xml', small)
    mono = vector(108, 108, 108, 108)
    group = attr(ET.SubElement(mono, 'group'), scaleX=2.5, scaleY=2.5, translateX=24, translateY=24)
    convert(status, group, {})
    write(res/'drawable/ic_amx_launcher_monochrome.xml', mono)
    for name in ('ic_launcher', 'ic_launcher_round'):
        adaptive = ET.Element('adaptive-icon')
        for tag, value in [('background','@drawable/ic_amx_launcher_background'),
                           ('foreground','@drawable/ic_launcher_foreground'),
                           ('monochrome','@drawable/ic_amx_launcher_monochrome')]:
            attr(ET.SubElement(adaptive, tag), drawable=value)
        write(res/f'mipmap-anydpi-v26/{name}.xml', adaptive)
    # System splash accepts a centered icon, not an arbitrary full-screen scene.
    logo = vector(108, 108, 108, 108)
    for child in icon.findall(S+'g'):
        convert(child, logo, ig)
    write(res/'drawable/ic_splash_logo.xml', logo)
    artwork = vector(1080, 1920, 270, 480)
    convert(splash, artwork, sg)
    write(res/'drawable-anydpi-v24/ic_amx_splash_artwork.xml', artwork)


def generate_legacy(res):
    """Render legacy resources from the same source (requires CairoSVG and Pillow)."""
    import io

    import cairosvg
    from PIL import Image, ImageChops, ImageDraw

    for p in sorted(res.glob('mipmap-*/ic_launcher*.png')):
        if p.stem not in ('ic_launcher', 'ic_launcher_round'):
            continue
        with Image.open(p) as old:
            w, h = old.size
        raw = cairosvg.svg2png(url=str(HERE/'app-icon.svg'), output_width=w, output_height=h)
        if p.stem.endswith('_round'):
            image = Image.open(io.BytesIO(raw)).convert('RGBA')
            alpha = Image.new('L', (w, h))
            ImageDraw.Draw(alpha).ellipse((0, 0, w-1, h-1), fill=255)
            image.putalpha(ImageChops.multiply(image.getchannel('A'), alpha))
            image.save(p)
        else:
            p.write_bytes(raw)
    for p in sorted(res.glob('drawable-*/ic_default_notification.png')):
        with Image.open(p) as old:
            w, h = old.size
        p.write_bytes(cairosvg.svg2png(url=str(HERE/'status-bar-icon.svg'), output_width=w, output_height=h))
    (res.parent/'ic_launcher-playstore.png').write_bytes(cairosvg.svg2png(
        url=str(HERE/'app-icon.svg'), output_width=512, output_height=512))
    legacy = res/'drawable-nodpi/ic_amx_splash_artwork.png'
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_bytes(cairosvg.svg2png(url=str(HERE/'splash.svg')))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--res', type=Path, default=RES)
    parser.add_argument('--legacy', action='store_true')
    args = parser.parse_args()
    generate(args.res)
    if args.legacy:
        generate_legacy(args.res)
