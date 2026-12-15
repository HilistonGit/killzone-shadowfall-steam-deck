"""Launch-time section selection for the tested OLED Deck. No global memory changes."""
from pathlib import Path


def configure(env, dmi=Path('/sys/class/dmi/id')):
    # Experiments and explicit user configurations own their entire section lists.
    keys = ('KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL')
    if 'GOW3_DISJOINT_TIMER_LABEL_WRITE' in env or any(k in env for k in keys):
        return False
    mode = env.get('KZSF_COURTYARD_PROFILE', 'auto')
    if mode == 'auto':
        if 'GOW3_PAD_FILE' in env or 'KZSF_BENCH_SECTION_TRACE' in env:
            return False
        try:
            if ((dmi / 'sys_vendor').read_bytes().strip() != b'Valve' or
                    (dmi / 'product_name').read_bytes().strip() != b'Galileo'):
                return False
        except OSError:
            return False
    elif mode != '1':
        return False
    # The observer enters and leaves Courtyard, including on checkpoint reload.
    env.update(dict.fromkeys(keys, 'Courtyard'))
    return True

