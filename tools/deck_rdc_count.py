"""Count Vulkan Present chunks in a completed RenderDoc 1.47/v32 LZ4 capture."""
import argparse
import ctypes
import ctypes.util
from collections import Counter
import json
import struct
from pathlib import Path


class Blocks:
    def __init__(self, stream, packed):
        self.stream = stream
        self.end = stream.tell() + packed
        self.start = 0
        self.data = b''
        self.codec = ctypes.CDLL(ctypes.util.find_library('lz4') or 'liblz4.so.1')
        self.decode = self.codec.LZ4_decompress_safe_usingDict
        self.decode.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int,
                                ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        self.buffer = ctypes.create_string_buffer(1024 * 1024)

    def advance(self):
        if self.stream.tell() + 4 > self.end:
            raise ValueError('truncated LZ4 frame section')
        size, = struct.unpack('<I', self.stream.read(4))
        if not 0 < size <= 1052704 or self.stream.tell() + size > self.end:
            raise ValueError('invalid LZ4 block length')
        packed = self.stream.read(size)
        history = self.data[-65536:]
        length = self.decode(packed, self.buffer, len(packed), len(self.buffer), history, len(history))
        if length <= 0:
            raise ValueError('invalid LZ4 data')
        self.start += len(self.data)
        self.data = self.buffer.raw[:length]

    def integer(self, offset, size):
        while offset >= self.start + len(self.data):
            self.advance()
        i = offset - self.start
        raw = self.data[i:i + size]
        if len(raw) < size:
            self.advance()
            raw += self.data[:size-len(raw)]
        return int.from_bytes(raw, 'little')


    def read_range(self, offset, length):
        data = bytearray()
        while len(data) < length:
            while offset >= self.start + len(self.data):
                self.advance()
            i = offset - self.start
            take = min(length - len(data), len(self.data) - i)
            data.extend(self.data[i:i + take])
            offset += take
        return data


def shader_features(payload):
    start = payload.find(b'\x03\x02\x23\x07')
    if start < 0:
        raise ValueError('missing SPIR-V in vkCreateShaderModule')
    extensions = set()
    capabilities = set()
    offset = start + 20
    # The module declaration orders capabilities, extensions and imports before its memory model.
    while offset + 4 <= len(payload):
        word, = struct.unpack_from('<I', payload, offset)
        opcode, length = word & 65535, (word >> 16) * 4
        if length < 4 or offset + length > len(payload):
            raise ValueError('invalid SPIR-V instruction')
        if opcode == 14:
            return extensions, capabilities
        if opcode == 17:
            capabilities.add(struct.unpack_from('<I', payload, offset + 4)[0])
        if opcode in (10, 11):
            begin = offset + (8 if opcode == 11 else 4)
            name = payload[begin:offset+length].split(b'\0', 1)[0].decode('ascii')
            extensions.add(name)
        offset += length
    raise ValueError('missing SPIR-V memory model')


def scan(path, shaders=False, addresses=False, present_window=None):
    with path.open('rb') as f:
        magic, version, header = struct.unpack('<8sII', f.read(16))
        if magic != b'RDOC\0\0\0\0' or version != 0x102:
            raise ValueError('unsupported RDC header')
        f.seek(header)
        marker, section, packed, total, version, flags, name_len = struct.unpack('<IIQQQII', f.read(40))
        if (marker, section, version, flags) != (0, 1, 32, 2) or not 0 < name_len < 256:
            raise ValueError('expected Vulkan v32 LZ4 frame section')
        f.seek(name_len, 1)
        blocks = Blocks(f, packed)
        if not packed or blocks.end > path.stat().st_size:
            raise ValueError('unfinished frame section')
        offset = count = presents = 0
        last = None
        present_ticks = []
        longest_calls = {}
        call_limit_ns = 100_000_000
        frame_stream_bytes = None
        progress_bins = {}
        window_calls, window_bytes = Counter(), Counter()
        mapped_writes = Counter()
        descriptor_payloads = set()
        modules = 0
        bytes_by_type = Counter()
        largest = []
        legacy_bindings = Counter()
        allocated_before_present = 0
        streamed_host_bytes = streamed_host_blocks = 0
        memory_allocations = opaque_allocations = 0
        opaque_type = struct.pack("<BI", 1, 1000257003) * 2
        extensions, capabilities = Counter(), Counter()
        while offset < total:
            bits = blocks.integer(offset, 4)
            last = bits & 0xffff
            if not last or bits >> 21:
                raise ValueError(f'invalid chunk at {offset}')
            offset += 4
            if bits & 0x10000:
                offset += 4 + blocks.integer(offset, 4) * 8
            if frame_stream_bytes and bits & 0xc0000 == 0xc0000:
                duration_offset = offset + (8 if bits & 0x20000 else 0)
                duration_ns = blocks.integer(duration_offset, 8)
                if duration_ns >= call_limit_ns:
                    calls = longest_calls.setdefault(presents + 1, [])
                    calls.append((duration_ns, last, blocks.integer(duration_offset + 8, 8)))
                    calls.sort(reverse=True)
                    del calls[5:]
            if last == 1139:
                timestamp_offset = offset + ((bits >> 17) & 3).bit_count() * 8
                present_ticks.append(blocks.integer(timestamp_offset, 8) if bits & 0x80000 else None)
            offset += ((bits >> 17) & 7).bit_count() * 8
            width = 8 if bits & 0x100000 else 4
            length = blocks.integer(offset, width)
            if addresses and last == 3 and length >= 21:
                kind, resource_id, sparse, content_size = struct.unpack(
                    "<IQBQ", blocks.read_range(offset + width, 21))
                if kind == 5 and sparse == 0 and content_size >= 2 * 1024 * 1024:
                    if content_size > length:
                        raise ValueError("Invalid initial device memory size")
                    streamed_host_bytes += content_size
                    streamed_host_blocks += 1
            if addresses and last == 1003:
                # v32 encodes both the nullable pNext type and its present structure's sType.
                payload = blocks.read_range(offset + width, length)
                size, index, allocator, resource = struct.unpack_from("<QIBQ", payload, len(payload) - 21)
                if allocator or not size or index >= 32 or not resource:
                    raise ValueError("Unexpected Vulkan v32 allocation layout")
                if not presents:
                    allocated_before_present += size
                bytes_by_type[index] += size
                largest = sorted([*largest, (size, index, resource)], reverse=True)[:10]
                memory_allocations += 1
                opaque_allocations += opaque_type in payload
            if addresses and last in (1042, 1043):
                payload = blocks.read_range(offset + width, length)
                if len(payload) != 32:
                    raise ValueError("Unexpected Vulkan v32 single memory bind layout")
                device, obj, memory, bind_offset = struct.unpack("<4Q", payload)
                legacy_bindings[memory, last] += 1
            if shaders and last == 1019:
                names, caps = shader_features(blocks.read_range(offset + width, length))
                extensions.update(names)
                capabilities.update(caps)
                modules += 1
            if last == 1098 and present_window and present_window[0] <= presents < present_window[1]:
                descriptor_payloads.add(bytes(blocks.read_range(offset + width, length)))
            if last == 1152 and present_window and present_window[0] <= presents < present_window[1]:
                header = blocks.read_range(offset + width, 41)
                _, nr, stype, pnext, memory, begin, size = struct.unpack("<QIIBQQQ", header)
                if (nr, stype, pnext) != (1, 6, 0) or not size or size > length:
                    raise ValueError("Unsupported mapped range layout")
                mapped_writes[memory, begin, size] += 1
            offset = (offset + width + length + 63) & ~63
            if frame_stream_bytes and offset >= total - frame_stream_bytes:
                percent = 85 + (offset - total + frame_stream_bytes) * 15 // frame_stream_bytes
                if percent not in progress_bins:
                    progress_bins[percent] = dict(previous_presents=presents, chunk_index=count)
            if last == 5:
                frame_stream_bytes = total - offset
            count += 1
            if present_window and present_window[0] <= presents < present_window[1]:
                window_calls[last] += 1
                window_bytes[last] += length
            presents += last == 1139
        blocks.integer(total - 1, 1)
        if offset != total or last != 6 or f.tell() != blocks.end or blocks.start + len(blocks.data) != total:
            raise ValueError('frame section did not terminate cleanly')
        result = dict(longest_calls=longest_calls, present_ticks=present_ticks, event_progress_bins=progress_bins, frame_stream_bytes=frame_stream_bytes, chunks=count, presents=presents, uncompressed_bytes=total)
        if addresses:
            result.update(nonsparse_stream_host_bytes=streamed_host_bytes,
                          nonsparse_stream_host_blocks=streamed_host_blocks,
                          bytes_allocated_before_first_present=allocated_before_present,
                          largest_single_bind_counts={r: {"buffer": legacy_bindings[r, 1042],
                                                           "image": legacy_bindings[r, 1043]}
                                                      for _, _, r in largest},
                          allocation_bytes_by_type=bytes_by_type, largest_size_type_resource=largest,
                          memory_allocations=memory_allocations, opaque_allocation_structures=opaque_allocations)
        if present_window:
            result.update(unique_descriptor_commands=len(descriptor_payloads),
                          unique_descriptor_bytes=sum(map(len, descriptor_payloads)),
                          window_calls=window_calls, window_bytes=window_bytes,
                          mapped_ranges=[dict(memory=m, offset=o, size=s, writes=n)
                                         for (m, o, s), n in mapped_writes.items()])
        if shaders:
            result.update(shader_modules=modules, module_extensions=extensions, module_capabilities=capabilities)
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    parser.add_argument('--shaders', action='store_true')
    parser.add_argument('--addresses', action='store_true')
    parser.add_argument("--present-window", nargs=2, type=int, metavar=("AFTER", "THROUGH"))
    args = parser.parse_args()
    if args.present_window and not 0 < args.present_window[0] < args.present_window[1]:
        parser.error("expected 0 < AFTER < THROUGH")
    print(json.dumps(scan(args.capture, args.shaders, args.addresses, args.present_window)))
