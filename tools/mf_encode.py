"""The Windows end of tools/tiktok_lab_demo.py's pipe (#1064): frames (and after each frame its
piece of sound) come in on stdin, Windows' own encoder writes the MP4. Standard library only,
so any Windows Python runs it: `py mf_encode.py <folder of mf_writer.py> out.mp4 w h fps bitrate
sound(0|1)`."""

import sys

sys.path.insert(0, sys.argv[1])
import mf_writer  # noqa: E402


def main() -> None:
    path, (width, height, fps, bitrate, sound) = sys.argv[2], map(int, sys.argv[3:8])
    size, source, frame = width * height * 4, sys.stdin.buffer, 0
    with mf_writer.MfWriter(path, width, height, fps, bitrate, bool(sound)) as video:
        while True:
            picture = source.read(size)
            if len(picture) < size:
                break
            video.write(picture)
            if sound:
                start, end = (
                    mf_writer.RATE * n // fps * mf_writer.BLOCK for n in (frame, frame + 1)
                )
                video.sound(source.read(end - start))
            frame += 1


if __name__ == "__main__":
    main()
