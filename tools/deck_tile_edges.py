"""Compare diagnostic edge signs to repeated 128px regions in a 720p Deck frame."""
import re
import sys
import numpy as np
from PIL import Image


def scores(signs, cells):
    if not re.fullmatch('[a-f0-9]{256}', signs):
        raise ValueError('Expected one 32x32 channel')
    a = np.unpackbits(np.frombuffer(bytes.fromhex(signs), dtype=np.uint8)).reshape(32,32)
    a = a[1:-1,1:-1].astype(float)
    if a.std() == 0:
        return None
    a = (a - a.mean()) / a.std()
    b = (np.asarray(cells) > 0).astype(float)
    if b.ndim != 3 or b.shape[1:] != (128,128):
        raise ValueError('Expected 128x128 cells')
    corr = np.fft.ifft2(np.fft.fft2(b) * np.fft.fft2(a, s=(128,128), axes=(-2,-1)).conj()).real
    return np.max(np.abs(corr), axis=(1,2)) * 2 / a.size


def regions(path):
    im = np.asarray(Image.open(path).convert('L'), dtype=float)
    if im.shape != (800,1280):
        raise ValueError('Expected letterboxed Deck frame')
    im = im[40:760]
    edge = 4*im - sum(np.roll(im,i,axis=j) for j in (0,1) for i in (-1,1))
    return [edge[y:y+128,x:x+128] for y in range(0,720,240) for x in range(0,1280,256)]


if __name__ == '__main__':
    from pathlib import Path
    frames = [regions(p) for p in sys.argv[2:]]
    for line in Path(sys.argv[1]).read_text(errors='replace').splitlines():
        if line.startswith('TileEdges '):
            label, raw = line.split(' signs=')
            if len(raw) != 1024:
                raise ValueError('Incomplete trace')
            for channel in range(4):
                values = [scores(raw[channel*256:(channel+1)*256], f) for f in frames]
                if values and values[0] is not None:
                    print(label, channel, [round(float(np.median(v)), 3) for v in values])

