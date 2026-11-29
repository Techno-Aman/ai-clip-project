
import re


EXCITING_WORDS = {
    "crazy", "insane", "wow", "amazing",
    "unbelievable", "wild", "love", "hate",
    "funny", "bro", "damn", "hell"
}

CURIOSITY_WORDS = {
    "what", "why", "how", "wait", "really",
    "guess", "secret", "never"
}


MIN_CLIP_DURATION = 30.0
TARGET_CLIP_DURATION = 35.0
MIN_HIGHLIGHT_SPACING = 60.0

def score_segment(text: str):

    text = text.lower().strip()
    words = re.findall(r"\b\w+\b", text)

    score = 0

    # 1. Exciting words
    for word in words:
        if word in EXCITING_WORDS:
            score += 2

    # 2. Curiosity words
    for word in words:
        if word in CURIOSITY_WORDS:
            score += 1

    # 3. Strong reactions and emotional phrases
    reaction_phrases = [
        "oh my god",
        "no way",
        "what the hell",
        "what just happened",
        "i can't believe",
        "are you serious",
        "you have to be kidding",
        "that's crazy",
        "this is insane",
        "holy shit"
    ]

    for phrase in reaction_phrases:
        if phrase in text:
            score += 4

    # 4. Storytelling signals
    storytelling_phrases = [
        "but then",
        "turns out",
        "the problem is",
        "here's the thing",
        "what happened was",
        "the reason is",
        "at the end",
        "for the first time"
    ]

    for phrase in storytelling_phrases:
        if phrase in text:
            score += 3

    # 5. Questions and emotional punctuation
    score += text.count("!") * 2
    score += text.count("?") * 2

    # 6. Reward meaningful speech
    if 8 <= len(words) <= 35:
        score += 3
    elif len(words) > 35:
        score += 1

    # 7. Penalize very short fragments
    if len(words) < 5:
        score -= 3

    # 8. Penalize repetitive words
    if len(words) >= 8:
        unique_words = len(set(words))
        repetition_ratio = unique_words / len(words)

        if repetition_ratio < 0.4:
            score -= 3

    return score

def create_windows(
    segments: list,
    max_gap: float = 2.0,
    max_duration: float = 25.0
):

    if not segments:
        return []

    windows = []

    current_window = {
        "start": segments[0]["start"],
        "end": segments[0]["end"],
        "text": segments[0]["text"]
    }

    for segment in segments[1:]:

        gap = segment["start"] - current_window["end"]

        new_duration = segment["end"] - current_window["start"]

        if gap <= max_gap and new_duration <= max_duration:

            current_window["end"] = segment["end"]
            current_window["text"] += " " + segment["text"]

        else:

            windows.append(current_window)

            current_window = {
                "start": segment["start"],
                "end": segment["end"],
                "text": segment["text"]
            }

    windows.append(current_window)

    return windows


def rank_windows(windows: list):

    ranked_windows = []

    for window in windows:

        score = score_segment(window["text"])

        ranked_windows.append({
            "start": window["start"],
            "end": window["end"],
            "duration": round(window["end"] - window["start"], 2),
            "text": window["text"],
            "score": score
        })

    ranked_windows.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    return ranked_windows


def expand_context(
    windows: list,
    video_duration: float,
    min_duration: float = MIN_CLIP_DURATION,
    target_duration: float = TARGET_CLIP_DURATION
):

    expanded = []

    for window in windows:

        original_start = window["start"]
        original_end = window["end"]

        original_duration = original_end - original_start

        # Never shorten an interesting moment
        desired_duration = max(
            min_duration,
            target_duration,
            original_duration
        )

        # Center the clip around the interesting moment
        center = (original_start + original_end) / 2

        new_start = center - desired_duration / 2
        new_end = center + desired_duration / 2

        # Keep the clip inside the video
        if new_start < 0:
            new_end += abs(new_start)
            new_start = 0

        if new_end > video_duration:
            overflow = new_end - video_duration
            new_start -= overflow
            new_end = video_duration

        new_start = max(0, new_start)
        new_end = min(video_duration, new_end)

        expanded_window = {
            **window,
            "start": round(new_start, 2),
            "end": round(new_end, 2),
            "duration": round(new_end - new_start, 2)
        }

        expanded.append(expanded_window)

    return expanded



def select_highlights(
    ranked_windows: list,
    max_clips: int = 5,
    video_duration=None
):
    selected = []

    # Divide the video into timeline sections
    if video_duration and video_duration > 0:
        section_duration = video_duration / max_clips
        sections = [[] for _ in range(max_clips)]

        # Group candidates into sections
        for candidate in ranked_windows:
            section_index = int(
                candidate["start"] / section_duration
            )
            section_index = min(section_index, max_clips - 1)
            sections[section_index].append(candidate)

        # Sort each section by score
        for section in sections:
            section.sort(
                key=lambda candidate: candidate["score"],
                reverse=True
            )

        # Take the best candidate from each section
        candidates = [
            section[0]
            for section in sections
            if section
        ]

        # Rank selected section winners globally
        candidates.sort(
            key=lambda candidate: candidate["score"],
            reverse=True
        )

    else:
        candidates = ranked_windows

    # Expand candidates and enforce spacing
    for candidate in candidates:

        candidate_center = (
            candidate["start"] + candidate["end"]
        ) / 2

        candidate_start = max(
            0,
            candidate_center - TARGET_CLIP_DURATION / 2
        )

        candidate_end = candidate_start + TARGET_CLIP_DURATION

        overlaps = False

        for chosen in selected:
            start_distance = abs(
                candidate_start - chosen["start"]
            )

            if start_distance < MIN_HIGHLIGHT_SPACING:
                overlaps = True
                break

        if overlaps:
            continue

        selected.append({
            **candidate,
            "start": candidate_start,
            "end": candidate_end,
            "duration": TARGET_CLIP_DURATION
        })

        if len(selected) >= max_clips:
            break

    selected.sort(key=lambda item: item["start"])

    return selected


def rank_segments(segments: list):

    scored_segments = []

    for segment in segments:

        score = score_segment(segment["text"])

        scored_segments.append({
            "start": segment["start"],
            "end": segment["end"],
            "text": segment["text"],
            "score": score
        })

    scored_segments.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    return scored_segments


def build_highlights(
    segments: list,
    video_duration: float,
    max_clips: int = 5
):

    print("\n========== HIGHLIGHT DEBUG ==========")
    print("Transcript segments:", len(segments))

    windows = create_windows(segments)
    print("Windows created:", len(windows))

    ranked_windows = rank_windows(windows)
    print("Ranked windows:", len(ranked_windows))

    # Select interesting moments BEFORE expanding them
    # Select highlights with full clip duration and overlap filtering
    highlights = select_highlights(
        ranked_windows,
        max_clips=max_clips,
        video_duration=video_duration
    )

    print("Final highlights:", len(highlights))

    for index, highlight in enumerate(highlights, start=1):
        print(
            f"Clip {index}: "
            f"{highlight['start']} - {highlight['end']} "
            f"({highlight['duration']} seconds)"
        )

    print("=================================\n")

    return highlights


if __name__ == "__main__":

    segments = [
        {"start": 20, "end": 24, "text": "This is absolutely insane bro!"},
        {"start": 250, "end": 254, "text": "Oh my god, no way that just happened!"},
        {"start": 520, "end": 524, "text": "This is the craziest thing I've ever seen!"},
        {"start": 900, "end": 904, "text": "Wait, what just happened? That's unbelievable!"},
        {"start": 1400, "end": 1404, "text": "I can't believe we actually did it!"},
    ]

    ranked = rank_segments(segments)

    for moment in ranked:
        print("\nScore:", moment["score"])
        print("Time:", moment["start"], "-", moment["end"])
        print("Text:", moment["text"])

    print("\n--- Combined Windows ---")

    windows = create_windows(segments)

    for window in windows:
        print("\nTime:", window["start"], "-", window["end"])
        print("Duration:", round(window["end"] - window["start"], 2))
        print("Text:", window["text"])

    print("\n--- Ranked Windows ---")

    ranked_windows = rank_windows(windows)

    for window in ranked_windows:
        print("\nScore:", window["score"])
        print("Time:", window["start"], "-", window["end"])
        print("Duration:", window["duration"])
        print("Text:", window["text"])

    print("\n--- Selected Highlights ---")

    selected = select_highlights(
        ranked_windows,
        max_clips=5,
        video_duration=1800
    )

    for window in selected:
        print(
            f"Time: {window['start']} - {window['end']} | "
            f"Duration: {window['duration']} | "
            f"Score: {window['score']}"
        )
