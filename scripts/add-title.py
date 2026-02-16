#!/usr/bin/env python3
"""Add a title text overlay to the beginning of a video using Sartoshi script font.
Centered text with semi-transparent dark backdrop, fades out over the scene.
Usage: python3 add-title.py input.mp4 output.mp4 "Title Text" [duration_secs]
"""
import sys, os, subprocess, tempfile, shutil, textwrap

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCENES_DIR = os.path.join(SCRIPT_DIR, '..')
FONT_PATH = os.path.join(SCENES_DIR, 'assets', 'SartoshiScript-Regular.otf')

def make_title_frames(text, width=1280, height=720, duration=3.0, fps=30):
    """Generate transparent title overlay PNGs — centered text with dark backdrop."""
    from PIL import Image, ImageDraw, ImageFont
    
    tmpdir = tempfile.mkdtemp(prefix='mfer-title-')
    num_frames = int(duration * fps)
    
    # Load font
    fontsize = 44
    font = ImageFont.truetype(FONT_PATH, fontsize)
    
    # Word-wrap text to fit width with padding
    max_text_width = width - 120  # 60px padding each side
    dummy = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    
    # Find optimal wrap width by testing character counts
    wrap_width = len(text)
    while wrap_width > 10:
        lines = textwrap.wrap(text, width=wrap_width)
        max_line_w = max(draw.textbbox((0, 0), line, font=font)[2] - draw.textbbox((0, 0), line, font=font)[0] for line in lines)
        if max_line_w <= max_text_width:
            break
        wrap_width -= 2
    
    # Shrink font if still too wide
    while wrap_width <= 12 and fontsize > 24:
        fontsize -= 2
        font = ImageFont.truetype(FONT_PATH, fontsize)
        lines = textwrap.wrap(text, width=wrap_width)
        max_line_w = max(draw.textbbox((0, 0), line, font=font)[2] - draw.textbbox((0, 0), line, font=font)[0] for line in lines)
        if max_line_w <= max_text_width:
            break
    
    lines = textwrap.wrap(text, width=wrap_width)
    
    # Calculate total text block size
    line_height = fontsize + 8
    total_text_h = line_height * len(lines)
    
    # Center vertically and horizontally
    block_y = (height - total_text_h) // 2
    
    fade_in = 0.4
    hold_end = duration - 0.8
    fade_out = 0.8
    
    for i in range(num_frames):
        t = i / fps
        
        if t < fade_in:
            alpha = t / fade_in
        elif t < hold_end:
            alpha = 1.0
        else:
            alpha = max(0, (duration - t) / fade_out)
        alpha = max(0, min(1, alpha))
        
        img = Image.new('RGBA', (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        
        # Calculate backdrop size from all lines
        max_line_w = 0
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=font)
            lw = bbox[2] - bbox[0]
            if lw > max_line_w:
                max_line_w = lw
        
        pad_x = 40
        pad_y = 24
        bg_left = (width - max_line_w) // 2 - pad_x
        bg_top = block_y - pad_y
        bg_right = (width + max_line_w) // 2 + pad_x
        bg_bottom = block_y + total_text_h + pad_y
        
        bg_alpha = int(160 * alpha)
        draw.rounded_rectangle(
            [bg_left, bg_top, bg_right, bg_bottom],
            radius=16,
            fill=(0, 0, 0, bg_alpha)
        )
        
        text_alpha = int(255 * alpha)
        shadow_alpha = int(140 * alpha)
        
        # Draw each line centered
        for li, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            lw = bbox[2] - bbox[0]
            x = (width - lw) // 2
            y = block_y + li * line_height
            
            # Shadow
            for ox in [-2, -1, 0, 1, 2]:
                for oy in [-2, -1, 0, 1, 2]:
                    if ox == 0 and oy == 0:
                        continue
                    draw.text((x + ox, y + oy), line, font=font, fill=(0, 0, 0, shadow_alpha))
            
            # Main text
            draw.text((x, y), line, font=font, fill=(255, 255, 255, text_alpha))
        
        img.save(os.path.join(tmpdir, f'title-{i:06d}.png'))
    
    return tmpdir, num_frames


def overlay_title(input_video, output_video, title_text, duration=3.0):
    """Overlay transparent title text over the beginning of the video."""
    
    print(f"🎬 Title overlay: \"{title_text}\" ({duration}s)", file=sys.stderr)
    
    title_dir, num_frames = make_title_frames(title_text, duration=duration)
    
    # Create title video with alpha (VP9 webm supports alpha)
    title_webm = os.path.join(title_dir, 'title.webm')
    subprocess.run([
        'ffmpeg', '-y', '-framerate', '30',
        '-i', os.path.join(title_dir, 'title-%06d.png'),
        '-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-crf', '18',
        '-b:v', '0', '-auto-alt-ref', '0',
        title_webm
    ], capture_output=True, timeout=60)
    
    overlay_src = title_webm
    if not os.path.exists(title_webm):
        # Fallback: ProRes with alpha
        title_mov = os.path.join(title_dir, 'title.mov')
        subprocess.run([
            'ffmpeg', '-y', '-framerate', '30',
            '-i', os.path.join(title_dir, 'title-%06d.png'),
            '-c:v', 'png', '-pix_fmt', 'rgba',
            title_mov
        ], capture_output=True, timeout=60)
        overlay_src = title_mov
    
    # Overlay title on video
    result = subprocess.run([
        'ffmpeg', '-y',
        '-i', input_video,
        '-i', overlay_src,
        '-filter_complex',
        f'[1:v]setpts=PTS-STARTPTS[title];[0:v][title]overlay=0:0:shortest=0:enable=\'between(t,0,{duration})\'[out]',
        '-map', '[out]', '-map', '0:a?',
        '-c:v', 'libx264', '-crf', '18', '-preset', 'fast',
        '-c:a', 'copy',
        output_video
    ], capture_output=True, timeout=120)
    
    shutil.rmtree(title_dir, ignore_errors=True)
    
    if os.path.exists(output_video) and os.path.getsize(output_video) > 1000:
        print(f"  ✅ Title overlay added ({duration}s)", file=sys.stderr)
        return True
    else:
        stderr = result.stderr.decode('utf-8', errors='replace')[-500:] if result.stderr else 'no stderr'
        print(f"  ⚠️ Title overlay failed: {stderr}", file=sys.stderr)
        return False


if __name__ == '__main__':
    if len(sys.argv) < 4:
        print("Usage: python3 add-title.py input.mp4 output.mp4 \"Title Text\" [duration_secs]")
        sys.exit(1)
    
    input_vid = sys.argv[1]
    output_vid = sys.argv[2]
    title = sys.argv[3]
    dur = float(sys.argv[4]) if len(sys.argv) > 4 else 3.0
    
    success = overlay_title(input_vid, output_vid, title, duration=dur)
    sys.exit(0 if success else 1)
