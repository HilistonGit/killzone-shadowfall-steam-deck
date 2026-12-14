"""Count chapter 5 guest loop events on its main thread on Linux x86-64."""
import ctypes
import json
import os
import platform
import struct
import sys
import time
from contextlib import ExitStack

def main(pid, base, seconds, target):
    if platform.machine() != 'x86_64':
        raise RuntimeError('Deck CPU counter requires x86-64')
    # Linux perf_event_attr v0. Execution breakpoints count in the target thread only.
    libc = ctypes.CDLL(None, use_errno=True)
    sites = {'entry': 0x63b410, 'callback': 0x63b452, 'finish_pass': 0x63b467,
             'exit_loop': 0x63b472}
    with ExitStack() as stack:
        counters = {}
        for label, offset in sites.items():
            attr = ctypes.create_string_buffer(72)
            struct.pack_into('=II', attr, 0, 5, 72)  # PERF_TYPE_BREAKPOINT
            struct.pack_into('=Q', attr, 32, 3)  # enabled and running time
            struct.pack_into('=Q', attr, 40, (1 << 5) | (1 << 6))  # user mode only
            struct.pack_into('=IQQ', attr, 52, 4, base + offset, 8)  # HW_BREAKPOINT_X
            fd = libc.syscall(298, ctypes.byref(attr), pid, -1, -1, 8)
            if fd < 0:
                error = ctypes.get_errno()
                raise OSError(error, os.strerror(error), label)
            stack.callback(os.close, fd)
            counters[label] = fd
        end = time.monotonic() + seconds
        with open(target, 'x') as output:
            while True:
                now = time.monotonic()
                row = {k:struct.unpack('=QQQ', os.read(fd, 24)) for k,fd in counters.items()}
                print(json.dumps({'mono': now, 'count_enabled_running':row}), file=output)
                if now >= end:
                    break
                time.sleep(min(.1, end-now))

if __name__ == '__main__':
    main(int(sys.argv[1]), int(sys.argv[2], 16), float(sys.argv[3]), sys.argv[4])
