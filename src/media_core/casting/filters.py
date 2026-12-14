"""Build FFmpeg graphs in the same order as the local player."""
import re


def audio_graph(effects, delay=0.0):
    stages, skipped = [], []
    for effect in sorted(effects, key=lambda item: item.handle):
        text = effect.construct()
        if not text:
            continue
        if not (text.startswith("lavfi=[") and text.endswith("]")
                and re.fullmatch(r"[a-zA-Z0-9_=.,:|+ -]+", text[7:-1])):
            skipped.append(effect.handle)
            continue
        graph = text[7:-1]
        if graph not in stages:
            stages.append(graph)
    if delay > 0:
        stages.append(f"adelay={round(delay * 1000)}:all=1")
    elif delay < 0:
        stages.extend([f"atrim=start={-delay:g}", "asetpts=PTS-STARTPTS"])
    return ",".join(stages), skipped


def picture_graph(brightness, contrast, saturation, gamma, hue, rotation, horizontal, vertical):
    stages = []
    if (brightness, contrast, saturation, gamma) != (1, 1, 1, 1):
        stages.append(f"eq=brightness={brightness-1:g}:contrast={contrast:g}:"
                      f"saturation={saturation:g}:gamma={gamma:g}")
    if hue:
        stages.append(f"hue=h={hue:g}")
    if rotation in (90, 270):
        stages.append("transpose=clock" if rotation == 90 else "transpose=cclock")
    if horizontal != (rotation == 180):
        stages.append("hflip")
    if vertical != (rotation == 180):
        stages.append("vflip")
    return ",".join(stages)
