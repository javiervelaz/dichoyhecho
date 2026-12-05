import shutil
import subprocess

import pytest

from app.media.audio import _transcode, audio_key, is_block_message


def test_audio_key():
    assert audio_key(42) == "audio/42.opus"


@pytest.mark.parametrize("msg,blocked", [
    ("ERROR: [youtube] abc: Sign in to confirm you're not a bot", True),
    ("ERROR: unable to download video data: HTTP Error 429: Too Many Requests", True),
    ("ERROR: unable to download video data: HTTP Error 403: Forbidden", True),
    ("ERROR: [youtube] abc: Video unavailable", False),
])
def test_block_detection(msg, blocked):
    assert is_block_message(msg) is blocked


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin ffmpeg")
def test_transcode_to_16k_mono_opus(tmp_path):
    src = tmp_path / "tono.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=3", "-ac", "2", "-ar", "44100", str(src)],
                   check=True)
    out = _transcode(src, tmp_path / "audio.opus")
    assert 2900 <= out.duration_ms <= 3100 and len(out.sha256) == 64
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=channels",
                            "-of", "csv=p=0", str(out.path)], check=True,
                           capture_output=True, text=True)
    assert probe.stdout.strip() == "1"


def test_r2_account_from_url_or_id():
    from app.media.storage import account_from
    acct = "c72d21d8a0736d6eb23ad70016267823"
    assert account_from(acct) == acct
    assert account_from(f"https://{acct}.r2.cloudflarestorage.com") == acct
    assert account_from(f" https://{acct}.r2.cloudflarestorage.com/ ") == acct
