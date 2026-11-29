from pathlib import Path
import uuid
import yt_dlp


UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


def download_video(video_url: str):

    video_id = str(uuid.uuid4())

    output_path = UPLOAD_DIR / f"{video_id}.mp4"

    ydl_opts = {
        "format": "bestvideo+bestaudio/best",
        "merge_output_format": "mp4",
        "outtmpl": str(output_path),
        "noplaylist": True,
        "quiet": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=True)

        return {
            "filename": output_path.name,
            "title": info.get("title"),
            "duration": info.get("duration"),
            "filepath": str(output_path)
        }

    except Exception as e:
        raise RuntimeError(f"Video download failed: {str(e)}")