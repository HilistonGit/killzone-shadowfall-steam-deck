"""Launch-time section selection for the tested OLED Deck. No global memory changes."""
from pathlib import Path


def configure(env, dmi=Path('/sys/class/dmi/id')):
    # Experiments and explicit user configurations own their entire section lists.
    keys = ('KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL')
    if 'GOW3_DISJOINT_TIMER_LABEL_WRITE' in env or any(k in env for k in keys):
        return False
    mode = env.get('KZSF_COURTYARD_PROFILE', 'auto')
    if mode == 'auto':
        # Explicit auto lets the test harness exercise the same device check.
        if 'KZSF_COURTYARD_PROFILE' not in env and (
                'GOW3_PAD_FILE' in env or 'KZSF_BENCH_SECTION_TRACE' in env):
            return False
        try:
            if ((dmi / 'sys_vendor').read_bytes().strip() != b'Valve' or
                    (dmi / 'product_name').read_bytes().strip() != b'Galileo'):
                return False
        except OSError:
            return False
    elif mode != '1':
        return False
    # Mode 1 keeps historical Courtyard-only diagnostic plans reproducible.
    # Enter() also enables timer labels for a guarded copy section.
    sections = 'Courtyard,Tower,Trains' if mode == 'auto' else 'Courtyard'
    copies = sections + ',Section_Growth_Chamber,Section_Wall,Section_Landing,Section_Childhood' if mode == 'auto' else sections
    # Timer labels can be useful independently of either resource copy path.
    timers = sections + ',Section_Base,Section_01,Section_Rooftops_2' if mode == 'auto' else sections
    if mode == 'auto':
        env.setdefault('GOW3_PREPARE_PAIR_LEVEL', 'Trains')
        # Keep the Wall ring through the 163 s streaming burst. Runtime
        # checks both the exact section and compact retention before extending it.
        env.setdefault('GOW3_RETAIN_TRIPLET_LEVEL', 'Section_Rooftops_2,Section_Wall,Section_Maintenance')
        env.setdefault('GOW3_BORROW32_LEVEL', 'Section_Maintenance')
        env.setdefault('GOW3_RETAIN_COMPACT_LEVEL', 'Section_Wall')
        env.setdefault('GOW3_WALL_REUSE_LEVEL', 'Section_Wall')
        # Section_01 also exists in Forest. The runtime requires two fresh
        # epilogue asset opens before enabling copies on a new section object.
        env.setdefault('GOW3_EPILOGUE_COPY', '1')
    env.update(KZSF_TIMER_LABEL_LEVEL=timers, GOW3_GUARDED_COPY_LEVEL=copies,
               GOW3_DIRECT_COPY_LEVEL=copies)
    return True

