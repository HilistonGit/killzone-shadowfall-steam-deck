"""Compare trusted local x64 v7 graphics metadata, never mutate an existing cache."""
import struct


def canonical_graphics_meta(raw):
    """Linux GCC x64, shader binary 8. Keep live resources and walker code byte-exact."""
    data = bytearray(raw)

    def word(at):
        if at < 0 or at + 8 > len(data):
            raise ValueError('Truncated metadata')
        return struct.unpack_from('<Q', data, at)[0]

    def clear(start, end):
        if not 0 <= start <= end <= len(data):
            raise ValueError('Invalid metadata range')
        data[start:end] = bytes(end-start)

    if data[:8] != struct.pack('<II', 7, 8) or word(316) != 128 or set(data[324:452])-set(b'01'):
        raise ValueError('Unexpected Linux v7 specialization')
    pos = 452
    fetch = word(pos)
    pos += 8
    if fetch:
        if fetch != 40:
            raise ValueError('Unexpected fetch ABI')
        pos += 6
        pos += 8 + word(pos)*9
    for stride in (12, 12, 24, 8):
        pos += 8 + word(pos)*stride
    samplers = word(pos)
    pos += 8
    if samplers > 16 or len(data) < pos + samplers + 6376:
        raise ValueError('Invalid sampler count or truncated info')
    for i in range(pos, pos+samplers):
        data[i] &= 3  # force_unnormalized and force_degamma
    pos += samplers
    for offset, capacity, stride in ((0,40,40),(1608,64,64),(5712,16,36),(6296,8,2)):
        end = pos+offset+capacity*stride
        count = word(end)
        if count > capacity:
            raise ValueError('Invalid inline resource count')
        clear(pos+offset+count*stride, end)
    clear(pos+6332, pos+6336)  # alignment before pgm_hash
    clear(pos+6364, pos+6368)  # tail after uses_dma
    flat = word(pos+6368)
    srt = pos+6376+4*flat
    if srt+24+word(srt+8) != len(data) or word(srt+16) & 0xffffffff != flat:
        raise ValueError('Walker extent or flat size mismatch')
    clear(pos+6376, srt)  # repopulated by RefreshFlatBuf before guest use
    clear(srt, srt+8)  # walker address is assigned on load
    clear(srt+20, srt+24)
    return bytes(data)

