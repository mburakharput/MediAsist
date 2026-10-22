from pathlib import Path
import os


def kaydet(review, folder=None):
    if review.path.read_bytes() != review.raw:
        raise ValueError('Kaynak SRT değişti; yeniden denetleyin')

    result = review.content
    for index in reversed(range(len(review.cues))):
        cue = review.cues[index]
        result = (
            result[:cue.start]
            + review.cue_text(index)
            + result[cue.end:]
        )

    from SrtBicimi import remove_empty_blocks
    result=remove_empty_blocks(result)
    payload = result.encode(review.encoding)
    directory = Path(folder) if folder is not None else review.path.parent
    version = 1

    while True:
        target = directory / (
            f'{review.path.stem}.onayli.v{version}.srt'
        )
        try:
            handle = target.open('xb')
        except FileExistsError:
            version += 1
            continue

        try:
            with handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
        except Exception:
            target.unlink(missing_ok=True)
            raise

        return target
