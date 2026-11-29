import os
from pathlib import Path
import nvidia

# Find the NVIDIA packages directory
nvidia_path = Path(nvidia.__path__[0])

# Store DLL handles so the directories stay registered
_cuda_dll_handles = []

# Find every NVIDIA package's bin directory
for package_dir in nvidia_path.iterdir():

    bin_dir = package_dir / "bin"

    if bin_dir.exists():

        # Register DLL directory with Windows
        _cuda_dll_handles.append(
            os.add_dll_directory(str(bin_dir))
        )

        # Also add directory to PATH
        os.environ["PATH"] = (
            str(bin_dir) + os.pathsep + os.environ["PATH"]
        )

        print(f"CUDA DLL directory registered: {bin_dir}")


# Import Whisper only after CUDA setup
from faster_whisper import WhisperModel


model = WhisperModel(
    "small",
    device="cuda",
    compute_type="float16"
)



def transcribe_audio(audio_path: str):

    segments, info = model.transcribe(
        audio_path,
        beam_size=1,
        language=None,
        word_timestamps=True,
        vad_filter=True,
        condition_on_previous_text=False
    )

    transcription = []

    for segment in segments:

        words = []

        if segment.words:
            for word in segment.words:
                words.append({
                    "word": word.word.strip(),
                    "start": round(word.start, 2),
                    "end": round(word.end, 2)
                })

        transcription.append({
            "start": round(segment.start, 2),
            "end": round(segment.end, 2),
            "text": segment.text.strip(),
            "words": words
        })

    print(f"Transcribed segments: {len(transcription)}")

    return {
        "language": info.language,
        "language_probability": round(info.language_probability, 2),
        "segments": transcription
    }
