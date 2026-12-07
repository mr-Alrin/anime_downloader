





import asyncio
import json
import os
import re
import subprocess
import time

from bot.config import FFMPEG_BIN, FFPROBE_BIN, MAX_FILE_SIZE
from .formatting import fmt_bytes
from .media import video_info


def validate_file(path):
    if not os.path.exists(path):
        return False, "Not found"
    try:
        size = os.path.getsize(path)
        if size < 1024:
            return False, "Too small"
        if not path.lower().endswith(('.mp4', '.mkv', '.avi', '.webm')):
            return False, "Invalid format"
        return True, "OK"
    except Exception as e:
        return False, str(e)


# Web-playable transcode (6 Dec 2026): one transcode at a time — the
# VPS is small and a second parallel libx264 run would starve the
# downloads/uploads.
_TRANSCODE_SEM = asyncio.Semaphore(1)

WEB_VIDEO_CODEC = "h264"
WEB_AUDIO_CODECS = {"aac", "mp3"}


def probe_codecs(path):
    """(video_codec, audio_codec) via ffprobe, or (None, None).

    audio is None when the file has no audio stream at all. Codec
    names are lowercased ('h264', 'hevc', 'aac', 'opus', ...).
    """
    try:
        result = subprocess.run(
            [FFPROBE_BIN, "-v", "quiet", "-print_format", "json",
             "-show_streams", path],
            capture_output=True, text=True, timeout=30,
        )
        data = json.loads(result.stdout)
        video = audio = None
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video" and video is None:
                video = (stream.get("codec_name") or "").lower()
            elif stream.get("codec_type") == "audio" and audio is None:
                audio = (stream.get("codec_name") or "").lower()
        return video, audio
    except Exception as e:
        print(f"   ⚠️ Probe failed for {os.path.basename(path)}: {e}")
        return None, None


def probe_duration(path):
    """Total duration in seconds via ffprobe, or None.

    The transcode progress % is out_time / duration; without a
    duration the progress shows elapsed time + speed instead of a
    fake %.
    """
    try:
        result = subprocess.run(
            [FFPROBE_BIN, "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=30,
        )
        return float(result.stdout.strip())
    except Exception:
        return None


def _parse_ffmpeg_time(line):
    """Seconds from an ffmpeg stderr progress line (time=HH:MM:SS.xx).

    Returns (seconds, speed) — speed is the realtime multiple
    (e.g. 1.2 for 'speed=1.2x'), or None when the line has no time.
    """
    m = re.search(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", line)
    if not m:
        return None, None
    seconds = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    sm = re.search(r"speed=([\d.]+)x", line)
    speed = float(sm.group(1)) if sm else None
    return seconds, speed


async def _report_transcode_progress(line, duration, start_time, st, path):
    """One ffmpeg stderr line -> a Telegram progress update (best-effort).

    st.update throttles to 5s, so calling this per line is cheap.
    """
    if st is None:
        return
    try:
        text = line.decode("utf-8", "replace") if isinstance(line, bytes) else line
    except Exception:
        return
    seconds, speed = _parse_ffmpeg_time(text)
    if seconds is None:
        return
    try:
        from bot.utils import fmt_time as _fmt_t, progress_bar as _bar
        elapsed = _fmt_t(max(time.time() - start_time, 0))
        speed_text = f"{speed:.1f}x" if speed else "—"
        name = os.path.basename(path)
        if duration and duration > 0:
            pct = min((seconds / duration) * 100, 100.0)
            await st.update(f"""
🎬 **Re-encoding for web play...**

🎬 **{name}**

{_bar(pct)} **{pct:.1f}%**

⏱️ {elapsed} elapsed • ⚡ {speed_text}
""")
        else:
            await st.update(f"""
🎬 **Re-encoding for web play...**

🎬 **{name}**

⏱️ {elapsed} elapsed • ⚡ {speed_text}
""")
    except Exception:
        pass
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


async def ensure_web_playable(path, st=None):
    """Make one file playable on Telegram Web (H.264 video + AAC audio).

    Telegram Web can only play what the browser decodes. A file whose
    video is HEVC (or whose audio is not AAC/MP3) uploads fine but
    shows "Unfortunately, this video can't be played on Telegram Web"
    (Blue Box S2 E09, 6 Dec 2026). H.264+AAC files pass through
    untouched. Anything else is re-encoded in place (libx264 crf 20,
    veryfast + AAC, faststart) and the same path is returned, so
    filenames, captions and file-store keys never change. Subtitle
    streams are dropped on purpose: copying them into MP4 fails for
    most subtitle codecs, and a failed transcode must never lose the
    episode. If ffprobe/ffmpeg is missing or the transcode fails, the
    ORIGINAL file is returned — the episode is never failed because
    of this step.

    st (7 Dec 2026): the re-encode runs for minutes on the CPU-only
    VPS with no output, which looked "stuck" to the user. When st is
    given, ffmpeg's stderr progress (time=) is read live and the %
    (out_time / duration) is reported to DM and the channel mirror;
    without a duration it shows elapsed time + speed, never a fake %.
    """
    try:
        video, audio = probe_codecs(path)
        if video is None:
            print(f"   ⚠️ Web-play check: cannot probe {os.path.basename(path)} — uploading as-is")
            return path
        if video == WEB_VIDEO_CODEC and (audio is None or audio in WEB_AUDIO_CODECS):
            return path
        print(f"   🎬 Web-play: {os.path.basename(path)} is {video}/{audio or 'no-audio'} — re-encoding to H.264+AAC...")
        tmp = os.path.join(os.path.dirname(path), f".web_{os.path.basename(path)}")
        if not tmp.lower().endswith(".mp4"):
            tmp = os.path.splitext(tmp)[0] + ".mp4"
        cmd = [FFMPEG_BIN, "-y", "-i", path, "-map", "0:v:0"]
        if audio is not None:
            cmd += ["-map", "0:a"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-c:a", "aac", "-b:a", "160k",
                "-movflags", "+faststart", tmp]
        # Duration first (best-effort): the progress % needs it.
        duration = probe_duration(path) if st is not None else None
        async with _TRANSCODE_SEM:
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                )
                # Read stderr line by line instead of communicate():
                # ffmpeg prints time= progress there, so the user sees
                # the re-encode advancing instead of a frozen message.
                # The read loop drains stderr (no pipe block) and the
                # final wait() collects the exit code.
                _tc_start = time.time()

                async def _drain_stderr():
                    while True:
                        _line = await proc.stderr.readline()
                        if not _line:
                            break
                        await _report_transcode_progress(
                            _line, duration, _tc_start, st, path
                        )

                await asyncio.wait_for(_drain_stderr(), timeout=1800)
                await asyncio.wait_for(proc.wait(), timeout=60)
            except asyncio.TimeoutError:
                try:
                    proc.kill()
                    await asyncio.wait_for(proc.wait(), timeout=10)
                except Exception:
                    pass
                print("   ⚠️ Web-play: transcode timed out — uploading original")
                _remove_quiet(tmp)
                return path
            except Exception as e:
                print(f"   ⚠️ Web-play: transcode failed ({e}) — uploading original")
                _remove_quiet(tmp)
                return path
            if proc.returncode != 0 or not os.path.exists(tmp) or os.path.getsize(tmp) <= 1024:
                print(f"   ⚠️ Web-play: ffmpeg failed (rc={proc.returncode}) — uploading original")
                _remove_quiet(tmp)
                return path
        os.replace(tmp, path)
        print(f"   ✅ Web-play: re-encoded to H.264+AAC: {os.path.basename(path)}")
        return path
    except Exception as e:
        print(f"   ⚠️ Web-play check failed ({e}) — uploading original")
        return path




async def split_video(input_path, output_dir, st=None):
    try:
        file_size = os.path.getsize(input_path)
        if file_size <= MAX_FILE_SIZE:
            return [input_path]

        if st:
            await st.update(f"✂️ **File too large ({fmt_bytes(file_size)})**\n\n📦 Splitting into parts...", force=True)

        duration, _, _ = video_info(input_path)
        if duration <= 0:
            return [input_path]

        num_parts = int(file_size / MAX_FILE_SIZE) + 1
        part_duration = duration / num_parts
        base_name = os.path.splitext(os.path.basename(input_path))[0]
        ext = os.path.splitext(input_path)[1] or ".mp4"
        split_files = []

        for i in range(num_parts):
            start_time = i * part_duration
            part_file = os.path.join(output_dir, f"{base_name}_Part{i+1:02d}{ext}")

            if st:
                await st.update(f"✂️ **Splitting Large File...**\n\n📦 Original: {fmt_bytes(file_size)}\n🗂️ Parts: {num_parts}\n\n⏳ **Creating Part {i+1}/{num_parts}...**", force=True)

            cmd = [
                FFMPEG_BIN, '-y',
                '-ss', str(int(start_time)),
                '-i', input_path,
                '-t', str(int(part_duration) + 1),
                '-c', 'copy',
                '-avoid_negative_ts', 'make_zero',
                part_file
            ]

            try:
                process = await asyncio.create_subprocess_exec(
                    *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
                )
                await process.wait()
                if os.path.exists(part_file) and os.path.getsize(part_file) > 1024:
                    split_files.append(part_file)
            except Exception as e:
                print(f"   ❌ Split error part {i+1}: {e}")

        if len(split_files) >= num_parts - 1:
            return split_files

        for f in split_files:
            try: os.remove(f)
            except: pass
        return [input_path]

    except Exception as e:
        print(f"❌ Split error: {e}")
        return [input_path]

async def extract_zip_file(zip_path, extract_dir):
    import zipfile
    extracted_videos = []
    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            file_list = zip_ref.namelist()
            zip_ref.extractall(extract_dir)
        video_extensions = ('.mp4', '.mkv', '.avi', '.webm', '.mov', '.wmv')
        for root, dirs, files in os.walk(extract_dir):
            for file in files:
                if file.lower().endswith(video_extensions):
                    file_path = os.path.join(root, file)
                    if os.path.getsize(file_path) > 10 * 1024 * 1024:
                        extracted_videos.append(file_path)
        try: os.remove(zip_path)
        except: pass
        return extracted_videos
    except:
        return []

def is_zip_file(filepath):
    if not os.path.exists(filepath): return False
    video_exts = ('.mp4', '.mkv', '.avi', '.webm', '.mov', '.wmv', '.flv', '.m4v', '.ts')
    if filepath.lower().endswith(video_exts): return False
    try:
        with open(filepath, 'rb') as f:
            if f.read(2) != b'PK': return False
    except:
        return False
    import zipfile
    try:
        with zipfile.ZipFile(filepath, 'r') as z:
            _ = z.namelist()
        return True
    except:
        return False

def check_video_valid_ffmpeg(filepath):
    try:
        if not os.path.exists(filepath): return False
        result = subprocess.run(
            [FFPROBE_BIN, '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', filepath],
            capture_output=True, text=True, timeout=30
        )
        if 'audio' in result.stdout.lower(): return True
        result2 = subprocess.run(
            [FFPROBE_BIN, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', filepath],
            capture_output=True, text=True, timeout=30
        )
        if 'video' in result2.stdout.lower(): return True
        return False
    except:
        return False

def try_unzip_file(filepath, extract_dir, attempt=1):
    import zipfile
    try:
        if not zipfile.is_zipfile(filepath): return []
        extracted_files = []
        with zipfile.ZipFile(filepath, 'r') as zip_ref:
            file_list = zip_ref.namelist()
            zip_ref.extractall(extract_dir)
            for fname in file_list:
                fpath = os.path.join(extract_dir, fname)
                if os.path.exists(fpath) and is_video_file(fpath):
                    extracted_files.append(fpath)
        if extracted_files:
            try: os.remove(filepath)
            except: pass
        return extracted_files
    except:
        return []

async def process_downloaded_file(filepath, extract_dir=None):
    # A pathlib.Path would crash the .lower() check below; normalise to str.
    filepath = str(filepath)
    if not os.path.exists(filepath): return []
    directory = extract_dir or os.path.dirname(filepath)
    final_files = []

    if filepath.lower().endswith('.zip'):
        for attempt in range(1, 4):
            extracted = try_unzip_file(filepath, directory, attempt)
            if extracted:
                for f in extracted:
                    if is_video_file(f):
                        renamed = ensure_mp4_extension(f)
                        final_files.append(renamed)
                break
            else:
                if attempt < 3: await asyncio.sleep(2)
        return final_files if final_files else [filepath]

    if check_video_valid_ffmpeg(filepath):
        return [ensure_mp4_extension(filepath)]

    zip_path = filepath
    if not filepath.lower().endswith('.zip'):
        zip_path = filepath + '.zip'
        try: os.rename(filepath, zip_path)
        except: return [filepath]

    for attempt in range(1, 4):
        extracted = try_unzip_file(zip_path, directory, attempt)
        if extracted:
            for f in extracted:
                if check_video_valid_ffmpeg(f):
                    final_files.append(ensure_mp4_extension(f))
                else:
                    final_files.append(ensure_mp4_extension(f))
            break
        else:
            if attempt < 3: await asyncio.sleep(2)

    if not final_files:
        if zip_path != filepath and os.path.exists(zip_path):
            try: os.rename(zip_path, filepath)
            except: pass
        if os.path.exists(filepath):
            return [ensure_mp4_extension(filepath)]
        return []
    return final_files

def is_video_file(filepath):
    if not os.path.exists(filepath): return False
    video_extensions = ('.mp4', '.mkv', '.avi', '.webm', '.mov', '.wmv', '.flv', '.m4v', '.ts', '.mts')
    return filepath.lower().endswith(video_extensions)

def ensure_mp4_extension(filepath):
    if not os.path.exists(filepath): return filepath
    directory = os.path.dirname(filepath)
    filename = os.path.basename(filepath)
    if filename.lower().endswith('.mp4'): return filepath

    video_extensions = ['.mkv', '.avi', '.webm', '.mov', '.wmv', '.flv', '.m4v', '.ts', '.mts', '.zip']
    new_filename = filename
    for ext in video_extensions:
        if filename.lower().endswith(ext):
            new_filename = filename[:-len(ext)] + '.mp4'
            break
    if new_filename == filename and not filename.lower().endswith('.mp4'):
        new_filename = filename + '.mp4'

    new_filepath = os.path.join(directory, new_filename)
    try:
        os.rename(filepath, new_filepath)
        return new_filepath
    except:
        return filepath

def ensure_all_mp4(files_list):
    result = []
    for filepath in files_list:
        if not os.path.exists(filepath): continue
        result.append(ensure_mp4_extension(filepath))
    return result
