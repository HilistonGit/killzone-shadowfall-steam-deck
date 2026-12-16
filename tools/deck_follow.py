"""Camera sweeps driven by game collision and flight physics, never free translation."""
import math
import re

# Preserve unreviewed opening movies. Extend this list from visual evidence only.
INTRO = {(1, 1), (1, 2), (3, 1), (7, 1), (8, 1), (9, 4)}
START = {(9, 1): 50, (6, 1): 252, (2, 1): 140, (4, 3): 76, (4, 1): 175, (5, 1): 84, (2, 3): 20}


def configure(scene, run, card, *, vertical=False, original_rooftop=False):
    if card == (8, 2):
        # Low Alt Dive has built-in forward speed. The walking pattern hit
        # the left canyon wall near Y=-1102 and remained there for 55 s.
        vertical = True
        run['seconds'] = 65
        scene['screenshots_s'] = [2, 10, 18, 27, 38, 44, 51, 60]
    if card in INTRO:
        return
    start = START.get(card, 14)
    if card == (6, 1):
        # Two captures showed the unskipped film through 240s, then the
        # Prison Escape HUD at 250s. Keep 6s beyond the observed target change.
        run['seconds'] = 295
        scene['screenshots_s'] = [2, *range(10, 241, 10), 247, 250]
    if card == (2, 1):
        # The opening film lasts ~121 s. Preserve the spawn view and let the
        # main character move only after control was seen in Sewers.
        run['seconds'] = 185
        scene['screenshots_s'] = [2, *range(10, 121, 10), 127, 130, 135, 139]
    if card in ((9, 2), (8, 3)):
        # Stop before repeated contact with the rail on Base. On Landing keep
        # the camera above the pit by sweeping across the entry instead.
        run['seconds'] = 53
        scene['screenshots_s'] = [10, 18, 29, 39, 49]
    if card == (6, 4):
        # The upper landing ends at 60 s. Additional cycles just press into a railing.
        run['seconds'] = 63
        scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t < 63]
    if card == (3, 2) and vertical:
        run['seconds'] = 53
        scene['screenshots_s'] = [2, 8, 10, 12] + list(range(14, 52, 2))
    end = run['seconds'] - 3
    if end - start < 12:
        raise ValueError('Insufficient camera window')
    mode = 'vertical' if vertical else 'surface'
    scene.update(flight_capture_start=True, flight_validation={'follow': mode})
    run['env'].update(GOW3_BENCH_SURVIVAL='1', GOW3_BENCH_FOLLOW=mode,
                      GOW3_BENCH_FLIGHT=f'{start},{end-start},0,0,0,0,0',
                      GOW3_BENCH_LOOK='0.58,11,0.54,8' if vertical else '0.88,12,0.17,7')
    # Preserve bespoke routes. Else steer through alternating short arcs and
    # back away before turning, instead of holding forward against geometry.
    if not vertical and card in {(4, 1), (5, 1), (2, 3), (3, 5)}:
        return
    events = []
    for i, t in enumerate(range(start, end - 9, 10)):
        turn = 194 if i % 3 != 1 else 58
        path = [(0, 'ly=24', 2.4), (3, 'ly=220', 1.1),
                (5, f'rx={turn}', .65), (6, 'ly=40', 2), (8, 'lx=45', .75)]
        if vertical:
            # Pitch the actual pilot before applying thrust. Do not invent a
            # world-Z velocity in a rotated room. Level out on the return leg.
            up, down = (45, 210) if i % 2 == 0 else (210, 45)
            path = [(0, f'ry={up}', .55), (1, 'ly=0', 2.5), (4, f'ry={down}', .55),
                    (5, f'rx={turn}', .65), (6, 'ly=32', 2), (8, 'ly=235', 1)]
        events.extend(dict(at_s=t+dt, input=pad, seconds=s) for dt, pad, s in path)
    if card == (8, 2):
        # Without pitch input the player hits the first ledge near Y=-2104.
        # Follow the successful opening arc, then brake and correct right
        # before the earlier left-wall impact at X=-157, Y=-1102.
        run['env']['GOW3_BENCH_LOOK'] = '0.12,12,0.06,7'
        route = [(14, 'ly=24', 2.4), (17, 'ly=220', 1.1),
                 (19, 'rx=194', .65), (20, 'ly=40', 2),
                 (22, 'lx=45', .75), (24, 'ly=24', 2.4),
                 (27, 'ly=220', 1.1), (29, 'circle', .65),
                 (30, 'ly=40', 2), (32, 'lx=202', 1.1),
                 (34, 'ly=24', 2.4), (37, 'circle', .65),
                 (38, 'lx=181', .8), (40, 'ly=40', 2),
                 (43, 'ly=220', 1), (45, 'lx=96', .75),
                 (47, 'ly=30', 2), (50, 'circle', .5),
                 (52, 'lx=155', .75), (55, 'ly=45', 2), (58, 'ly=210', .9)]
        events = [dict(at_s=t, input=pad, seconds=s) for t, pad, s in route]
    if card == (3, 2) and vertical:
        # Enter the shaft and pitch down before inertia carries us to the far wall.
        route = [(14, 'ly=0', 2.3), (16.4, 'ry=255', 1.65), (18.2, 'ly=0', 5),
                 (23.5, 'ly=255', 1.1), (25, 'ry=0', 1.55), (27, 'lx=42', .8),
                 (28, 'ly=0', 2), (30.4, 'ry=0', 1.6), (32.2, 'ly=0', 5),
                 (38, 'ly=255', 2), (40.5, 'ry=255', 1.6), (43, 'ly=255', 3)]
        events = [dict(at_s=t, input=pad, seconds=s) for t, pad, s in route]
    if card == (2, 2):
        # The lower forest path runs from y=-188 to the cliff near -165.
        # Reverse at the first bend (~-177), then follow the path again.
        events = [e for e in events if e['at_s'] + e['seconds'] <= 37]
        path = [(37, 'ly=244', 3), (41, 'ly=230', 2), (44, 'lx=194', .6),
                (46, 'ly=36', 2.5), (50, 'ly=52', 1.5), (53, 'ly=245', 3),
                (57, 'ly=230', 2), (61, 'ly=28', 3), (65, 'ly=235', 3),
                (70, 'ly=32', 2), (74, 'ly=245', 3), (78, 'ly=220', 2),
                (82, 'ly=26', 3), (86, 'ly=236', 3), (91, 'ly=34', 2)]
        events.extend(dict(at_s=t, input=pad, seconds=length) for t, pad, length in path
                      if t + length <= end)
    if card == (9, 5):
        # The Stahl corridor ends at y=-41.33. Preserve the approach until
        # y ~ -39, then retrace the corridor and approach the doorway again.
        events = [e for e in events if e['at_s'] + e['seconds'] <= 58]
        path = [(58, 'ly=255', 4), (62.5, 'ly=245', 4), (67, 'ly=240', 3),
                (71, 'rx=188', .55), (72, 'ly=32', 3), (76, 'ly=28', 3),
                (80, 'rx=68', .55), (81, 'ly=42', 2), (84, 'ly=238', 4),
                (89, 'ly=240', 4), (94, 'ly=32', 3)]
        events.extend(dict(at_s=t, input=pad, seconds=length) for t, pad, length in path
                      if t + length <= end)
    if card == (8, 5):
        # Keep the first 10 seconds of motion, then sidestep the sofa
        # through the blue-lit corridor to the right (route-005).
        events = [e for e in events if e['at_s'] < 24]
        path = [(24, 'lx=245', 2.8), (27, 'ly=24', 3), (31, 'lx=205', 1.4),
                (33, 'ly=32', 3), (37, 'rx=188', .65), (38, 'ly=28', 3),
                (42, 'ly=220', 1.1), (44, 'lx=54', 2), (47, 'ly=40', 3),
                (51, 'rx=65', .65), (52, 'ly=26', 3), (56, 'ly=238', 2)]
        events.extend(dict(at_s=t, input=pad, seconds=length) for t, pad, length in path)
        end = 60
        run['seconds'] = 63
        run['env']['GOW3_BENCH_FLIGHT'] = '14,46,0,0,0,0,0'
    if card == (8, 4):
        # Sprint alone slips back at Z=41. Move left of the central rails,
        # then jump approaching the lip. Reject a return to the bottom in check().
        run['env']['GOW3_BENCH_LOOK'] = '0.14,12,0.07,8'
        route = [(14, 'lx=72 ly=0 l3', .75), (14.8, 'ly=0 l3', 1.15),
                 (16, 'ly=0 l3 cross', .4), (16.45, 'ly=0 l3', 5.5),
                 (22, 'ly=0 l3 cross', .4), (22.45, 'ly=0 l3', 8)]
        events = [dict(at_s=t, input=pad, seconds=s) for t, pad, s in route]
        run['seconds'] = 35
        end = 32
        run['env']['GOW3_BENCH_FLIGHT'] = '14,18,0,0,0,0,0'
        scene['screenshots_s'] = [2, 10, 16, 18, 21, 24, 28, 32, 34]
    if card == (5, 4):
        # The approach faces +Y. The Shanty rail at Y=236.56 turns the
        # walkway along X. Keep the 22 s approach comparable, then strafe.
        events = [e for e in events if e['at_s'] + e['seconds'] <= 32]
        path = [(32, 'ly=224', .65), (33, 'lx=245', 3.5), (37, 'lx=228', 2),
                (40, 'ly=28', 2), (43, 'ly=224', 2), (46, 'lx=16', 4),
                (51, 'lx=28', 4), (56, 'lx=21', 3), (60, 'ly=42', 2),
                (63, 'ly=238', 2), (66, 'lx=232', 4), (71, 'lx=224', 3),
                (75, 'ly=230', 3), (79, 'lx=26', 2), (82, 'ly=34', 3),
                (86, 'lx=230', 3), (90, 'ly=227', 3)]
        events.extend(dict(at_s=t, input=pad, seconds=length) for t, pad, length in path
                      if t + length <= end)
    if card == (3, 3):
        # The console at the end of the crew walkway shows an OWL prompt
        # at 50 s. Try it once, then back out even if the interaction fails.
        events = [e for e in events if e['at_s'] + e['seconds'] <= 50]
        path = [(50.7, 'l1', .4), (54, 'ly=245', 4), (59, 'ly=248', 4),
                (64, 'lx=191', 1), (66, 'ly=226', 3), (70, 'ly=36', 3),
                (74, 'lx=52', 1), (76, 'ly=26', 3), (80, 'ly=235', 3),
                (84, 'ly=242', 3), (88, 'rx=194', .6), (90, 'ly=30', 3)]
        events.extend(dict(at_s=t, input=pad, seconds=length) for t, pad, length in path
                      if t + length <= end)
    if card == (3, 6):
        # The forward loops repeatedly returned to the corner by the lights.
        # Preserve the measured approach, then backtrack before taking a side turn.
        events = [e for e in events if e['at_s'] < 47]
        path = [(47, 'ly=255', 4), (51, 'ly=255', 3), (54, 'lx=232', 1.25),
                (56, 'ly=245', 3), (60, 'rx=200', .55), (61, 'lx=220', 1.4),
                (63, 'ly=25', 2.7), (66, 'lx=35', 1.2), (68, 'ly=220', 2),
                (71, 'rx=60', .65), (72, 'ly=235', 3.2), (76, 'lx=220', 1.3),
                (78, 'ly=30', 3), (82, 'rx=62', .65), (83, 'ly=20', 3),
                (87, 'lx=32', 1.4), (89, 'ly=235', 3), (93, 'ly=225', 2.5)]
        events.extend(dict(at_s=t, input=pad, seconds=length) for t, pad, length in path
                      if t + length <= end)
    if card == (6, 3):
        # The 44 s screenshot showed the door prompt at the end of the approach.
        # Leave time for the opening animation before moving through the doorway.
        events = [e for e in events if e['at_s'] < 44 or e['at_s'] >= 54]
        events.extend([dict(at_s=44.4, input='circle', seconds=.35),
                       dict(at_s=48, input='ly=28', seconds=3.25)])
        events.sort(key=lambda e: e['at_s'])
    if card == (6, 2) and not original_rooftop:
        # Vent prompt already visible at 24s. At 59s the reticle faced the
        # vertical door post. Try before the corner and leave the sticks neutral.
        events = [e for e in events if e['at_s'] < 34]
        path = [(34.3, 'l1', .4), (37, 'ly=45', 2.2), (40, 'lx=40', 1.4),
                (42, 'ly=28', 2), (45, 'ly=245', 4), (50, 'ly=250', 3),
                (54, 'lx=235', 1.6), (57, 'rx=80', .55), (59, 'ly=35', 2.5),
                (62, 'ly=220', 2), (65, 'lx=55', 1.1), (67, 'ly=22', 3)]
        events.extend(dict(at_s=t, input=pad, seconds=length) for t, pad, length in path)
        scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t < 72] + [36, 43, 53, 71]
        run['seconds'] = 73
        end = 70
        run['env']['GOW3_BENCH_FLIGHT'] = f'{start},{end-start},0,0,0,0,0'
    if card == (6, 4):
        events.extend([dict(at_s=54, input='ly=24', seconds=2.4),
                       dict(at_s=57, input='ly=220', seconds=1.1)])
    if card == (2, 1):
        # Straight forward movement ended against the graffiti wall. Back off
        # and turn into the passage before advancing in short legs.
        route = [(140, 'ly=224', 1.15), (142, 'rx=38', 1.05),
                 (145, 'ly=35', 2.2), (148, 'lx=50', 1.2),
                 (150, 'rx=176', .6), (152, 'ly=35', 2.4),
                 (155, 'ly=218', 1.3), (157, 'rx=206', 1.15),
                 (160, 'ly=40', 2), (163, 'lx=202', 1.25),
                 (166, 'rx=66', .85), (169, 'ly=30', 2),
                 (172, 'ly=220', 1.6), (175, 'rx=42', .8), (178, 'ly=48', 2)]
        events = [dict(at_s=t, input=pad, seconds=s) for t, pad, s in route]
    if card == (4, 2):
        # Start after the anchor is live. Move laterally across the platform
        # before turning right toward the objective. Never push into the rail.
        route = [(14, 'lx=218', 1.4), (16, 'rx=212', .9),
                 (18, 'ly=28', 1.8), (21, 'ly=218', 1.2),
                 (23, 'lx=42', 1.25), (25, 'rx=54', .8),
                 (27, 'lx=32', 1.6), (30, 'lx=224', 1.55),
                 (33, 'ly=210', .9), (35, 'rx=202', .75),
                 (37, 'ly=32', 1.7), (40, 'ly=215', 1.5),
                 (43, 'rx=52', .8), (45, 'lx=48', 1.7),
                 (48, 'lx=212', 1.5)]
        events = [dict(at_s=t, input=pad, seconds=s) for t, pad, s in route]
    if card == (8, 3):
        route = [(15, 'lx=196', 1.25), (17, 'rx=188', .6),
                 (20, 'lx=48', 2.3), (23, 'rx=55', .7),
                 (26, 'lx=210', 1.55), (29, 'ly=235', 1.85),
                 (32, 'rx=195', .7), (35, 'lx=210', 1.7),
                 (39, 'lx=45', 2.4), (43, 'rx=59', .6), (46, 'ly=66', 1.25)]
        events = [dict(at_s=t, input=pad, seconds=s) for t, pad, s in route]
    if card == (9, 2):
        events.extend([dict(at_s=44, input='ly=24', seconds=2.4),
                       dict(at_s=47, input='ly=220', seconds=1.1)])
    if card == (6, 1):
        # The forward pulse at 278s preceded a fall from Z -208 through
        # -552 and a respawn. Back away before the opening, then strafe.
        events = [e for e in events if e['at_s'] + e['seconds'] <= 277]
        events.extend([dict(at_s=277, input='ly=210', seconds=0.85),
                       dict(at_s=279, input='lx=55', seconds=0.7),
                       dict(at_s=281, input='rx=205', seconds=0.8),
                       dict(at_s=283, input='lx=202', seconds=0.7),
                       dict(at_s=285, input='rx=50', seconds=0.8),
                       dict(at_s=287, input='lx=60', seconds=0.7),
                       dict(at_s=289, input='lx=196', seconds=0.7)])
    scene['capture'] = events
    scene['screenshots_s'] = sorted(set(scene['screenshots_s'] + list(range(start, end, 5))))
    if card == (2, 1):
        # The 140.414 and 150.173 s uploads overlapped Gamescope capture.
        # Keep the pre-movement anchor and the exit view around this interval.
        scene['screenshots_s'] = [t for t in scene['screenshots_s'] if not 140 <= t <= 151]
    if card == (6, 2) and not original_rooftop:
        # Keep prompt and return evidence clear of slow spans 14-19 and 48-53.
        scene['screenshots_s'] = [2, 10, 20, 24, 29, 33, 36, 40, 44, 54, 59, 64, 69]
    if card == (8, 4):
        scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t != 14]
    if card == (8, 5):
        # No screenshot operation at the 14 s staging burst.
        scene['screenshots_s'] = [2, 10, 19, 24, 28, 33, 39, 45, 50, 56, 61]


def check(log, poses, mode, card=None):
    anchors = [(float(t), list(map(float, xyz.split(',')))) for t, xyz in
               re.findall(r'BenchAnchor elapsed=([\d.]+) xyz=([-\d.,]+)', log)]
    if not poses or len(anchors) != len(poses):
        raise ValueError('Missing native camera samples')
    for (t, a), p in zip(anchors, poses):
        if t != p['elapsed_since_hook_s'] or len(a) != 3 or a != p['xyz']:
            raise ValueError('Camera left the native eye position')
    points = [a for _, a in anchors]
    if card == (8, 2) and mode == 'vertical':
        if points[0][2] - points[-1][2] < 500:
            raise ValueError('Insufficient descent in Low Alt Dive')
        for (t, a), (u, b) in zip(anchors, anchors[1:]):
            if not 0 < u-t <= .65 or math.dist(a, b) > 110 * (u-t):
                raise ValueError('Discontinuous Low Alt Dive')
        for i, (t, a) in enumerate(anchors):
            if t + 5 > anchors[-1][0]:
                break
            if not any(math.dist(a, b) > 5 for u, b in anchors[i+1:] if u <= t+5):
                raise ValueError('Low Alt Dive stopped against terrain')
    if card == (8, 4):
        # A reset is only ~3.5 units from the bottom. Check the return
        # to spawn after a fall, not a generic short displacement.
        for a, b in zip(points, points[1:]):
            if a[2] < 33.5 and math.dist(b, (56.731, -520.484, 35.1)) < .2:
                raise ValueError('Ruins checkpoint respawn after falling from slope')
        if min(z for _, _, z in points) < 33.5:
            raise ValueError('Ruins fall before checkpoint reset')
        if max(z for _, _, z in points) < 41:
            raise ValueError('Ruins route did not pass previous slide point')
    # Native coordinates alone also track a fall and respawn. The Trains sample
    # is restricted to the starting deck, unlike the Industrial shaft or zero-g.
    # Prison Escape's measured starting ledge is at eye Z -207.85. A fall
    # can remain continuous all the way to capture end, before any respawn.
    if card == (6, 1) and mode == 'surface' and any(abs(z + 207.85) > 2 for _, _, z in points):
        raise ValueError('Prison Escape camera left the starting ledge')
    if card == (4, 2) and any(abs(z - 932.12) > 2 for _, _, z in points):
        raise ValueError('Trains camera left the starting platform')
    if card == (2, 2) and any(z < 60 for _, _, z in points):
        raise ValueError('Forest camera fell below the lower path')
    if mode == 'surface' and any(math.dist(a, b) > 12 and 0 < t2 - t1 <= .5
                                 for (t1, a), (t2, b) in zip(anchors, anchors[1:])):
        raise ValueError('Discontinuous camera path, check for respawn')
    spread = [max(v)-min(v) for v in zip(*points)]
    moving = sum(math.dist(a, b) > .5 for a, b in zip(points, points[4:]))
    if max(spread) < 2 or moving < 8:
        raise ValueError('Insufficient movement for camera comparison')
    if mode == 'vertical' and spread[2] < 2:
        raise ValueError('Vertical travel not demonstrated')
    # Oscillating in a corner can accumulate a large path length. Mark intervals
    # with little spatial coverage for visual review even if the sticks moved.
    confined = []
    for i, (start, _) in enumerate(anchors):
        if anchors[-1][0] - start < 15:
            break
        if confined and start < confined[-1][1]:
            continue
        chunk = [a for t, a in anchors[i:] if t < start + 15]
        if max(max(axis) - min(axis) for axis in zip(*chunk)) < 2:
            confined.append([start, start + 15])
    return dict(mode=mode, samples=len(points), span_xyz=spread, moving_samples=moving,
                confined_s=confined)



def industrial_window(poses):
    """Locate the 17-unit drop in Industrial, rejecting teleports and other shafts."""
    crossings = []
    for a, b in zip(poses, poses[1:]):
        z1, z2 = a['xyz'][2], b['xyz'][2]
        if z1 >= 155 > z2:
            t, u = a['elapsed_since_hook_s'], b['elapsed_since_hook_s']
            if not (0 < u-t < .65 and 0 < z1-z2 < 10 and
                    729 < b['xyz'][0] < 745 and -6 < b['xyz'][1] < 4):
                raise ValueError('Unverified Industrial descent')
            crossings.append(t + (u-t)*(z1-155)/(z1-z2))
    if len(crossings) != 1:
        raise ValueError('Expected a single Industrial descent')
    t = crossings[0]
    def near(offset, bottom, top):
        return any(abs(p['elapsed_since_hook_s'] - t - offset) < .45 and
                   bottom <= p['xyz'][2] <= top for p in poses)
    if not near(-2, 162, 165) or not near(2, 145, 148):
        raise ValueError('Missing upper or lower landing')
    return round(t-2, 3), round(t+3, 3)
