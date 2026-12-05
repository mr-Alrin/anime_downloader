





import asyncio
import os
import subprocess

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
