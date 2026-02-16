#!/usr/bin/env python3
"""Add TTS voice audio to a mfer scene video.

Usage:
  python3 add-audio.py scene.jsonl video.mp4 output.mp4
  python3 add-audio.py scene.jsonl video.mp4 output.mp4 --bgm lofi

Reads JSONL for say events, generates voice audio with Piper TTS,
and mixes onto the video at correct timestamps.
"""

import json, os, sys, subprocess, tempfile, argparse

SCENES_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOICES_DIR = os.path.join(SCENES_DIR, "voices")
BGM_DIR = os.path.join(SCENES_DIR, "bgm")
PIPER = os.path.expanduser("~/Library/Python/3.9/bin/piper")

# Piper voice models (local, $0)
PIPER_VOICES = [
    os.path.join(VOICES_DIR, "lessac.onnx"),   # voice 1
    os.path.join(VOICES_DIR, "ryan.onnx"),      # voice 2
]

# OpenAI TTS voices (paid tier) — varied, natural-sounding
OPENAI_VOICES = ["onyx", "echo", "fable", "alloy", "nova", "shimmer"]

def generate_voice_piper(text, voice_model, output_path, speed=1.0):
    """Generate TTS audio with Piper (local, $0)."""
    cmd = f'echo {json.dumps(text)} | {PIPER} --model {voice_model} --output_file {output_path}'
    if speed != 1.0:
        cmd += f' --length_scale {1.0/speed}'
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        print(f"  ⚠️ Piper TTS failed for: {text[:40]}... ({result.stderr[:100]})", file=sys.stderr)
        return False
    return os.path.exists(output_path)


def generate_voice_openai(text, voice_name, output_path, speed=1.0):
    """Generate TTS audio with OpenAI (paid tier)."""
    import urllib.request
    
    # Load API key
    api_key = os.environ.get('OPENAI_API_KEY', '')
    # Skip if env var is an unexpanded shell reference
    if api_key.startswith('$'):
        api_key = ''
    if not api_key:
        # Try multiple locations for .env.local
        for env_candidate in [
            os.path.join(SCENES_DIR, '..', '..', '.env.local'),
            os.path.join(SCENES_DIR, '..', '.env.local'),
            os.path.expanduser('~/.openclaw/workspace/.env.local'),
        ]:
            env_local = env_candidate
            if os.path.exists(env_local):
                break
        if os.path.exists(env_local):
            with open(env_local) as f:
                for line in f:
                    line = line.strip()
                    if line.startswith('#'):
                        continue
                    if 'OPENAI_API_KEY' in line and '=' in line:
                        val = line.split('=', 1)[1].strip().strip("'\"")
                        if val.startswith('sk-'):
                            api_key = val
                            break
    if not api_key:
        print(f"  ⚠️ No OPENAI_API_KEY found", file=sys.stderr)
        return False
    
    payload = json.dumps({
        "model": "tts-1",
        "input": text,
        "voice": voice_name,
        "speed": speed,
        "response_format": "wav",
    }).encode()
    
    req = urllib.request.Request(
        "https://api.openai.com/v1/audio/speech",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
    )
    
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            with open(output_path, 'wb') as f:
                f.write(resp.read())
        return os.path.exists(output_path)
    except Exception as e:
        print(f"  ⚠️ OpenAI TTS failed for: {text[:40]}... ({e})", file=sys.stderr)
        return False


def sanitize_tts_text(text):
    """Replace unicode characters that TTS engines read literally."""
    replacements = {
        '\u2019': "'",   # right single quote → apostrophe
        '\u2018': "'",   # left single quote → apostrophe
        '\u201c': '"',   # left double quote
        '\u201d': '"',   # right double quote
        '\u2014': ' - ', # em dash
        '\u2013': ' - ', # en dash
        '\u2026': '...', # ellipsis character
        '\u00e9': 'e',   # accented e
        '\u00e8': 'e',   # accented e
        '\u2022': '',    # bullet
        '\u00a0': ' ',   # non-breaking space
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    # Strip any remaining non-ASCII that might cause issues
    text = text.encode('ascii', 'ignore').decode('ascii')
    # Fix TTS pronunciation: "ai" alone reads as "eye", spell it out
    import re
    text = re.sub(r'\bai\b', 'A.I.', text, flags=re.IGNORECASE)
    text = re.sub(r'\bais\b', 'A.I.s', text, flags=re.IGNORECASE)
    return text


def generate_voice(text, voice_ref, output_path, speed=1.0, engine="piper"):
    """Generate TTS audio — dispatches to piper or openai."""
    text = sanitize_tts_text(text)
    if engine == "openai":
        return generate_voice_openai(text, voice_ref, output_path, speed)
    else:
        return generate_voice_piper(text, voice_ref, output_path, speed)


def get_audio_duration(path):
    """Get duration of audio file in seconds."""
    result = subprocess.run(
        ['ffprobe', '-v', 'quiet', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
        capture_output=True, text=True
    )
    try:
        return float(result.stdout.strip())
    except:
        return 0


def main():
    parser = argparse.ArgumentParser(description='Add TTS audio to mfer scene video')
    parser.add_argument('jsonl', help='Scene JSONL file')
    parser.add_argument('video', help='Input video file')
    parser.add_argument('output', help='Output video file')
    parser.add_argument('--bgm', help='Background music file or preset name', default=None)
    parser.add_argument('--bgm-volume', type=float, default=0.15, help='BGM volume (0-1)')
    parser.add_argument('--voice-volume', type=float, default=0.9, help='Voice volume (0-1)')
    parser.add_argument('--speed', type=float, default=1.1, help='Voice speed multiplier')
    parser.add_argument('--tts', choices=['piper', 'openai'], default='piper', help='TTS engine (piper=local/$0, openai=paid)')
    args = parser.parse_args()
    
    tts_engine = args.tts
    voice_list = OPENAI_VOICES if tts_engine == "openai" else PIPER_VOICES
    print(f"🔊 TTS engine: {tts_engine}", file=sys.stderr)

    # Parse JSONL for say events with timestamps
    events = []
    with open(args.jsonl) as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))

    # Calculate timestamps for each event
    say_events = []
    current_time = 0.0
    char_voice_map = {}  # character id → voice index
    voice_idx = 0

    for evt in events:
        e = evt.get('event', '')
        if e == 'say':
            char_id = evt.get('id', '')
            # Assign voice to character
            if char_id not in char_voice_map:
                char_voice_map[char_id] = voice_idx % len(voice_list)
                voice_idx += 1
            
            say_events.append({
                'text': evt.get('text', ''),
                'start': current_time,
                'duration': evt.get('duration', 2000) / 1000.0,
                'char_id': char_id,
                'voice_idx': char_voice_map[char_id],
            })
        
        current_time += evt.get('sleep', 0)

    if not say_events:
        print("No say events found, copying video as-is", file=sys.stderr)
        subprocess.run(['cp', args.video, args.output])
        return

    print(f"🎙️  Generating {len(say_events)} voice clips ({tts_engine})...", file=sys.stderr)
    voice_names = {k: (voice_list[v] if tts_engine == "openai" else os.path.basename(voice_list[v]).replace('.onnx','')) for k,v in char_voice_map.items()}
    print(f"   Characters: {voice_names}", file=sys.stderr)

    # Generate voice clips
    tmpdir = tempfile.mkdtemp(prefix='mfer-audio-')
    voice_clips = []

    for i, se in enumerate(say_events):
        clip_path = os.path.join(tmpdir, f'voice_{i:03d}.wav')
        voice_ref = voice_list[se['voice_idx']]
        
        if generate_voice(se['text'], voice_ref, clip_path, speed=args.speed, engine=tts_engine):
            actual_dur = get_audio_duration(clip_path)
            voice_clips.append({
                'path': clip_path,
                'start': se['start'],
                'target_dur': se['duration'],
                'actual_dur': actual_dur,
                'text': se['text'][:40],
            })
            print(f"   ✅ [{se['char_id']}] {se['text'][:40]}... ({actual_dur:.1f}s)", file=sys.stderr)
        else:
            print(f"   ❌ [{se['char_id']}] {se['text'][:40]}...", file=sys.stderr)

    if not voice_clips:
        print("No voice clips generated, copying video as-is", file=sys.stderr)
        subprocess.run(['cp', args.video, args.output])
        return

    # Build ffmpeg filter graph to mix voices onto video
    # Input 0: video, Inputs 1+: voice clips, optional last: BGM
    inputs = ['-i', args.video]
    for vc in voice_clips:
        inputs.extend(['-i', vc['path']])

    bgm_input_idx = None
    if args.bgm:
        bgm_path = args.bgm
        # Check if it's a preset name
        if not os.path.exists(bgm_path):
            bgm_path = os.path.join(BGM_DIR, f"{args.bgm}.mp3")
        if not os.path.exists(bgm_path):
            bgm_path = os.path.join(BGM_DIR, f"{args.bgm}.wav")
        if os.path.exists(bgm_path):
            inputs.extend(['-i', bgm_path])
            bgm_input_idx = len(voice_clips) + 1
            print(f"🎵 Adding BGM: {os.path.basename(bgm_path)}", file=sys.stderr)

    # Build filter_complex
    filters = []
    mix_inputs = []

    # Create silent base audio matching video duration
    video_dur_result = subprocess.run(
        ['ffprobe', '-v', 'quiet', '-show_entries', 'format=duration', '-of', 'csv=p=0', args.video],
        capture_output=True, text=True
    )
    video_dur = float(video_dur_result.stdout.strip())

    # Generate silence as base
    filters.append(f'anullsrc=r=22050:cl=mono[silence]')
    filters.append(f'[silence]atrim=0:{video_dur:.2f}[base]')

    # Delay each voice clip to its start time
    for i, vc in enumerate(voice_clips):
        input_idx = i + 1
        delay_ms = int(vc['start'] * 1000)
        filters.append(f'[{input_idx}:a]volume={args.voice_volume},adelay={delay_ms}|{delay_ms},apad=whole_dur={video_dur:.2f}[v{i}]')
        mix_inputs.append(f'[v{i}]')

    # Mix all voices together
    n_voice = len(voice_clips)
    all_voice_inputs = '[base]' + ''.join(mix_inputs)
    filters.append(f'{all_voice_inputs}amix=inputs={n_voice + 1}:duration=first:dropout_transition=0:normalize=0[voices_raw]')
    # Boost voice mix (amix with normalize=0 preserves levels, then we amplify)
    filters.append(f'[voices_raw]volume=3.0[voices]')

    # Add BGM if present
    if bgm_input_idx is not None:
        filters.append(f'[{bgm_input_idx}:a]volume={args.bgm_volume},aloop=loop=-1:size=2e+09,atrim=0:{video_dur:.2f}[bgm]')
        filters.append(f'[voices][bgm]amix=inputs=2:duration=first:dropout_transition=0[final]')
        audio_out = '[final]'
    else:
        audio_out = '[voices]'

    filter_str = ';'.join(filters)

    # Build ffmpeg command
    cmd = ['ffmpeg', '-y'] + inputs + [
        '-filter_complex', filter_str,
        '-map', '0:v',
        '-map', audio_out,
        '-c:v', 'copy',
        '-c:a', 'aac',
        '-b:a', '128k',
        '-shortest',
        args.output
    ]

    print(f"🎬 Mixing audio...", file=sys.stderr)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    
    if result.returncode == 0:
        size_mb = os.path.getsize(args.output) / 1024 / 1024
        print(f"✅ Output: {args.output} ({size_mb:.1f}MB)", file=sys.stderr)
    else:
        print(f"❌ ffmpeg failed: {result.stderr[-300:]}", file=sys.stderr)
        sys.exit(1)

    # Cleanup
    import shutil
    shutil.rmtree(tmpdir)
    print("🧹 Cleanup done", file=sys.stderr)


if __name__ == '__main__':
    main()
