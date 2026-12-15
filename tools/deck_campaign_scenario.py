"""Generate bounded chapter/checkpoint menu navigation from a fresh benchmark save."""
import argparse,copy,json
from pathlib import Path

LEVELS={1:'prologue',2:'behind_enemy_lines',3:'the_cassandra',4:'terrorist_attack',5:'across_the_wall',6:'escape',7:'the_spire',8:'pyrrhus_deep',9:'pyrrhus_assault',10:'epilogue'}

MISSION_CARD_COUNTS = {1: 2, 2: 3, 4: 4, 10: 1}

def selection(chapter,checkpoint):
    if not 1<=chapter<=10 or not 1<=checkpoint<=32:
        raise ValueError('Chapter/checkpoint outside supported selection range')
    if checkpoint > MISSION_CARD_COUNTS.get(chapter, 32):
        raise ValueError(f"Chapter {chapter} offers {MISSION_CARD_COUNTS[chapter]} mission cards")
    steps=[]
    def pulse(button,wait=.5):
        # This card overshot to the last chapter with the default D-pad pulse.
        if (chapter, checkpoint) == (6, 4) and button == 'right':
            steps.extend([dict(input=button, seconds=.075), dict(seconds=wait)])
        elif (chapter, checkpoint) in ((7, 2), (8, 2), (8, 4), (8, 5)) and button in ('down','right'):
            steps.extend([dict(input=button,seconds=.08),dict(seconds=max(wait,.85))])
        else:
            steps.extend([dict(input=button,seconds=.15),dict(seconds=wait)])
    pulse('down');pulse('cross',2);steps[-1]['screenshot']=True
    for _ in range(chapter-1):
        if chapter == 6:
            # A held direction can skip from chapter 1 to the epilogue in five presses.
            steps.extend([dict(input='down', seconds=.075 if checkpoint == 4 else .10), dict(seconds=1)])
        else:
            pulse('down')
    if chapter == 9:
        # Anchor at the final chapter, then step back to The Destroyer.
        pulse('down', .6)
        pulse('up', 1)
    if checkpoint > 1:
        steps.append(dict(seconds=2, screenshot=True))
    for _ in range(checkpoint-1):pulse('right', 1)
    steps.append(dict(seconds=.5,screenshot=True))
    pulse('cross');pulse('cross',15);steps[-1]['screenshot']=True
    return steps

def configure(template,chapter,checkpoint):
    scenario=copy.deepcopy(template)
    scenario.update(id=f'campaign-chapter-{chapter:02}-checkpoint-{checkpoint:02}',
                    requested_chapter=chapter,requested_checkpoint=checkpoint,
                    require_chapter_unlock=True,require_world_camera=True,
                    setup=selection(chapter,checkpoint),
                    scene_timeout_s=180 if (chapter,checkpoint)==(9,4) else 90,
                    gamescope_capture=False,
                    coverage_note='Selected checkpoint and render-camera route only; review screenshots before accepting coverage.')
    scenario['expected_asset_levels']=[LEVELS[chapter]]
    if (chapter,checkpoint)==(7,2):
        scenario['expected_camera_origin']={'xyz':[728.828491,93.1626053,964.109009],'tolerance':2}
    return scenario

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('template',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--chapter',type=int,required=True);p.add_argument('--checkpoint',type=int,required=True)
    a=p.parse_args();a.output.write_text(json.dumps(configure(json.loads(a.template.read_text()),a.chapter,a.checkpoint),indent=2)+'\n')
