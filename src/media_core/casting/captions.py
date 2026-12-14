from html import escape


def timestamp(us):
    seconds, ms = divmod(max(0, int(us / 1000)), 1000)
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}.{ms:03}"


def webvtt(cues, delay=0):
    offset = round(delay * 1000000)
    lines = ["WEBVTT", ""]
    for cue in cues:
        start, end = cue.start + offset, cue.end + offset
        text = " ".join(cue.text.split())
        if text and end > max(start, 0):
            lines.extend([f"{timestamp(start)} --> {timestamp(end)}", escape(text), ""])
    return "\n".join(lines) + "\n" if len(lines) > 2 else ""
