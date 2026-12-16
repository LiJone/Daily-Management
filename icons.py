"""统一的线条图标与独立应用图标，无网络字体依赖。"""
from pathlib import Path
from PIL import Image, ImageDraw


def draw_icon(name: str, color: str = '#536258', size: int = 24) -> Image.Image:
    scale = 4
    image = Image.new('RGBA', (24 * scale, 24 * scale))
    d = ImageDraw.Draw(image)
    def line(points, width=1.7):
        d.line([(int(x * scale), int(y * scale)) for x, y in points], fill=color, width=int(width * scale), joint='curve')
    def box(rect, radius=2, fill=None):
        d.rounded_rectangle(tuple(int(v * scale) for v in rect), radius=radius * scale,
                            outline=color if fill is None else None, fill=fill, width=6)
    def circle(rect):
        d.ellipse(tuple(int(v * scale) for v in rect), outline=color, width=6)
    if name == 'overview':
        for rect in [(3, 3, 10, 10), (14, 3, 21, 10), (3, 14, 10, 21), (14, 14, 21, 21)]:
            box(rect)
    elif name == 'settings':
        for x, y in [(6, 8), (12, 16), (18, 10)]:
            line([(x, 3), (x, 21)])
            box((x-2, y-2, x+2, y+2), 1, color)
    elif name == 'history':
        circle((4, 4, 21, 21)); line([(12, 7), (12, 13), (16, 15)])
        line([(2, 4), (2, 10), (7, 10)])
    elif name == 'play':
        d.polygon([(8*scale, 5*scale), (20*scale, 12*scale), (8*scale, 19*scale)], fill=color)
    elif name == 'stop':
        box((6, 6, 18, 18), 2, color)
    elif name == 'check':
        line([(5, 12), (10, 17), (20, 6)], 2)
    elif name == 'shield':
        line([(12, 3), (20, 6), (19, 15), (12, 21), (5, 15), (4, 6), (12, 3)])
        line([(8, 11), (11, 14), (16, 9)])
    elif name == 'folder':
        line([(3, 19), (3, 6), (9, 6), (11, 9), (21, 9), (21, 19), (3, 19)])
    elif name == 'download':
        line([(12, 3), (12, 16), (7, 11)]); line([(12, 16), (17, 11)])
        line([(4, 16), (4, 21), (20, 21), (20, 16)])
    elif name == 'refresh':
        d.arc((4*scale, 4*scale, 20*scale, 20*scale), 30, 320, fill=color, width=6)
        line([(19, 3), (20, 8), (15, 7)])
    elif name == 'monitor':
        box((3, 4, 21, 17)); line([(12, 17), (12, 21)]); line([(8, 21), (16, 21)])
    elif name == 'queue':
        for y in [6, 12, 18]:
            box((3, y-1, 5, y+1), 0, color); line([(9, y), (21, y)])
    elif name == 'clock':
        circle((3, 3, 21, 21)); line([(12, 6), (12, 12), (16, 14)])
    elif name == 'spark':
        line([(12, 2), (14.5, 9.5), (22, 12), (14.5, 14.5), (12, 22), (9.5, 14.5), (2, 12), (9.5, 9.5), (12, 2)])
    elif name == 'rail':
        box((5, 3, 19, 17), 4); line([(5, 10), (19, 10)]); line([(8, 17), (5, 22)]); line([(16, 17), (19, 22)])
        circle((8, 12, 10, 14)); circle((14, 12, 16, 14))
    elif name == 'zenless':
        line([(5, 5), (19, 5), (6, 19), (20, 19)], 2.4); line([(9, 12), (16, 12)], 1.6)
    elif name == 'leaf':
        line([(5, 20), (18, 6)]); d.arc((4*scale, 3*scale, 21*scale, 20*scale), 0, 280, fill=color, width=6)
    elif name == 'arrow':
        line([(4, 12), (20, 12), (14, 6)]); line([(20, 12), (14, 18)])
    elif name == 'up':
        line([(6, 14), (12, 8), (18, 14)], 2)
    elif name == 'down':
        line([(6, 10), (12, 16), (18, 10)], 2)
    elif name == 'info':
        circle((3, 3, 21, 21)); line([(12, 10), (12, 17)]); box((11.3, 6, 12.7, 7.4), 0, color)
    else:
        circle((4, 4, 20, 20))
    return image.resize((size, size), Image.Resampling.LANCZOS)


def brand(size=256):
    im = Image.new('RGBA', (256, 256))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((8, 8, 248, 248), radius=64, fill='#0C7165')
    d.arc((48, 48, 208, 208), 35, 307, fill='#D1F4E5', width=13)
    d.polygon([(112, 81), (174, 128), (112, 175)], fill='white')
    d.ellipse((191, 79, 213, 101), fill='#B9E5A2')
    return im.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == '__main__':
    folder = Path(__file__).parent / 'assets'
    folder.mkdir(exist_ok=True)
    brand(256).save(folder / 'app.png')
    brand(256).save(folder / 'app.ico', sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
