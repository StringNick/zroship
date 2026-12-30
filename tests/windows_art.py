"""Small deterministic Windows installer artwork, without an imaging dependency."""
import struct
import zlib


def png(n):
    def chunk(kind, data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',n,n,8,2,0,0,0))+
            chunk(b'IDAT',zlib.compress((b'\x00'+b'\x99\x77\x55'*n)*n))+chunk(b'IEND',b''))


def bitmap(width, height):
    pixels = b'\x33\x66\xcc' * width + b'\0' * (-width * 3 % 4)
    return struct.pack('<IiiHHIIiiII', 40, width, height, 1, 24, 0, len(pixels)*height, 0, 0, 0, 0) + pixels * height


def write(root):
    art = root / 'art'
    art.mkdir()
    for size in (44, 50, 150):
        (art/f'logo{size}.png').write_bytes(png(size))
    for key, width, height in [('welcome', 164, 314), ('header', 150, 57)]:
        raw = bitmap(width, height)
        (art/f'{key}.bmp').write_bytes(struct.pack('<2sIII', b'BM', 14+len(raw), 0, 54) + raw)
    def icon(n):
        img = bitmap(n, n)
        return img[:8]+struct.pack('<I',n*2)+img[12:]+bytes(((n+31)//32)*4*n)
    images = [(n,icon(n)) for n in (16,32,48)]
    data = struct.pack('<HHH',0,1,len(images))
    offset = 6+16*len(images)
    for n, raw in images:
        data += struct.pack('<BBBBHHII', n,n,0,0,1,24,len(raw),offset)
        offset += len(raw)
    (art/'icon.ico').write_bytes(data + b''.join(raw for n,raw in images))
