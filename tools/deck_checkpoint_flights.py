"""Build a bounded flight suite from fresh chapter-menu checkpoint selections."""
import argparse
import copy
import json
import math
from pathlib import Path

from deck_campaign_scenario import LEVELS, MISSION_CARD_COUNTS, configure
from deck_fast_flight_plan import route


def review_starts(suite, runs):
    starts = {}
    rows = []
    for spec in runs:
        run = suite / spec["name"]
        row = dict(run=run.name, level=spec["level"], status="missing capture or starting pose")
        rows.append(row)
        proof = run / "world-camera-proof.json"
        manifest = run / "manifest.json"
        if not proof.exists() or not manifest.exists() or json.loads(manifest.read_text())["status"] != "captured":
            continue
        matrix = json.loads(proof.read_text())["inverse_view"]
        position = [matrix[i] for i in (3, 7, 11)]
        prior = starts.setdefault(spec["level"], [])
        row.update(position=position, nearby_starts=[name for name, pos in prior if math.dist(position, pos) <= 2])
        row["status"] = "review repeated spawn" if row["nearby_starts"] else "review checkpoint selection and route images"
        prior.append((run.name, position))
    (suite / "checkpoint-starts.json").write_text(json.dumps(rows, indent=2)+"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile-plan", required=True, type=Path)
    parser.add_argument("--chapters", nargs="+", type=int, choices=LEVELS, required=True)
    parser.add_argument("--checkpoints", nargs="+", type=int)
    args = parser.parse_args()
    requested = args.checkpoints or []
    if len(set(requested)) != len(requested) or len(set(args.chapters)) != len(args.chapters):
        parser.error("Duplicate chapter or checkpoint")
    if not all(1 <= cp <= 32 for cp in requested):
        parser.error("Checkpoint index outside menu range")
    for chapter in args.chapters:
        if any(cp > MISSION_CARD_COUNTS.get(chapter, 32) for cp in requested):
            parser.error(f'Chapter {chapter} offers {MISSION_CARD_COUNTS[chapter]} mission cards')
    base = json.loads(args.profile_plan.read_text())["runs"][0]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    runs = []
    for chapter in args.chapters:
        template = Path(__file__).with_name(f"deck-scenario-campaign-{chapter:02}-playable.json")
        # Visible cards give a lower bound until the last card is verified.
        observed_minimum = {3: 6, 8: 5}
        default_count = MISSION_CARD_COUNTS.get(chapter, observed_minimum.get(chapter, 4))
        checkpoints = requested or range(1, default_count + 1)
        for checkpoint in checkpoints:
            scenario = configure(json.loads(template.read_text()), chapter, checkpoint)
            # The chapter asset check also passes at the falling intro. The stable
            # CP4 gameplay spawn is recorded in docs/deck/evidence/ch8-native-checkpoints-batch.json.
            if (chapter, checkpoint) == (8, 4):
                scenario["expected_camera_origin"] = {"xyz": [56.73, -520.48, 35.11], "tolerance": 2}
            if (chapter, checkpoint) == (4, 2):
                # Hunt These People Down. A missed right press leaves On Vektan Soil selected.
                scenario["expected_camera_origin"] = {"xyz": [-1479.283, 1218.628, 932.126], "tolerance": 2}
            if checkpoint == 1 and chapter in (2, 3):
                # These cards play a long intro before the gameplay draw threshold.
                scenario["scene_timeout_s"] = 270 if chapter == 2 else 135
            name = scenario["id"]
            # Short excursions around the loaded player spawn, particularly indoors.
            flight, speed = route(LEVELS[chapter], "detail", 10)
            scenario.pop("renderdoc_full_route", None)
            scenario["tracy_window"] = {"start_s": 0.7, "seconds": 8}
            scenario.update(flight_capture_start=True, screenshots_s=[0.5, 5, 13, 21, 29, 43, 59],
                            flight_validation=dict(min_displacement=speed, min_path_length=speed*15))
            path = args.output.parent / (name+"-local-flight.json")
            path.write_text(json.dumps(scenario, indent=2)+"\n")
            run = copy.deepcopy(base)
            run.update(name=name, level=f"chapter-{chapter:02}", scenario=path.name,
                       seconds=70, profile="tracy", start_temp=65, max_temp=80)
            run["env"].update(GOW3_BENCH_FLIGHT=flight, GOW3_BENCH_FLIGHT_PITCH="-0.15",
                              GOW3_BENCH_LOOK="3.14159,12,0.5,7", GOW3_BENCH_CHAPTERS="1",
                              GOW3_BENCH_SURVIVAL="1")
            runs.append(run)
    args.output.write_text(json.dumps(dict(runs=runs, review_checkpoint_starts=True, remove_generated_out=True, remove_private_caches=True,
                                          require_catalog_match_for_cleanup=True, archive_extra_recipes=True,
                                          continue_on_failure=True), indent=2)+"\n")


if __name__ == "__main__":
    main()
