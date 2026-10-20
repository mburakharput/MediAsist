"""Conservative video/subtitle pairing: exact video stem + optional language tags."""
from pathlib import Path

EXTENSIONS = {'.srt', '.ass', '.ssa', '.vtt', '.sub', '.idx'}

def companion_jobs(video_jobs):
    jobs = []
    for source, target in video_jobs:
        source, target = Path(source), Path(target)
        stem = source.stem.casefold()
        for candidate in sorted(source.parent.iterdir()):
            if not candidate.is_file() or candidate.suffix.casefold() not in EXTENSIONS:
                continue
            name = candidate.stem
            if name.casefold() == stem:
                tag = ''
            elif name.casefold().startswith(stem + '.'):
                tag = name[len(source.stem):]
            else:
                continue
            jobs.append((candidate, target.with_name(target.stem + tag + candidate.suffix)))
    return jobs
