
from fastapi import FastAPI, File, HTTPException, UploadFile
from pathlib import Path
import shutil
import uuid
import subprocess
import json
import time
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse
from fastapi.responses import FileResponse
from app.transcription import transcribe_audio
import json
from app.highlights import (
    create_windows,
    rank_windows,
    build_highlights
)
from app.subtitles import generate_word_ass, burn_subtitles
from app.video_downloader import download_video
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="AI Clip Maker")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://ai-clip-project-static.vercel.app"
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount(
    "/static",
    StaticFiles(directory="static"),
    name="static"
)


# =========================================================
# DIRECTORIES
# =========================================================

UPLOAD_DIR = Path("uploads")
CLIP_DIR = Path("clips")
AUDIO_DIR = Path("audio")

UPLOAD_DIR.mkdir(exist_ok=True)
CLIP_DIR.mkdir(exist_ok=True)
AUDIO_DIR.mkdir(exist_ok=True)

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}


# =========================================================
# REQUEST MODELS
# =========================================================

class ClipRequest(BaseModel):
    filename: str
    start_time: float = Field(ge=0)
    end_time: float = Field(gt=0)


class AutoClipRequest(BaseModel):
    video_filename: str
    audio_filename: str
    max_clips: int = Field(default=5, ge=1, le=10)

class VideoURLRequest(BaseModel):
    url: str
# =========================================================
# HELPER FUNCTIONS
# =========================================================

def get_video_duration(video_path: Path):

    command = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json",
        str(video_path)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail="Could not read video duration"
        )

    metadata = json.loads(result.stdout)

    return float(metadata["format"]["duration"])


def run_ffmpeg(command: list, error_message: str):

    result = subprocess.run(
        command,
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail=f"{error_message}: {result.stderr[-1000:]}"
        )

    return result


# =========================================================
# HOME
# =========================================================

@app.get("/")
def home():

    return FileResponse(
        Path("static") / "index.html",
        media_type="text/html"
        )
    


# =========================================================
# UPLOAD VIDEO
# =========================================================

@app.post("/upload")
def upload_video(file: UploadFile = File(...)):

    extension = Path(file.filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported video format"
        )

    unique_filename = f"{uuid.uuid4()}{extension}"
    file_path = UPLOAD_DIR / unique_filename

    with file_path.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    return {
        "message": "Video uploaded successfully",
        "filename": unique_filename,
        "saved_to": str(file_path)
    }


# =========================================================
# VIDEO METADATA
# =========================================================

@app.get("/metadata/{filename}")
def get_video_metadata(filename: str):

    if Path(filename).name != filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename"
        )

    file_path = UPLOAD_DIR / filename

    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Video not found"
        )

    command = [
        "ffprobe",
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(file_path)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail="Failed to analyze video"
        )

    metadata = json.loads(result.stdout)

    video_stream = next(
        (
            stream
            for stream in metadata["streams"]
            if stream["codec_type"] == "video"
        ),
        None
    )

    audio_stream = next(
        (
            stream
            for stream in metadata["streams"]
            if stream["codec_type"] == "audio"
        ),
        None
    )

    if video_stream is None:
        raise HTTPException(
            status_code=400,
            detail="No video stream found"
        )

    return {
        "filename": filename,
        "duration": float(metadata["format"].get("duration", 0)),
        "format": metadata["format"].get("format_name"),
        "width": video_stream.get("width"),
        "height": video_stream.get("height"),
        "fps": video_stream.get("r_frame_rate"),
        "video_codec": video_stream.get("codec_name"),
        "audio_codec": (
            audio_stream.get("codec_name")
            if audio_stream else None
        ),
        "has_audio": audio_stream is not None
    }


# =========================================================
# MANUAL CLIP CREATION
# =========================================================

@app.post("/create-clip")
def create_clip(request: ClipRequest):

    if Path(request.filename).name != request.filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename"
        )

    input_path = UPLOAD_DIR / request.filename

    if not input_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Video not found"
        )

    if request.end_time <= request.start_time:
        raise HTTPException(
            status_code=400,
            detail="End time must be greater than start time"
        )

    clip_duration = request.end_time - request.start_time

    if clip_duration > 300:
        raise HTTPException(
            status_code=400,
            detail="Clip duration cannot exceed 300 seconds"
        )

    output_filename = f"{uuid.uuid4()}.mp4"
    output_path = CLIP_DIR / output_filename

    command = [
        "ffmpeg",
        "-y",
        "-ss", str(request.start_time),
        "-i", str(input_path),
        "-t", str(clip_duration),
        "-c:v", "libx264",
        "-c:a", "aac",
        "-preset", "fast",
        "-movflags", "+faststart",
        str(output_path)
    ]

    try:

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=600
        )

    except subprocess.TimeoutExpired:

        raise HTTPException(
            status_code=504,
            detail="Video processing timed out"
        )

    if result.returncode != 0:

        raise HTTPException(
            status_code=500,
            detail=f"Video processing failed: {result.stderr[-1000:]}"
        )

    return {
        "message": "Clip created successfully!",
        "clip_filename": output_filename,
        "duration": clip_duration,
        "download_path": f"/download/{output_filename}"
    }


# =========================================================
# AUDIO EXTRACTION
# =========================================================

@app.post("/extract-audio/{filename}")
def extract_audio(filename: str):

    if Path(filename).name != filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename"
        )

    input_path = UPLOAD_DIR / filename

    if not input_path.is_file():
        input_path = CLIP_DIR / filename

    if not input_path.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Video not found: {filename}"
        )

    audio_filename = f"{Path(filename).stem}.wav"
    audio_path = AUDIO_DIR / audio_filename

    command = [
        "ffmpeg",
        "-y",
        "-i", str(input_path),
        "-vn",
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "pcm_s16le",
        str(audio_path)
    ]

    # Reuse audio if it has already been extracted
    if not audio_path.is_file():

        result = subprocess.run(
            command,
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            raise HTTPException(
                status_code=500,
                detail=result.stderr[-1000:]
            )

    else:
        print("Using existing extracted audio")

    return {
        "message": "Audio extracted successfully",
        "audio_filename": audio_filename,
        "video_filename": filename,
        "saved_to": str(audio_path)
    }


# =========================================================
# TRANSCRIPTION
# =========================================================

@app.post("/transcribe/{audio_filename}")
def transcribe(audio_filename: str):

    if Path(audio_filename).name != audio_filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename"
        )

    audio_path = AUDIO_DIR / audio_filename

    if not audio_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Audio file not found"
        )

    try:

        result = transcribe_audio(str(audio_path))

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=f"Transcription failed: {str(e)}"
        )

    return result


# =========================================================
# ANALYZE HIGHLIGHTS
# =========================================================

@app.post("/analyze-highlights/{audio_filename}")
def analyze_highlights(audio_filename: str):

    if Path(audio_filename).name != audio_filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename"
        )

    audio_path = AUDIO_DIR / audio_filename

    if not audio_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Audio file not found"
        )

    # Step 1: Transcribe audio
    transcription = transcribe_audio(str(audio_path))

    segments = transcription["segments"]

    if not segments:
        raise HTTPException(
            status_code=422,
            detail="No speech detected in the audio"
        )

    # Step 2: Merge nearby segments into windows
    windows = create_windows(
        segments,
        max_gap=2.0,
        max_duration=15.0
    )

    # Step 3: Score and rank windows
    ranked_windows = rank_windows(windows)

    # Step 4: Return top 5 candidates
    return {
        "language": transcription["language"],
        "total_segments": len(segments),
        "total_windows": len(windows),
        "highlights": ranked_windows[:5]
    }


# =========================================================
# DOWNLOAD CLIP
# =========================================================

@app.get("/download/{filename}")
def download_clip(filename: str):

    if Path(filename).name != filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename"
        )

    clip_path = CLIP_DIR / filename

    if not clip_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Clip not found"
        )

    return FileResponse(
        path=clip_path,
        media_type="video/mp4",
        filename=filename
    )


# =========================================================
# GENERATE AUTOMATIC CLIPS
# =========================================================

@app.post("/generate-auto-clips")
def generate_auto_clips(request: AutoClipRequest):

    pipeline_start = time.perf_counter()

    # Step 1: Validate filenames
    if (
        Path(request.video_filename).name != request.video_filename
        or Path(request.audio_filename).name != request.audio_filename
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid filename"
        )

    # Step 2: Find video
    video_path = UPLOAD_DIR / request.video_filename

    if not video_path.is_file():
        video_path = CLIP_DIR / request.video_filename

    if not video_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Video file not found"
        )

    # Step 3: Find audio
    audio_path = AUDIO_DIR / request.audio_filename

    if not audio_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Audio file not found"
        )

    # Step 4: Get video duration
    video_duration = get_video_duration(video_path)

    # Step 5: Reuse cached transcript if available
    transcript_cache = audio_path.with_suffix(".json")

    if transcript_cache.is_file():

        print("Using cached transcript")

        with open(transcript_cache, "r", encoding="utf-8") as file:
            transcription = json.load(file)

    else:

        print("Transcribing audio with Whisper...")

        transcription = transcribe_audio(str(audio_path))

        with open(transcript_cache, "w", encoding="utf-8") as file:
            json.dump(transcription, file, ensure_ascii=False)

    segments = transcription["segments"]
    

    segments = transcription["segments"]

    if not segments:
        raise HTTPException(
            status_code=422,
            detail="No speech detected in the audio"
        )

    # Step 6: Detect highlights
    highlights = build_highlights(
        segments,
        video_duration=video_duration,
        max_clips=request.max_clips
    )

    if not highlights:
        raise HTTPException(
            status_code=422,
            detail="No highlights found"
        )

    # Step 7: Generate clips and subtitles
    generated_clips = []

    
    for highlight in highlights:

        clip_start_time = time.perf_counter()

        start_time = highlight["start"]
        end_time = highlight["end"]
        duration = end_time - start_time

        clip_filename = f"{uuid.uuid4()}.mp4"
        output_path = CLIP_DIR / clip_filename

        # Step 1: Generate word-level ASS subtitles
        
        # Generate subtitles only for English videos
        is_english = (
            transcription.get("language", "").lower() == "en"
        )

        subtitle_path = output_path.with_suffix(".ass")
        total_words = 0
        subtitle_filename = None

        if is_english:
            subtitle_result = generate_word_ass(
                segments=segments,
                clip_start=start_time,
                clip_end=end_time,
                output_path=str(subtitle_path)
            )

            total_words = subtitle_result["total_words"]
            subtitle_filename = subtitle_path.name

        # Prepare vertical video filter
        filter_complex = (
            "[0:v]split=2[bg][fg];"
            "[bg]scale=540:960:force_original_aspect_ratio=increase,"
            "crop=540:960,boxblur=10:5,"
            "scale=1080:1920[blur];"
            "[fg]scale=1080:1920:force_original_aspect_ratio=decrease[main];"
            "[blur][main]overlay=(W-w)/2:(H-h)/2[base]"
        )

        # Burn subtitles only when language is English
        if is_english:
            subtitle_filter_path = str(
                subtitle_path.resolve()
            ).replace("\\", "/").replace(":", r"\:")

            filter_complex += (
                f";[base]subtitles='{subtitle_filter_path}'[outv]"
            )
        else:
            filter_complex += ";[base]null[outv]"

        command = [
            "ffmpeg",
            "-y",
            "-ss", str(start_time),
            "-i", str(video_path),
            "-t", str(duration),

            "-filter_complex", filter_complex,

            "-map", "[outv]",
            "-map", "0:a?",

            "-c:v", "h264_nvenc",
            "-preset", "p4",
            "-cq", "23",
            "-pix_fmt", "yuv420p",

            "-c:a", "aac",
            "-b:a", "128k",

            "-movflags", "+faststart",
            str(output_path)
        ]

        # Step 4: Run FFmpeg once
        result = subprocess.run(
            command,
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            raise HTTPException(
                status_code=500,
                detail=f"Clip generation failed: {result.stderr[-1500:]}"
            )

        clip_processing_time = (
            time.perf_counter() - clip_start_time
        )

        print(
            f"Clip processing took: "
            f"{clip_processing_time:.2f} seconds"
        )

        generated_clips.append({
            "filename": clip_filename,
            "subtitle_filename": subtitle_filename,
            "start": round(start_time, 2),
            "end": round(end_time, 2),
            "duration": round(duration, 2),
            "score": highlight.get("score", 0),
            "text": highlight.get("text", ""),
            "total_words": total_words,
            "download_path": f"/download/{clip_filename}"
        })

    # Step 8: Total processing time
    total_pipeline_time = time.perf_counter() - pipeline_start

    print("=" * 40)
    print(f"Total pipeline time: {total_pipeline_time:.2f} seconds")
    print(f"Total clips generated: {len(generated_clips)}")
    print("=" * 40)

    # Step 9: Return results
    return {
        "message": "Automatic clips generated successfully",
        "video_filename": request.video_filename,
        "language": transcription["language"],
        "total_clips": len(generated_clips),
        "total_processing_time": round(total_pipeline_time, 2),
        "clips": generated_clips
    }

@app.post("/download-video")
def download_video_from_url(request: VideoURLRequest):

    try:
        result = download_video(request.url)

        return {
            "message": "Video downloaded successfully",
            "filename": result["filename"],
            "title": result["title"],
            "duration": result["duration"]
        }

    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )