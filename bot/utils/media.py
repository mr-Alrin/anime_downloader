




import asyncio
import json
import os
import re
import subprocess
import time
import traceback

from bot.config import FFMPEG_BIN, FFPROBE_BIN
from .formatting import clean_anime_name, extract_season_episode_from_filename, fmt_bytes


def get_audio_language(video_path):
    try:
        result = subprocess.run(
            [FFPROBE_BIN, '-v', 'quiet', '-print_format', 'json', '-show_streams', video_path],
            capture_output=True, text=True, timeout=30
        )
        data = json.loads(result.stdout)

        languages = []
        for stream in data.get('streams', []):
            if stream.get('codec_type') == 'audio':
                tags = stream.get('tags', {})
                lang = tags.get('language', tags.get('LANGUAGE', ''))
                title = tags.get('title', tags.get('TITLE', ''))

                title_lower = title.lower() if title else ''

                if lang:
                    lang_map = {
                        'hin': 'Hindi', 'hindi': 'Hindi', 'hi': 'Hindi',
                        'eng': 'English', 'english': 'English', 'en': 'English',
                        'jpn': 'Japanese', 'japanese': 'Japanese', 'ja': 'Japanese', 'jp': 'Japanese',
                        'tam': 'Tamil', 'tamil': 'Tamil', 'ta': 'Tamil',
                        'tel': 'Telugu', 'telugu': 'Telugu', 'te': 'Telugu',
                        'kor': 'Korean', 'korean': 'Korean', 'ko': 'Korean',
                        'chi': 'Chinese', 'chinese': 'Chinese', 'zh': 'Chinese',
                        'ben': 'Bengali', 'bengali': 'Bengali', 'bn': 'Bengali',
                        'mar': 'Marathi', 'marathi': 'Marathi', 'mr': 'Marathi',
                        'und': 'Unknown',
                    }
                    lang_name = lang_map.get(lang.lower(), lang.capitalize())
                    if lang_name not in languages and lang_name != 'Unknown':
                        languages.append(lang_name)

                if 'hindi' in title_lower and 'Hindi' not in languages:
                    languages.append('Hindi')
                elif 'english' in title_lower and 'English' not in languages:
                    languages.append('English')
                elif 'japanese' in title_lower and 'Japanese' not in languages:
                    languages.append('Japanese')

        if languages:
            return ', '.join(languages)

        filename = os.path.basename(video_path).lower()
        if 'hindi' in filename or 'hin' in filename:
            return 'Hindi'
        elif 'english' in filename or 'eng' in filename:
            return 'English'
        elif 'japanese' in filename or 'jpn' in filename:
            return 'Japanese'
        elif 'dual' in filename:
            return 'Dual Audio'
        elif 'multi' in filename:
            return 'Multi Audio'

        return "Unknown"

    except Exception as e:
        print(f"Language detection error: {e}")
        return "Unknown"




def get_audio_language_strict(video_path):
    try:
        result = subprocess.run(
            [FFPROBE_BIN, '-v', 'quiet', '-print_format', 'json', '-show_streams', video_path],
            capture_output=True, text=True, timeout=30
        )
        data = json.loads(result.stdout)

        iso_to_name = {
            'hin': 'Hindi', 'hindi': 'Hindi', 'hi': 'Hindi',
            'eng': 'English', 'english': 'English', 'en': 'English',
            'jpn': 'Japanese', 'japanese': 'Japanese', 'ja': 'Japanese', 'jp': 'Japanese',
            'tam': 'Tamil', 'tamil': 'Tamil', 'ta': 'Tamil',
            'tel': 'Telugu', 'telugu': 'Telugu', 'te': 'Telugu',
            'kor': 'Korean', 'korean': 'Korean', 'ko': 'Korean',
            'chi': 'Chinese', 'chinese': 'Chinese', 'zh': 'Chinese',
            'ben': 'Bengali', 'bengali': 'Bengali', 'bn': 'Bengali',
            'mar': 'Marathi', 'marathi': 'Marathi', 'mr': 'Marathi',
        }

        detected = []
        seen = set()
        audio_count = 0

        for stream in data.get('streams', []):
            if stream.get('codec_type') == 'audio':
                audio_count += 1
                tags = stream.get('tags', {})
                lang = tags.get('language', tags.get('LANGUAGE', '')).lower().strip()
                title = tags.get('title', tags.get('TITLE', '')).lower().strip()

                name = None


                if lang and lang != 'und':
                    name = iso_to_name.get(lang)


                if not name and title:
                    for lang_name in ['Hindi', 'English', 'Tamil', 'Telugu', 'Japanese', 'Korean', 'Chinese']:
                        if re.search(r'\b' + lang_name + r'\b', title, re.I):
                            name = lang_name
                            break

                if name and name not in seen:
                    detected.append(name)
                    seen.add(name)

        if detected:
            return ', '.join(detected)


        if audio_count > 1:
            return f"Multi Audio ({audio_count} tracks)"
        elif audio_count == 1:
            return "Audio"

        return "No Audio"

    except Exception as e:
        print(f"Language detection error: {e}")
        return None




async def filter_audio(input_path, languages, output_dir):
    try:
        print(f"   🎧 Audio Filter: {languages}")

        result = subprocess.run(
            [FFPROBE_BIN, '-v', 'quiet', '-print_format', 'json', '-show_streams', input_path],
            capture_output=True, text=True, timeout=30
        )
        data = json.loads(result.stdout)

        audio_tracks = []
        for stream in data.get('streams', []):
            if stream.get('codec_type') == 'audio':
                tags = stream.get('tags', {})
                lang_code = tags.get('language', tags.get('LANGUAGE', 'und')).lower().strip()
                title = tags.get('title', tags.get('TITLE', '')).strip()
                audio_tracks.append({
                    'index': stream['index'],
                    'lang': lang_code,
                    'title': title
                })

        if not audio_tracks:
            print(f"   ⚠️ No audio tracks found!")
            return input_path

        iso_to_name = {
            'hin': 'Hindi', 'eng': 'English', 'tam': 'Tamil',
            'tel': 'Telugu', 'jpn': 'Japanese', 'kor': 'Korean',
            'chi': 'Chinese', 'ben': 'Bengali', 'mar': 'Marathi',
            'und': 'Undefined'
        }

        print(f"   📊 Audio tracks: {len(audio_tracks)}")
        for t in audio_tracks:
            name = iso_to_name.get(t['lang'], t['lang'])
            print(f"      Stream {t['index']}: [{t['lang']}] = {name}")

        lang_to_iso = {
            'hindi': 'hin', 'english': 'eng', 'tamil': 'tam',
            'telugu': 'tel', 'japanese': 'jpn', 'korean': 'kor',
            'chinese': 'chi', 'bengali': 'ben', 'marathi': 'mar',
            'hin': 'hin', 'eng': 'eng', 'tam': 'tam', 'tel': 'tel',
            'jpn': 'jpn', 'kor': 'kor', 'chi': 'chi', 'ben': 'ben',
            'mar': 'mar'
        }

        req_langs = [l.strip().lower() for l in languages.replace('+', ',').split(',')]

        if 'all' in req_langs:
            print(f"   ℹ️ 'All' requested, no filtering needed")
            return input_path

        req_iso = set()
        for req in req_langs:
            if req in lang_to_iso:
                req_iso.add(lang_to_iso[req])
            else:
                req_iso.add(req)

        print(f"   🎯 Looking for ISO codes: {req_iso}")

        keep_indices = []
        for track in audio_tracks:
            track_name = iso_to_name.get(track['lang'], track['lang'])
            if track['lang'] in req_iso:
                keep_indices.append(track['index'])
                print(f"   ✅ KEEP  stream {track['index']}: {track_name} ({track['lang']})")
            else:
                print(f"   ❌ SKIP  stream {track['index']}: {track_name} ({track['lang']})")

        if not keep_indices:
            print(f"   ⚠️ No exact match! Trying title-based fallback...")
            for track in audio_tracks:
                for req in req_langs:
                    if re.search(r'\b' + re.escape(req) + r'\b', track['title'], re.I):
                        if track['index'] not in keep_indices:
                            keep_indices.append(track['index'])
                            print(f"   ✅ KEEP (title match) stream {track['index']}: '{track['title']}'")

        if not keep_indices:
            keep_indices = [audio_tracks[0]['index']]
            print(f"   ⚠️ No match at all! Keeping first audio track")

        if len(keep_indices) >= len(audio_tracks):
            print(f"   ℹ️ All {len(audio_tracks)} tracks match, no filtering needed")
            return input_path

        base_name = os.path.splitext(os.path.basename(input_path))[0]
        output_path = os.path.join(output_dir, f"af_{int(time.time())}_{base_name}.mkv")

        cmd = [
            FFMPEG_BIN, '-y',
            '-i', input_path,
            '-map', '0:v:0'
        ]

        for idx in keep_indices:
            cmd.extend(['-map', f'0:{idx}'])

        cmd.extend([
            '-map', '0:s?',
            '-c', 'copy',
            '-max_muxing_queue_size', '1024',
            output_path
        ])

        print(f"   🔧 Running FFmpeg: keeping {len(keep_indices)}/{len(audio_tracks)} tracks")

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        _, stderr = await process.communicate()

        if os.path.exists(output_path) and os.path.getsize(output_path) > 1024 * 1024:
            orig_size = os.path.getsize(input_path)
            new_size = os.path.getsize(output_path)
            print(f"   ✅ Filter SUCCESS: {fmt_bytes(orig_size)} → {fmt_bytes(new_size)}")
            return output_path
        else:
            if os.path.exists(output_path):
                try: os.remove(output_path)
                except: pass
            return input_path

    except Exception as e:
        print(f"   ❌ Filter error: {e}")
        traceback.print_exc()
        return input_path

def get_real_quality(video_path):
    try:
        result = subprocess.run(
            [FFPROBE_BIN, '-v', 'quiet', '-print_format', 'json', '-show_streams', video_path],
            capture_output=True, text=True, timeout=30
        )
        data = json.loads(result.stdout)
        for stream in data.get('streams', []):
            if stream.get('codec_type') == 'video':
                height = stream.get('height', 0)
                if height >= 1080: return "1080P FHD"
                elif height >= 720: return "720P HD"
                elif height >= 480: return "480P SD"
                elif height >= 360: return "360P SD"
                else: return f"{height}P"
        return "Unknown Quality"
    except Exception as e:
        return "Unknown Quality"

async def apply_metadata(input_path, tag, filename, season=None, episode=None, quality=None):
    process = None
    try:
        if not os.path.exists(input_path) or os.path.getsize(input_path) < 1024 * 1024:
            return input_path

        probe_result = subprocess.run(
            [FFPROBE_BIN, '-v', 'quiet', '-print_format', 'json', '-show_streams', input_path],
            capture_output=True, text=True, timeout=60
        )
        if probe_result.returncode != 0:
            return input_path

        streams_data = json.loads(probe_result.stdout)
        streams = streams_data.get('streams', [])
        output_dir = os.path.dirname(input_path)

        base_name = os.path.splitext(filename)[0]
        base_name = re.sub(r'^meta_\d+_', '', base_name)
        base_name = re.sub(r'^\[@?\w+\]\s*', '', base_name)

        anime_name = clean_anime_name(base_name)

        if season is None or episode is None:
            file_season, file_episode = extract_season_episode_from_filename(filename)
            if season is None: season = file_season
            if episode is None: episode = file_episode

        if quality is None:
            quality = get_real_quality(input_path)

        quality_short = None
        if quality:
            qual_match = re.search(r'(\d{3,4})', str(quality))
            if qual_match:
                quality_short = qual_match.group(1) + 'p'

        smart_filename = anime_name
        if season is not None and episode is not None:
            smart_filename += f" S{season} Ep{episode}"
        elif episode is not None:
            smart_filename += f" Ep{episode}"
        if quality_short:
            smart_filename += f" {quality_short}"

        smart_filename = re.sub(r'\s+', ' ', smart_filename).strip()
        output_path = os.path.join(output_dir, f"meta_{int(time.time())}_{tag}_{smart_filename}.mkv")
        meta_title = f"[{tag}] {smart_filename}"

        cmd = [
            FFMPEG_BIN, '-y', '-i', input_path, '-map', '0', '-c', 'copy',
            '-metadata', f'title={meta_title}',
            '-metadata', f'artist={tag}',
            '-metadata', f'author={tag}',
            '-metadata', f'album={tag}',
            '-metadata', f'comment={tag}',
            '-metadata', f'description={tag}',
            '-metadata', f'show={tag}',
            '-metadata', f'encoder={tag}',
        ]

        video_idx = audio_idx = sub_idx = 0
        for stream in streams:
            stream_type = stream.get('codec_type', '')
            if stream_type == 'video':
                stream_title = f"{tag} [{quality_short or 'Video'}]"
                cmd.extend([f'-metadata:s:v:{video_idx}', f'title={stream_title}', f'-metadata:s:v:{video_idx}', f'handler_name={tag}'])
                video_idx += 1
            elif stream_type == 'audio':
                tags = stream.get('tags', {})
                lang = tags.get('language', tags.get('LANGUAGE', '')).lower()
                lang_map = {'hin': 'Hindi', 'eng': 'English', 'tam': 'Tamil', 'tel': 'Telugu', 'jpn': 'Japanese', 'kor': 'Korean'}
                lang_name = lang_map.get(lang, lang.capitalize() if lang else 'Audio')
                stream_title = f"{tag} [{lang_name}]"
                cmd.extend([f'-metadata:s:a:{audio_idx}', f'title={stream_title}', f'-metadata:s:a:{audio_idx}', f'handler_name={tag}'])
                audio_idx += 1
            elif stream_type == 'subtitle':
                cmd.extend([f'-metadata:s:s:{sub_idx}', f'title={tag}', f'-metadata:s:s:{sub_idx}', f'handler_name={tag}'])
                sub_idx += 1

        cmd.append(output_path)
        process = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        await asyncio.wait_for(process.communicate(), timeout=300)

        if os.path.exists(output_path) and os.path.getsize(output_path) > 1024:
            return output_path
        return input_path
    except Exception as e:
        if process:
            try: process.kill()
            except: pass
        return input_path




def video_info(p):
    try:
        r = subprocess.run(
            [FFPROBE_BIN,'-v','quiet','-print_format','json','-show_format','-show_streams',p],
            capture_output=True, text=True, timeout=30
        )
        d = json.loads(r.stdout)
        dur = int(float(d.get('format',{}).get('duration',0)))
        w, h = 1280, 720
        for s in d.get('streams',[]):
            if s.get('codec_type') == 'video':
                w, h = s.get('width',1280), s.get('height',720)
                break
        return dur, w, h
    except:
        return 0, 1280, 720


def make_thumb(v, o):
    # Try several timestamps: a frame at 5s can be black/missing on
    # some files (then the post showed no thumbnail at all). 30s and
    # 1s are fallbacks.
    for ts in ('00:00:05', '00:00:30', '00:00:01'):
        try:
            subprocess.run(
                [FFMPEG_BIN, '-y', '-ss', ts, '-i', v, '-vframes', '1', '-vf', 'scale=320:-1', '-q:v', '2', o],
                capture_output=True, timeout=30
            )
            if os.path.exists(o) and os.path.getsize(o) > 0:
                return o
        except Exception as e:
            print(f"Thumbnail error ({ts}): {e}")
    return None


def fmt_dur(s):
    if s <= 0:
        return "00:00"
    h, m, sec = int(s // 3600), int((s % 3600) // 60), int(s % 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{sec:02d}"
    return f"{m:02d}:{sec:02d}"
