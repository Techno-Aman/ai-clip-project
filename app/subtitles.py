import subprocess
from pathlib import Path
import re

def format_srt_timestamp(seconds: float):

    milliseconds = round(seconds * 1000)

    hours = milliseconds // 3600000

    milliseconds %= 3600000

    minutes = milliseconds // 60000

    milliseconds %= 60000

    seconds = milliseconds // 1000

    milliseconds %= 1000

    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"

def generate_srt(segments: list, output_path: str):

    with open(output_path, "w", encoding="utf-8") as file:

        for index, segment in enumerate(segments, start=1):

            start = format_srt_timestamp(segment["start"])
            end = format_srt_timestamp(segment["end"])
            text = segment["text"]

            subtitle_block = (
                f"{index}\n"
                f"{start} --> {end}\n"
                f"{text}\n\n"
            )

            file.write(subtitle_block)

    return output_path

def get_clip_segments(
    segments: list,
    clip_start: float,
    clip_end: float
):

    clip_segments = []

    for segment in segments:

        # Skip segments outside the clip
        if segment["end"] <= clip_start or segment["start"] >= clip_end:
            continue

        # Keep only the portion inside the clip
        start = max(segment["start"], clip_start)
        end = min(segment["end"], clip_end)

        # Convert timestamps to clip-relative time
        start = start - clip_start
        end = end - clip_start

        clip_segments.append({
            "start": round(start, 2),
            "end": round(end, 2),
            "text": segment["text"]
        })

    return clip_segments


def generate_clip_srt(
    segments: list,
    clip_start: float,
    clip_end: float,
    output_path: str
):

    clip_segments = get_clip_segments(
        segments,
        clip_start,
        clip_end
    )

    generate_srt(
        clip_segments,
        output_path
    )

    return {
        "subtitle_file": output_path,
        "total_subtitles": len(clip_segments)
    }



def burn_subtitles(
    video_path: str,
    subtitle_path: str,
    output_path: str
):
    video_path = str(Path(video_path).resolve())
    subtitle_path = str(Path(subtitle_path).resolve())
    output_path = str(Path(output_path).resolve())

    # Escape the Windows drive colon for FFmpeg's filter syntax
    subtitle_path = subtitle_path.replace("\\", "/")
    subtitle_path = subtitle_path.replace(":", r"\:")

    command = [
        "ffmpeg",
        "-y",
        "-i", video_path,
        "-vf", (f"subtitles='{subtitle_path}'"),
        "-c:v", "h264_nvenc",
        "-preset", "p4",
        "-cq", "23",
        "-c:a", "aac",
        "-movflags", "+faststart",
        output_path
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"Subtitle burning failed: {result.stderr[-1500:]}"
        )

    return output_path


def generate_word_ass(
    segments,
    clip_start: float,
    clip_end: float,
    output_path: str
):
    def get_value(obj, key, default=None):
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)

    def ass_timestamp(seconds):
        seconds = max(0, seconds)
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        centiseconds = int((seconds - int(seconds)) * 100)

        return f"{hours}:{minutes:02}:{secs:02}.{centiseconds:02}"

    header = """[Script Info]
        ScriptType: v4.00+
        PlayResX: 1080
        PlayResY: 1920
        WrapStyle: 2

        [V4+ Styles]
        Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
        Style: Word, Arial, 78, &H0000C5FF, &H0000C5FF, &H00000000, &H00000000, 0, 0, 1, 3, 1, 2, 80, 80, 300, 1

        [Events]
        Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
        """

    dialogue_lines = []
    total_words = 0

    for segment in segments:

        words = get_value(segment, "words", []) or []

        for word in words:

            word_start = get_value(word, "start")
            word_end = get_value(word, "end")

            text = (
                get_value(word, "word")
                or get_value(word, "text")
                or ""
            ).strip()

            if not text or word_start is None or word_end is None:
                continue

            start = max(word_start, clip_start)
            end = min(word_end, clip_end)

            if end <= start:
                continue

            # Clip-relative timestamps
            start -= clip_start
            end -= clip_start

            # Escape ASS special characters
            text = text.replace("\\", r"\\")
            text = text.replace("{", r"\{")
            text = text.replace("}", r"\}")

            dialogue_lines.append(
                f"Dialogue: 0,{ass_timestamp(start)},"
                f"{ass_timestamp(end)},Word,,0,0,0,,{text}\n"
            )

            total_words += 1

    with open(output_path, "w", encoding="utf-8-sig") as file:
        file.write(header)
        file.writelines(dialogue_lines)

    print(f"ASS captions generated: {total_words} words")

    return {
        "subtitle_filename": output_path,
        "total_words": total_words
    }