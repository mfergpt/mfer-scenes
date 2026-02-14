#!/usr/bin/env python3
"""Generate a scene script (JSONL events) from a text prompt using a local or remote LLM."""

import json, os, sys, subprocess, re, random, datetime, glob

SCENES_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(SCENES_DIR, "models")
WORLDS_DIR = os.path.join(SCENES_DIR, "worlds")
CATALOG_PATH = os.path.join(SCENES_DIR, "animation-catalog.json")
CDN = "https://cybermfers.sfo3.digitaloceanspaces.com/cybermfers/private/assets/glb"
MAX_MFER_ID = 10020

def download_model(mfer_id):
    """Download a cybermfer GLB model if not cached locally. Returns model name or None."""
    model_name = f"worker-{mfer_id}"
    local_path = os.path.join(MODELS_DIR, f"{model_name}.glb")
    if os.path.exists(local_path):
        return model_name
    url = f"{CDN}/{mfer_id}.glb"
    print(f"⬇️  Downloading mfer #{mfer_id}...", file=sys.stderr)
    try:
        import urllib.request
        urllib.request.urlretrieve(url, local_path)
        size_mb = os.path.getsize(local_path) / 1024 / 1024
        print(f"   ✅ Saved ({size_mb:.1f}MB)", file=sys.stderr)
        return model_name
    except Exception as e:
        print(f"   ❌ Failed to download mfer #{mfer_id}: {e}", file=sys.stderr)
        if os.path.exists(local_path):
            os.remove(local_path)
        return None

def ensure_model(identifier):
    """Ensure a model is available. Downloads if needed. Returns model name."""
    if identifier == 'mfergpt':
        return 'mfergpt'
    try:
        mfer_id = int(identifier)
        if 0 <= mfer_id <= MAX_MFER_ID:
            return download_model(mfer_id)
    except ValueError:
        pass
    return None

def parse_characters_from_prompt(prompt):
    """Extract mfer IDs and 'mfergpt' from the prompt text."""
    characters = []
    # Match patterns: "mfer 8292", "mfer #8292", "mfer#8292", "#8292"
    for m in re.finditer(r'mfer\s*#?\s*(\d+)', prompt, re.IGNORECASE):
        mid = int(m.group(1))
        if 0 <= mid <= MAX_MFER_ID:
            characters.append(str(mid))
    # Match "mfergpt" or "mferGPT"
    if re.search(r'\bmfergpt\b', prompt, re.IGNORECASE):
        characters.append('mfergpt')
    return characters

def get_random_mfer_id(exclude=None):
    """Pick a random mfer ID from the full 0-10020 range."""
    exclude = exclude or set()
    for _ in range(50):  # try up to 50 times to avoid collisions
        mid = random.randint(0, MAX_MFER_ID)
        if mid not in exclude:
            return mid
    return random.randint(0, MAX_MFER_ID)

def get_local_models():
    models = []
    for f in os.listdir(MODELS_DIR):
        m = re.match(r'worker-(\d+)\.glb', f)
        if m: models.append(f"worker-{m.group(1)}")
    return models

def get_world_list():
    worlds = []
    for f in sorted(os.listdir(WORLDS_DIR)):
        if f.endswith('.json'):
            with open(os.path.join(WORLDS_DIR, f)) as fh:
                w = json.load(fh)
                worlds.append({"file": f.replace('.json',''), "desc": w.get('description', w.get('name', f))})
    return worlds

def get_useful_animations():
    """Load animations from catalog, grouped by category."""
    if not os.path.exists(CATALOG_PATH):
        return {}
    try:
        with open(CATALOG_PATH) as f:
            cat = json.load(f)
        # Support both formats: {animations: {name: cat}, by_category: {...}} or {name: {category:...}}
        by_cat = cat.get('by_category', {})
        if by_cat:
            # Filter out less useful categories for scene scripting
            skip_cats = {'weapon', 'exercise', 'crouch', 'death', 'turn', 'other', 'jump', 'run', 'fight'}
            useful = {}
            for cat_name, anims in by_cat.items():
                if cat_name not in skip_cats:
                    useful[cat_name] = [{"name": a} for a in anims[:15]]  # limit per category
            return useful
        return {}
    except:
        return {}

def get_examples(style):
    """Load example scenes as few-shot context."""
    examples_dir = os.path.join(SCENES_DIR, 'examples')
    if not os.path.isdir(examples_dir):
        return ""
    
    # Map styles to example files — show 2 examples for variety
    style_map = {
        'vine': ['vine-pump.jsonl', 'vine-gm.jsonl'],
        'short': ['short-bar.jsonl', 'vine-pump.jsonl'],
        'skit': ['short-bar.jsonl', 'short-debate.jsonl'],
    }
    files = style_map.get(style, ['short-bar.jsonl', 'vine-pump.jsonl'])
    
    sections = []
    for fname in files[:2]:  # 2 examples for strong few-shot learning
        fpath = os.path.join(examples_dir, fname)
        if os.path.exists(fpath):
            with open(fpath) as f:
                content = f.read().strip()
            sections.append(f"### Example: {fname}\n```\n{content}\n```")
    
    if sections:
        return "\n## Example Scenes (follow this quality level)\n" + "\n\n".join(sections) + "\n"
    return ""

def build_system_prompt(style="vine"):
    """Build the system prompt with all context."""
    
    # Load animation catalog
    useful_anims = get_useful_animations()
    anim_section = ""
    if useful_anims:
        anim_section = "\n## Available Animations by Category\n"
        for cat, anims in sorted(useful_anims.items()):
            sample = anims[:8]  # show up to 8 per category
            names = ", ".join(a['name'] for a in sample)
            anim_section += f"**{cat}** ({len(anims)} total): {names}\n"
    else:
        anim_section = """
## Confirmed Working Animations
- Happy_Walking_Forward_InPlace — walk cycle
- Standing_Idle — neutral standing  
- Male_Cheering_With_Two_Fists_Pump — celebration
- Being_Terrified_While_Standing — fear/shock
- Standing_Arguing_With_Another_Person — argument
- Boxing_Taunt — confrontation
- Covering_Face_In_Shame_After_Defeat — defeat/embarrassment
- Hard_Head_Nod_Yes — quick agreement
- Thoughtfully_Nodding_Head_Yes — thoughtful agreement
- Sitting_At_A_Computer_And_Typing — working
"""

    # World list
    worlds = get_world_list()
    world_section = "\n## Available Worlds\n"
    for w in worlds:
        world_section += f"- **{w['file']}**: {w['desc']}\n"
    
    duration_guide = {
        "vine": "6-12 seconds. 1-2 characters MAX. Quick cuts, punchy dialogue. 3-5 speech beats total.",
        "short": "20-40 seconds. 1-3 characters. Clear setup/punchline structure.",
        "skit": "45-90 seconds. 2-4 characters. Multiple acts, character development.",
    }
    
    return f"""You are an expert 3D scene script writer for mfer animated shorts. You create cinematic, engaging, fluid animations. Output JSONL events that control a Three.js scene.

## Event Format
One JSON object per line. Every event MUST have "event" field. Add "sleep" field (seconds to wait AFTER this event).

## Event Types
- clear: Reset scene. Always start with this. sleep:0.5
- camera: pos:{{{{x,y,z}}}}, lookAt:{{{{x,y,z}}}}, duration (ms for tween). sleep:0.3-1
  - Shortcut: preset:"wide"|"medium"|"close"|"left"|"right"|"high"|"low"|"orbit_start"|"dutch" — applies named camera position
  - Example: {{"event":"camera","preset":"wide","duration":1500,"sleep":1.0}}
- spawn: id, model, animation, pos:{{{{x,y,z}}}}, rotation (radians). sleep:0.2-0.5
  - If "traits" field is provided instead of "model", spawns a custom mfer from traits: traits:{{{{type,eyes,headphones,mouth,smoke,...}}}}
  - Characters appear instantly at their position by default — they're just THERE when the scene starts.
  - spawnMode: "instant" (default — just appears), "walk-in" (walks from offscreen — ONLY use when a character arrives mid-scene as part of the story)
- despawn: id. Character walks offscreen. sleep:3-4. ONLY use when a character needs to LEAVE as part of the story. Most scenes don't need despawn at all.
- move: id, x, z, speed (0.4-0.7). Walk anim auto-plays. sleep: distance/speed seconds
- anim: id, animation. sleep:0.3-0.8
- face: id, target (another character id OR "camera"). sleep:0.2
- say: id, text, duration (ms, ~100ms per word). sleep: duration/1000 + 0.3
- think: id, text, duration (ms). sleep: duration/1000 + 0.3
- status: Main mferGPT robot state: status, thought, speech. sleep:1-2

## ⚡ ANIMATION DIRECTION RULES (CRITICAL — follow these precisely)

### Characters MUST face each other when talking
- After spawning/moving characters into position, ALWAYS use "face" events so they look at each other
- When character A speaks TO character B, A should already be facing B
- The LISTENER should face the SPEAKER too
- Pattern: face → say (not say → face)
- Use {{{{"event":"face","id":"m1","target":"m2","sleep":0.2}}}} before dialogue

### Every character gets a UNIQUE spawn animation
- NEVER give two characters the same spawn animation
- Mix idle variants: Standing_Idle, Thinking_While_Standing, General_Conversation, Acknowledging_Gesture
- For groups: pick DIFFERENT animations per character (one drinks, one nods, one gestures, one is idle)

### Animation variety during dialogue
- The LISTENER should react while the SPEAKER talks — nod, gesture, shift weight
- After someone speaks, change the listener's animation to show reaction
- NEVER use the same animation twice in a row for the same character
- Use DIFFERENT animations for similar emotions. For celebration: Male_Cheering_With_Two_Fists_Pump for one char, High_Enthusiasm_Fist_Pump for another, Celebrating_After_A_Win for a third
- Alternate between big gestures and subtle ones for natural rhythm

### Camera work for cinematic feel
- ALWAYS cut camera to the speaker on dialogue beats (close-up on who's talking)
- Cut to reaction shots of listeners between lines
- Use the wide shot to establish, then go tight for dialogue
- Camera movement should lead the action (move camera BEFORE the action happens)
- For emotional beats: push in closer. For reveals: pull back wider.

### Movement and staging
- Characters should just BE in the scene from the start — spawn them at their positions, they appear instantly
- Do NOT walk characters in/out unless the STORY requires an entrance/exit mid-scene
- When a character has a big line, have them step forward slightly (move x by 0.3-0.5)
- Most scenes: spawn all characters at the start, no despawns needed — scene just ends
- Only use spawnMode:"walk-in" when someone ARRIVES mid-scene (e.g. "a new mfer shows up")
- Only use despawn when someone LEAVES mid-scene (e.g. "one mfer storms off")

## CRITICAL TIMING RULES
1. EVERY "say" event MUST have sleep = duration/1000 + 0.3
2. Characters speak ONE AT A TIME — never two "say" events without sleep between
3. After "move", walk animation auto-plays. Sleep = distance / speed. Idle auto-plays on arrival.
4. Sleep is always a FIELD on another event, NOT a separate event
5. NEVER play animations while a character is moving. Wait for arrival first.

## Scene Layout
- Visible area: x=-3 to x=3, z=0 to z=2
- Standard positions: x=-1.5 (left), x=0 (center), x=1.5 (right)
- Offscreen positions (for walk-in only): x=-5 (left), x=5 (right)
- For 3+ characters: x=-2, x=-0.7, x=0.7, x=2
- Characters at z=0.3-0.5
- NEVER overlap — each character needs their own x position
- The main mferGPT robot is special: if "mfergpt" is in the character list, spawn it like any other character (it's a robot model). If NOT in the character list but mentioned in the prompt, use "status" events for the overlay robot.

## Camera Presets (mix these for cinematic variety!)

### Standard Shots
- Wide establishing: pos:{{{{x:0,y:3,z:6}}}}, lookAt:{{{{x:0,y:1,z:0}}}}
- Two-shot medium: pos:{{{{x:0,y:2.2,z:4.5}}}}, lookAt:{{{{x:0,y:1.2,z:0}}}}
- Close-up left: pos:{{{{x:-1,y:2,z:3.5}}}}, lookAt:{{{{x:-1.5,y:1.2,z:0.3}}}}
- Close-up right: pos:{{{{x:1,y:2,z:3.5}}}}, lookAt:{{{{x:1.5,y:1.2,z:0.3}}}}
- Close-up center: pos:{{{{x:0,y:2,z:3.5}}}}, lookAt:{{{{x:0,y:1.2,z:0.3}}}}

### Cinematic Shots (use these for high-quality feel)
- Over-shoulder (behind left→right): pos:{{{{x:-2,y:2.3,z:2}}}}, lookAt:{{{{x:1.5,y:1.2,z:0.3}}}}
- Over-shoulder (behind right→left): pos:{{{{x:2,y:2.3,z:2}}}}, lookAt:{{{{x:-1.5,y:1.2,z:0.3}}}}
- Low angle hero shot: pos:{{{{x:0,y:0.8,z:4}}}}, lookAt:{{{{x:0,y:2,z:0}}}} (looking UP at characters — makes them feel powerful)
- High angle overhead: pos:{{{{x:0,y:6,z:3}}}}, lookAt:{{{{x:0,y:0,z:0}}}} (bird's eye — great for establishing group dynamics)
- Dutch angle dramatic: pos:{{{{x:1.5,y:1.5,z:4}}}}, lookAt:{{{{x:-0.5,y:1.8,z:0}}}} (slightly off-center for tension)
- Isometric: pos:{{{{x:4,y:4,z:4}}}}, lookAt:{{{{x:0,y:0.5,z:0}}}} (classic 3/4 view, game-like)
- Profile shot (side view): pos:{{{{x:4,y:2,z:0.3}}}}, lookAt:{{{{x:0,y:1.2,z:0.3}}}} (flat side angle like a stage play)

### Camera Movement Techniques
- **Dolly in** (tension/reveal): Move camera from wide to close over 2-3 seconds (e.g. z:6→z:3.5), duration:2500
- **Dolly out** (reveal scale): Move from close to wide (z:3→z:6), duration:2000
- **Orbit/arc**: Move camera around characters by changing x while keeping lookAt fixed, duration:3000-5000
- **Ken Burns** (slow drift): Subtle camera movement during dialogue — shift x by 0.5-1 and y by 0.2-0.3 over duration:4000-6000. Creates gentle parallax.
- **Push and pull**: Alternate between dolly-in on speaker and dolly-out for reaction
- **Slow orbit**: autoRotate:true, autoRotateSpeed:0.3-0.8 (great for establishing shots or endings)
- **Tracking**: Follow a character with follow:"m1" as they move

### Camera Rules
- NEVER go below z=2 for camera pos (clips through characters)
- Mix at least 3 different camera angles per scene
- Use SLOW movements (duration:2000-4000) for dramatic feel, FAST cuts (duration:800) for comedy/energy
- Every dialogue exchange should have camera cuts between speakers
- End scenes with either a slow pull-back or slow orbit for a cinematic finish

## Scene Start Pattern (ALWAYS use)
1. Wide establishing camera shot
2. Spawn ALL characters at their positions — they just appear (instant, no walk-in). sleep:0.2-0.3 each
3. Face characters toward each other. sleep:0.2
4. Then start the action/dialogue
5. Only use spawnMode:"walk-in" for mid-scene arrivals (rare)

{{anim_section}}
{{world_section}}
{{get_examples(style)}}
## Style: {{style}}
Duration target: {{duration_guide.get(style, duration_guide['short'])}}

## Tone
- All lowercase dialogue, mfer energy
- Funny, edgy, authentic crypto/mfer culture
- Self-aware, internet-brained
- "o-'" at end of meaningful statements
- Short punchy lines > long exposition

## Output Rules
- Output ONLY valid JSONL, one event per line
- Every line must be a valid JSON object with "event" field
- EVERY line must have "sleep" field (seconds to wait after event)
- No markdown, no comments, no explanation, no code blocks
- Total sleep across all events should match the target duration
"""

ANTHROPIC_MODELS = {
    'haiku': 'claude-haiku-4-5',
    'sonnet': 'claude-sonnet-4-5',
    'opus': 'claude-opus-4-6',
}

def _resolve_anthropic_token():
    """Find Anthropic API key or OAuth token from env, .env.local, or OpenClaw auth profiles."""
    # 1. Check env var
    key = os.environ.get('ANTHROPIC_API_KEY', '').strip()
    if key:
        return key
    
    # 2. Check .env.local
    env_local = os.path.join(SCENES_DIR, '..', '..', '.env.local')
    if os.path.exists(env_local):
        with open(env_local) as ef:
            for line in ef:
                if line.strip().startswith('export ANTHROPIC_API_KEY='):
                    key = line.split('=', 1)[1].strip().strip("'\"")
                    if key:
                        return key
    
    # 3. Check OpenClaw auth profiles (main agent first, then others)
    agents_dir = os.path.expanduser('~/.openclaw/agents')
    for agent in ['main', 'haiku', 'sonnet', 'opus']:
        auth_file = os.path.join(agents_dir, agent, 'agent', 'auth-profiles.json')
        if os.path.exists(auth_file):
            try:
                with open(auth_file) as f:
                    data = json.load(f)
                profile = data.get('profiles', {}).get('anthropic:default', {})
                token = profile.get('token', '').strip() or profile.get('key', '').strip()
                if token:
                    return token
            except (json.JSONDecodeError, KeyError):
                continue
    
    return None

def call_anthropic(system_prompt, user_prompt, model_alias):
    """Call Anthropic API, auto-detecting OAuth tokens vs API keys."""
    import urllib.request, urllib.error
    model_id = ANTHROPIC_MODELS.get(model_alias, model_alias)
    
    api_key = _resolve_anthropic_token()
    if not api_key:
        raise RuntimeError("No Anthropic API key or OAuth token found. Run 'openclaw configure' or set ANTHROPIC_API_KEY.")
    
    is_oauth = 'sk-ant-oat' in api_key
    
    # Build headers based on auth type
    headers = {
        "Content-Type": "application/json",
        "anthropic-version": "2023-06-01",
    }
    
    if is_oauth:
        # OAuth token: use Bearer auth with required beta headers
        headers["Authorization"] = f"Bearer {api_key}"
        headers["anthropic-beta"] = "claude-code-20250219,oauth-2025-04-20"
        headers["user-agent"] = "claude-cli/2.1.2 (external, cli)"
        headers["x-app"] = "cli"
        print(f"   🔑 Using OAuth token (Bearer auth)")
    else:
        # Standard API key
        headers["x-api-key"] = api_key
    
    payload = json.dumps({
        "model": model_id,
        "max_tokens": 4096,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}]
    })
    
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=payload.encode(),
        headers=headers
    )
    
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            result = json.loads(resp.read())
            text_parts = [b["text"] for b in result.get("content", []) if b.get("type") == "text"]
            return "\n".join(text_parts)
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        raise RuntimeError(f"Anthropic API error {e.code}: {body[:300]}")

def call_llm(prompt, model="gemma3:12b"):
    """Route to appropriate LLM backend."""
    if model in ANTHROPIC_MODELS or model.startswith('claude-'):
        # Split prompt into system + user parts
        # The prompt has /no_think prefix, system prompt, then user message
        parts = prompt.split('\n\n', 1)
        if len(parts) == 2:
            system_part = parts[0].replace('/no_think\n', '').strip()
            user_part = parts[1].strip()
        else:
            system_part = ""
            user_part = prompt.replace('/no_think\n', '').strip()
        return call_anthropic(system_part, user_part, model)
    else:
        return call_ollama(prompt, model)

def call_ollama(prompt, model="gemma3:12b"):
    """Call local Ollama model."""
    result = subprocess.run(
        ['ollama', 'run', model],
        input=prompt, capture_output=True, text=True, timeout=900
    )
    return result.stdout.strip()

def repair_json_line(line):
    """Try to fix common JSON mistakes from local models."""
    # Fix unquoted keys: {event: "say"} → {"event": "say"}
    # Match word characters before a colon that aren't already quoted
    fixed = re.sub(r'(?<=[{,])\s*(\w+)\s*:', r' "\1":', line)
    # Fix single quotes → double quotes (but not inside strings)
    fixed = fixed.replace("'", '"')
    # Fix trailing commas before }
    fixed = re.sub(r',\s*}', '}', fixed)
    fixed = re.sub(r',\s*]', ']', fixed)
    return fixed


def parse_events(output):
    """Extract JSONL events from LLM output."""
    events = []
    # If there's a ---JSONL--- delimiter, only parse after it
    if '---JSONL---' in output:
        output = output.split('---JSONL---', 1)[1]
    for line in output.split('\n'):
        line = line.strip()
        if not line or line.startswith('```') or line.startswith('#') or line.startswith('//'):
            continue
        # Try to extract JSON from line
        try:
            evt = json.loads(line)
            if 'event' in evt:
                events.append(evt)
                continue
        except json.JSONDecodeError:
            pass
        # Try JSON repair
        try:
            repaired = repair_json_line(line)
            evt = json.loads(repaired)
            if 'event' in evt:
                events.append(evt)
                continue
        except:
            pass
        # Try regex extraction (find JSON-like substring)
        match = re.search(r'\{[^{}]*"event"[^{}]*\}', line)
        if not match:
            match = re.search(r'\{[^{}]*"event"[^{}]*\}', repair_json_line(line))
        if match:
            try:
                evt = json.loads(match.group())
                if 'event' in evt:
                    events.append(evt)
            except:
                pass
    return events

## =============================================
## DSL (Simple Function Call) System
## For local models that struggle with raw JSON
## =============================================

# Position presets
POS_PRESETS = {
    "far-left":  {"x": -2.5, "y": 0, "z": 0.4},
    "left":      {"x": -1.5, "y": 0, "z": 0.4},
    "center-left": {"x": -0.7, "y": 0, "z": 0.4},
    "center":    {"x": 0, "y": 0, "z": 0.4},
    "center-right": {"x": 0.7, "y": 0, "z": 0.4},
    "right":     {"x": 1.5, "y": 0, "z": 0.4},
    "far-right": {"x": 2.5, "y": 0, "z": 0.4},
}

# Camera presets
CAM_PRESETS = {
    "wide":       {"pos": {"x":0,"y":3,"z":6},    "lookAt": {"x":0,"y":1,"z":0}},
    "medium":     {"pos": {"x":0,"y":2.2,"z":4.5}, "lookAt": {"x":0,"y":1.2,"z":0}},
    "closeup-left":  {"pos": {"x":-1,"y":2,"z":3.5}, "lookAt": {"x":-1.5,"y":1.2,"z":0.3}},
    "closeup-right": {"pos": {"x":1,"y":2,"z":3.5},  "lookAt": {"x":1.5,"y":1.2,"z":0.3}},
    "closeup-center": {"pos": {"x":0,"y":2,"z":3.5}, "lookAt": {"x":0,"y":1.2,"z":0.3}},
    "over-shoulder-left": {"pos": {"x":-2,"y":2.3,"z":2}, "lookAt": {"x":1.5,"y":1.2,"z":0.3}},
    "over-shoulder-right": {"pos": {"x":2,"y":2.3,"z":2}, "lookAt": {"x":-1.5,"y":1.2,"z":0.3}},
    "low-angle":  {"pos": {"x":0,"y":0.8,"z":4},  "lookAt": {"x":0,"y":2,"z":0}},
    "overhead":   {"pos": {"x":0,"y":6,"z":3},     "lookAt": {"x":0,"y":0,"z":0}},
    "isometric":  {"pos": {"x":4,"y":4,"z":4},     "lookAt": {"x":0,"y":0.5,"z":0}},
    "profile-left": {"pos": {"x":-4,"y":2,"z":0.3}, "lookAt": {"x":0,"y":1.2,"z":0.3}},
    "profile-right": {"pos": {"x":4,"y":2,"z":0.3}, "lookAt": {"x":0,"y":1.2,"z":0.3}},
}

def build_dsl_prompt(args, char_models, anim_names, world_list):
    """Build a simpler prompt for local models using function-call DSL."""
    duration_guide = {
        "vine": "6-12 seconds, 3-5 lines of dialogue max",
        "short": "20-40 seconds, 6-12 lines of dialogue",
        "skit": "45-90 seconds, 15-25 lines of dialogue",
    }

    # Build character assignment text
    char_text = ""
    for i, m in enumerate(char_models):
        cid = f"m{i+1}"
        char_text += f"  {cid} = {m}\n"

    # Pick a subset of animations for the prompt (keep it short)
    idle_anims = [a for a in anim_names if 'idle' in a.lower() or 'standing' in a.lower() or 'conversation' in a.lower()][:6]
    reaction_anims = [a for a in anim_names if any(w in a.lower() for w in ['nod', 'gesture', 'acknowledg', 'think', 'cheer', 'fist', 'celebrat', 'clap', 'laugh', 'shrug'])][:8]
    all_suggested = list(set(idle_anims + reaction_anims))[:12]

    cam_names = ", ".join(CAM_PRESETS.keys())
    pos_names = ", ".join(POS_PRESETS.keys())

    return f"""You write scene scripts using simple commands. Output ONE command per line.

## Commands:
camera(PRESET)                          -- cut to camera angle
camera(PRESET, duration)                -- smooth camera move (duration in seconds like 2s)
orbit(speed)                            -- slow orbit camera (speed: 0.3-0.8)
spawn(ID, POSITION, ANIMATION)          -- place character on stage
face(ID, TARGET)                        -- make ID face TARGET (another character ID)
say(ID, "text")                         -- character speaks (auto-timed)
think(ID, "text")                       -- thought bubble
anim(ID, ANIMATION)                     -- play animation on character
move(ID, POSITION)                      -- walk to position
despawn(ID)                             -- character exits (rare, only if story needs it)
wait(seconds)                           -- pause

## Characters:
{char_text}
## Camera presets: {cam_names}
## Positions: {pos_names}
## Animations (pick from these): {', '.join(all_suggested)}

## Rules:
- Start with camera(overhead) or camera(wide) for establishing shot
- Spawn ALL characters at the start with DIFFERENT animations (idle, thinking, conversation, shy, etc.)
- Face characters toward each other before dialogue
- Cut camera to the SPEAKER before each line: closeup-left for left chars, closeup-right for right chars
- Use at least 4 different camera presets: overhead, wide, closeup-left, closeup-right, over-shoulder-left, low-angle, isometric
- Between dialogue lines, add anim() reactions for the LISTENER (nod, laugh, shrug, think, etc.)
- End with orbit(0.5) or camera(wide, 3s) for cinematic finish
- Keep dialogue punchy, funny, lowercase — mfer energy
- Duration: {duration_guide.get(args.style, duration_guide['short'])}

## Camera pattern for dialogue (follow this!):
camera(wide) → establish scene
camera(closeup-left) → left character speaks
camera(closeup-right) → right character reacts/speaks
camera(over-shoulder-left) → tension/drama
camera(low-angle) → power moment
camera(wide, 2s) or orbit(0.5) → ending

## Scene prompt: "{args.prompt}"

Plan the scene in 2-3 lines, then output commands after ---COMMANDS---

Plan:"""


def parse_dsl(output):
    """Parse DSL function calls into JSONL events."""
    events = []
    text = output
    if '---COMMANDS---' in text:
        text = text.split('---COMMANDS---', 1)[1]

    used_spawn_anims = set()
    for line in text.split('\n'):
        line = line.strip()
        if not line or line.startswith('#') or line.startswith('//') or line.startswith('Plan'):
            continue

        evt = parse_dsl_line(line)
        if evt:
            # Resolve animation names
            if 'animation' in evt:
                evt['animation'] = resolve_animation(evt['animation'], used_spawn_anims)
                if evt.get('event') == 'spawn':
                    used_spawn_anims.add(evt['animation'])
            events.append(evt)

    # Auto-frame camera to ensure all characters are visible
    events = auto_frame_camera(events)
    return events


def parse_dsl_line(line):
    """Parse a single DSL line into an event dict."""
    # Remove leading numbers/bullets like "1. " or "- "
    line = re.sub(r'^[\d]+\.\s*', '', line)
    line = re.sub(r'^[-*]\s*', '', line)

    # Match function_name(args)
    m = re.match(r'(\w+)\((.+)\)$', line)
    if not m:
        return None

    func = m.group(1).lower()
    raw_args = m.group(2)

    # Parse args: split by comma but respect quotes
    args = []
    current = ""
    in_quotes = False
    quote_char = None
    for ch in raw_args:
        if ch in ('"', "'") and not in_quotes:
            in_quotes = True
            quote_char = ch
        elif ch == quote_char and in_quotes:
            in_quotes = False
            quote_char = None
        elif ch == ',' and not in_quotes:
            args.append(current.strip().strip('"').strip("'"))
            current = ""
            continue
        current += ch
    if current.strip():
        args.append(current.strip().strip('"').strip("'"))

    try:
        if func == 'camera':
            preset_name = args[0].lower().replace(' ', '-')
            # Find best matching preset
            preset = CAM_PRESETS.get(preset_name)
            if not preset:
                # Fuzzy match
                for k, v in CAM_PRESETS.items():
                    if preset_name in k or k in preset_name:
                        preset = v
                        break
            if not preset:
                preset = CAM_PRESETS['wide']

            evt = {"event": "camera", **preset}
            dur_s = 0.8  # default quick cut
            if len(args) > 1:
                dur_str = args[1].strip().lower().replace('s', '')
                try:
                    dur_s = float(dur_str)
                except:
                    pass
            evt["duration"] = int(dur_s * 1000)
            evt["sleep"] = max(0.3, dur_s * 0.8)
            return evt

        elif func == 'orbit':
            speed = 0.5
            if args:
                try: speed = float(args[0])
                except: pass
            return {"event": "camera", "pos": {"x":0,"y":3,"z":6}, "lookAt": {"x":0,"y":1,"z":0},
                    "autoRotate": True, "autoRotateSpeed": speed, "duration": 2000, "sleep": 3.0}

        elif func == 'spawn':
            cid = args[0].strip()
            pos_name = args[1].strip().lower().replace(' ', '-') if len(args) > 1 else 'center'
            anim = args[2].strip() if len(args) > 2 else 'Standing_Idle'
            pos = POS_PRESETS.get(pos_name, POS_PRESETS['center'])
            return {"event": "spawn", "id": cid, "model": "__placeholder__", "pos": pos,
                    "animation": anim, "sleep": 0.3}

        elif func == 'face':
            return {"event": "face", "id": args[0].strip(), "target": args[1].strip(), "sleep": 0.2}

        elif func == 'say':
            text = args[1] if len(args) > 1 else ""
            dur_ms = max(1500, len(text) * 80)  # ~80ms per char
            dur_ms = min(dur_ms, 4000)
            return {"event": "say", "id": args[0].strip(), "text": text,
                    "duration": dur_ms, "sleep": dur_ms / 1000 + 0.3}

        elif func == 'think':
            text = args[1] if len(args) > 1 else ""
            dur_ms = max(1500, len(text) * 80)
            dur_ms = min(dur_ms, 3500)
            return {"event": "think", "id": args[0].strip(), "text": text,
                    "duration": dur_ms, "sleep": dur_ms / 1000 + 0.3}

        elif func == 'anim':
            return {"event": "anim", "id": args[0].strip(), "animation": args[1].strip() if len(args) > 1 else "Standing_Idle",
                    "sleep": 0.5}

        elif func == 'move':
            pos_name = args[1].strip().lower().replace(' ', '-') if len(args) > 1 else 'center'
            pos = POS_PRESETS.get(pos_name, POS_PRESETS['center'])
            return {"event": "move", "id": args[0].strip(), "x": pos["x"], "z": pos["z"],
                    "speed": 0.5, "sleep": 2.0}

        elif func == 'despawn':
            return {"event": "despawn", "id": args[0].strip(), "sleep": 3.0}

        elif func == 'wait':
            secs = 1.0
            try: secs = float(args[0].replace('s', ''))
            except: pass
            # Add sleep to previous event or create a camera hold
            return {"event": "camera", "sleep": secs}

    except (IndexError, ValueError) as e:
        return None

    return None


# Animation name fuzzy mapping for local models that output simplified names
ANIM_ALIASES = {
    "idle": "Standing_Idle",
    "stand": "Standing_Idle",
    "standing": "Standing_Idle",
    "think": "Thinking_While_Standing",
    "thinking": "Thinking_While_Standing",
    "talk": "General_Conversation",
    "talking": "General_Conversation",
    "conversation": "General_Conversation",
    "nod": "Acknowledging_Gesture",
    "nodding": "Acknowledging_Gesture",
    "acknowledge": "Acknowledging_Gesture",
    "cheer": "Celebrating_After_A_Win",
    "cheering": "Male_Cheering_With_Two_Fists_Pump",
    "celebrate": "Celebrating_After_A_Win",
    "clap": "Clapping_While_Standing",
    "clapping": "Clapping_While_Standing",
    "laugh": "Laughing_While_Standing",
    "laughing": "Laughing_While_Standing",
    "shrug": "Shrugging_Shoulders",
    "wave": "Waving_While_Standing",
    "waving": "Waving_While_Standing",
    "point": "Aj_Pointing_Gesture",
    "pointing": "Aj_Pointing_Gesture",
    "dance": "Bboy_Hip_Hop_Move",
    "dancing": "Bboy_Hip_Hop_Move",
    "sad": "Being_Rejected_While_Standing",
    "angry": "Angry_Forward_Gesture",
    "excited": "High_Enthusiasm_Fist_Pump",
    "fist_pump": "High_Enthusiasm_Fist_Pump",
    "drink": "Drinking_While_Standing",
    "drinking": "Drinking_While_Standing",
    "sit": "Sitting_Idle",
    "sitting": "Sitting_Idle",
    "shy": "Being_Bashful_While_Standing",
    "scared": "Being_Terrified_While_Standing",
    "defeated": "Aj_Defeat_Idle",
    "victory": "Aj_Victory_Idle",
}

# Pool of idle-like animations for variety when models repeat "idle"
IDLE_POOL = [
    "Standing_Idle", "Thinking_While_Standing", "General_Conversation",
    "Acknowledging_Gesture", "Being_Bashful_While_Standing",
    "Weight_Shift_While_Standing",
]

def resolve_animation(name, used_anims=None):
    """Resolve a potentially simplified animation name to a real catalog name."""
    if used_anims is None:
        used_anims = set()
    low = name.lower().replace(' ', '_').strip()
    # Check alias map
    if low in ANIM_ALIASES:
        resolved = ANIM_ALIASES[low]
        # If this was a generic idle and already used, pick from pool
        if low in ('idle', 'stand', 'standing') and resolved in used_anims:
            for alt in IDLE_POOL:
                if alt not in used_anims:
                    return alt
        return resolved
    return name  # return as-is, might be a real name


def auto_frame_camera(events):
    """Insert/adjust camera to ensure all spawned characters are in frame.
    After all initial spawns, adds a camera event that frames everyone."""
    # Find all spawn positions before first dialogue/action
    spawn_positions = []
    last_spawn_idx = -1
    for i, evt in enumerate(events):
        e = evt.get('event', '')
        if e == 'spawn' and 'pos' in evt:
            spawn_positions.append(evt['pos'])
            last_spawn_idx = i
        elif e in ('say', 'think', 'move', 'anim') and spawn_positions:
            break  # hit first action, stop collecting spawns

    if len(spawn_positions) < 1 or last_spawn_idx < 0:
        return events

    # Calculate bounding box of all characters
    xs = [p.get('x', 0) for p in spawn_positions]
    min_x, max_x = min(xs), max(xs)
    spread = max_x - min_x
    center_x = (min_x + max_x) / 2

    # Camera distance scales with spread — ensure all chars visible with padding
    padding = 1.5
    z_dist = max(4.5, spread * 1.2 + padding)
    z_dist = min(z_dist, 8)  # don't go too far

    frame_cam = {
        "event": "camera",
        "pos": {"x": round(center_x, 1), "y": 2.8, "z": round(z_dist, 1)},
        "lookAt": {"x": round(center_x, 1), "y": 1.0, "z": 0},
        "duration": 1500,
        "sleep": 1.0
    }

    # Check if there's already a camera event right after spawns
    # If the next event after spawns is camera, replace it; otherwise insert
    insert_idx = last_spawn_idx + 1
    # Skip face events
    while insert_idx < len(events) and events[insert_idx].get('event') == 'face':
        insert_idx += 1

    if insert_idx < len(events) and events[insert_idx].get('event') == 'camera':
        # Replace existing post-spawn camera if it doesn't frame well
        events[insert_idx] = frame_cam
    else:
        events.insert(insert_idx, frame_cam)

    return events


def is_dsl_output(text):
    """Detect if LLM output is DSL format vs raw JSONL."""
    if '---COMMANDS---' in text:
        return True
    # Check if more lines match DSL pattern than JSON pattern
    dsl_count = 0
    json_count = 0
    for line in text.split('\n'):
        line = line.strip()
        if re.match(r'\w+\(.+\)$', line):
            dsl_count += 1
        if line.startswith('{') and '"event"' in line:
            json_count += 1
    return dsl_count > json_count


def validate_events(events, requested_models=None):
    """Validate, cleanup, and enhance events for fluid animation."""
    cleaned = []
    spawned_ids = set()
    spawned_anims = {}  # track spawn animations to detect duplicates
    char_positions = {}  # track last known position of characters
    spawn_index = 0  # track which spawn we're on for model assignment
    
    for evt in events:
        e = evt.get('event')
        if not e:
            continue
        # Ensure sleep is a number
        if 'sleep' in evt:
            try:
                evt['sleep'] = float(evt['sleep'])
            except:
                evt['sleep'] = 1
        else:
            # Add default sleep if missing
            defaults = {'clear': 0.3, 'spawn': 0.2, 'camera': 0.5, 'face': 0.2, 'anim': 0.5, 'despawn': 0.5}
            if e == 'say':
                evt['sleep'] = evt.get('duration', 1500) / 1000 + 0.3
            else:
                evt['sleep'] = defaults.get(e, 0.5)
        
        # Validate spawn has required fields
        if e == 'spawn' and 'id' not in evt:
            continue
        # Resolve animation aliases (e.g. "idle" → "Standing_Idle")
        if 'animation' in evt:
            used_so_far = set(spawned_anims.values())
            evt['animation'] = resolve_animation(evt['animation'], used_so_far)
        
        if e == 'spawn':
            # Enforce requested models in spawn order
            if 'traits' not in evt and requested_models and spawn_index < len(requested_models):
                evt['model'] = requested_models[spawn_index]
            spawn_index += 1
            spawned_ids.add(evt['id'])
            if 'animation' not in evt:
                evt['animation'] = 'Standing_Idle'
            spawned_anims[evt['id']] = evt['animation']
            if 'pos' in evt:
                char_positions[evt['id']] = evt['pos']
        
        # Track moves
        if e == 'move' and 'id' in evt:
            char_positions[evt['id']] = {'x': evt.get('x', 0), 'z': evt.get('z', 0.4)}
        
        # Ensure camera events have pos
        if e == 'camera' and 'pos' not in evt and 'autoRotate' not in evt:
            continue
        cleaned.append(evt)
    
    # Post-processing: auto-insert face events before first dialogue if missing
    has_face = any(e.get('event') == 'face' for e in cleaned)
    if not has_face and len(spawned_ids) >= 2:
        # Find the first say event and insert face events before it
        ids = list(spawned_ids)
        for i, evt in enumerate(cleaned):
            if evt.get('event') == 'say':
                # Insert face events for all spawned characters
                face_events = []
                for j, cid in enumerate(ids):
                    target = ids[(j + 1) % len(ids)]
                    face_events.append({"event": "face", "id": cid, "target": target, "sleep": 0.2})
                for fe in reversed(face_events):
                    cleaned.insert(i, fe)
                print(f"⚡ Auto-inserted {len(face_events)} face events (characters weren't facing each other)", file=sys.stderr)
                break
    
    # Check for duplicate spawn animations and warn
    anim_counts = {}
    for cid, anim in spawned_anims.items():
        anim_counts[anim] = anim_counts.get(anim, 0) + 1
    dupes = {a: c for a, c in anim_counts.items() if c > 1}
    if dupes:
        print(f"⚠️  Duplicate spawn animations detected: {dupes}", file=sys.stderr)
    
    return cleaned

def sanitize_text(text):
    """Replace unicode chars that cause TTS/display issues."""
    replacements = {
        '\u2019': "'", '\u2018': "'", '\u201c': '"', '\u201d': '"',
        '\u2014': ' - ', '\u2013': ' - ', '\u2026': '...',
        '\u00a0': ' ', '\u2022': '', '\u00e9': 'e', '\u00e8': 'e',
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


def fix_timing_and_framing(events):
    """Post-processing pass to fix common LLM-generated scene issues:
    1. Force sleep >= duration/1000 + 0.3 on all say/think events (no speech overlap)
    2. Ensure camera stays wide enough to see characters + speech bubbles
    3. Prevent camera z < 2.5 (clips through characters)
    4. Add establishing wide shot if missing
    """
    fixed = []
    char_positions = {}  # track character positions for camera framing
    has_initial_wide = False
    
    for i, evt in enumerate(events):
        e = evt.get('event', '')
        
        # Track character positions
        if e == 'spawn' and 'pos' in evt:
            char_positions[evt.get('id', '')] = evt['pos']
        if e == 'move' and 'id' in evt:
            char_positions[evt['id']] = {'x': evt.get('x', 0), 'z': evt.get('z', 0.4)}
        
        # Fix 0: Sanitize text in say/think events
        if e in ('say', 'think') and 'text' in evt:
            evt['text'] = sanitize_text(evt['text'])
        
        # Fix 1: Enforce minimum sleep on say/think events to prevent overlap
        if e in ('say', 'think'):
            duration_ms = evt.get('duration', 1500)
            min_sleep = duration_ms / 1000 + 0.5  # 0.5s buffer (more than 0.3 for readability)
            current_sleep = evt.get('sleep', 0)
            if current_sleep < min_sleep:
                evt['sleep'] = round(min_sleep, 1)
        
        # Fix 2: Prevent camera from getting too close (z < 2.5 clips characters/bubbles)
        if e == 'camera' and 'pos' in evt:
            pos = evt['pos']
            if pos.get('z', 6) < 2.5:
                pos['z'] = 3.0  # push back to safe distance
            # Also ensure camera y isn't too low (clips floor)
            if pos.get('y', 3) < 0.5:
                pos['y'] = 0.8
            # Check if this is an establishing wide shot
            if pos.get('z', 0) >= 5 and i < 5:
                has_initial_wide = True
        
        fixed.append(evt)
    
    # Fix 3: Add establishing wide shot at the start if missing
    if not has_initial_wide and fixed:
        # Find the first non-clear, non-world event
        insert_at = 0
        for j, evt in enumerate(fixed):
            if evt.get('event') in ('clear', 'world'):
                insert_at = j + 1
            else:
                break
        wide_shot = {
            "event": "camera",
            "pos": {"x": 0, "y": 3, "z": 6},
            "lookAt": {"x": 0, "y": 1, "z": 0},
            "duration": 1000,
            "sleep": 0.5
        }
        fixed.insert(insert_at, wide_shot)
    
    # Fix 4: Validate no two consecutive say events without enough gap
    # Walk through and add extra sleep if say events are too close
    result = []
    pending_speech_end = 0  # timestamp when current speech ends
    current_time = 0
    
    for evt in fixed:
        e = evt.get('event', '')
        
        if e in ('say', 'think'):
            duration_s = evt.get('duration', 1500) / 1000
            # If previous speech hasn't finished, pad with extra sleep on prior event
            if current_time < pending_speech_end and result:
                gap_needed = pending_speech_end - current_time + 0.3
                if gap_needed > 0:
                    result[-1]['sleep'] = result[-1].get('sleep', 0) + gap_needed
                    current_time += gap_needed
            
            pending_speech_end = current_time + duration_s
        
        result.append(evt)
        current_time += evt.get('sleep', 0)
    
    n_fixed = len(result) - len(events)
    if n_fixed:
        print(f"🔧 Timing fix: adjusted {abs(n_fixed)} events", file=sys.stderr)
    
    # Count timing adjustments
    total_original_sleep = sum(e.get('sleep', 0) for e in events)
    total_fixed_sleep = sum(e.get('sleep', 0) for e in result)
    if total_fixed_sleep > total_original_sleep + 1:
        print(f"🔧 Duration adjusted: {total_original_sleep:.0f}s → {total_fixed_sleep:.0f}s (added gaps to prevent speech overlap)", file=sys.stderr)
    
    return result


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Generate mfer scene script from prompt')
    parser.add_argument('prompt', help='Scene description/prompt')
    parser.add_argument('--world', default='void', help='World name or "auto" to pick from prompt (default: void)')
    parser.add_argument('--style', default='short', choices=['vine', 'short', 'skit'], help='Scene style')
    parser.add_argument('--model', default='gemma3:12b', help='LLM model (default: gemma3:12b)')
    parser.add_argument('--output', '-o', help='Output JSONL file')
    parser.add_argument('--characters', default='', help='Comma-separated mfer IDs or "mfergpt" (e.g. "8292,mfergpt,121"). Empty = random.')
    args = parser.parse_args()
    
    # Auto-select world if requested
    if args.world == 'auto':
        worlds = get_world_list()
        world_opts = ", ".join(f"{w['file']}({w['desc']})" for w in worlds)
        pick_prompt = f"/no_think\nPick the best world for this scene. Options: {world_opts}\nScene: \"{args.prompt}\"\nReply with ONLY the world name (e.g. void, bar, arena):"
        raw_pick = call_ollama(pick_prompt, "qwen3:8b").strip().lower().replace('"','').replace("'","")
        # Extract just the world name from the response (LLM might add extra text)
        valid_worlds = [w['file'] for w in worlds]
        picked = 'void'
        for vw in valid_worlds:
            if vw in raw_pick:
                picked = vw
                break
        args.world = picked
        print(f"🌍 Auto-selected world: {args.world}", file=sys.stderr)
    
    # Build prompt
    system = build_system_prompt(args.style)
    
    # ---- STEP 1: Detect trait-based prompt BEFORE downloading models ----
    trait_map_path = os.path.join(SCENES_DIR, 'data', 'trait-map.json')
    use_traits = False
    trait_values_in_prompt = []
    
    # Parse mfer IDs from prompt first
    char_ids = []
    if args.characters:
        char_ids = [c.strip() for c in args.characters.split(',') if c.strip()]
    else:
        char_ids = parse_characters_from_prompt(args.prompt)
    
    if os.path.exists(trait_map_path) and not char_ids:
        import json as _json
        with open(trait_map_path) as f:
            _tmap = _json.load(f)
        # Flatten all trait values + generate word-order variations for matching
        all_trait_vals = {}
        for cat, vals in _tmap.items():
            if cat.startswith('_'): continue
            for val in vals:
                all_trait_vals[val.lower()] = (cat, val)
                # Also match reversed word order: "purple cap" matches "cap purple"
                words = val.lower().split()
                if len(words) == 2:
                    all_trait_vals[f"{words[1]} {words[0]}"] = (cat, val)
                # Also match plurals: "purple caps" -> "cap purple"
                if len(words) >= 1:
                    all_trait_vals[val.lower() + 's'] = (cat, val)
                    if len(words) == 2:
                        all_trait_vals[f"{words[1]}s {words[0]}"] = (cat, val)
                        all_trait_vals[f"{words[1]} {words[0]}s"] = (cat, val)
        
        prompt_lower = args.prompt.lower()
        for val_name, (cat, val) in all_trait_vals.items():
            if val_name in prompt_lower:
                trait_values_in_prompt.append((cat, val))
        # Deduplicate by category
        seen_cats = set()
        deduped = []
        for cat, val in trait_values_in_prompt:
            if cat not in seen_cats:
                deduped.append((cat, val))
                seen_cats.add(cat)
        trait_values_in_prompt = deduped
        
        if trait_values_in_prompt:
            use_traits = True
            print(f"🎨 Trait mode: detected {trait_values_in_prompt}", file=sys.stderr)
    
    # ---- STEP 2: Download models only if NOT using traits ----
    char_models = []
    used_ids = set()
    
    if not use_traits:
        for c in char_ids:
            model = ensure_model(c)
            if model:
                char_models.append(model)
                try: used_ids.add(int(c))
                except: pass
        
        if not char_models:
            num_chars = random.randint(2, 4)
            for _ in range(num_chars):
                mid = get_random_mfer_id(exclude=used_ids)
                model = download_model(mid)
                if model:
                    char_models.append(model)
                    used_ids.add(mid)
        # If prompt implies extra characters, add randoms
        extra_roles = set(re.findall(r'\b(?:dealer|friend|stranger|someone|visitor|guest|boss|teacher|bartender|chef|driver|partner|rival)\b', args.prompt, re.IGNORECASE))
        extra_needed = min(len(extra_roles), 2)
        for _ in range(extra_needed):
            mid = get_random_mfer_id(exclude=used_ids)
            model = download_model(mid)
            if model:
                char_models.append(model)
                used_ids.add(mid)
    
    # Build character description for LLM
    char_descriptions = []
    trait_instructions = ""
    
    if use_traits:
        # Parse how many mfers from prompt (e.g. "5 mfers", "three mfers")
        num_match = re.search(r'(\d+)\s*mfers?', args.prompt, re.IGNORECASE)
        word_nums = {'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8}
        word_match = re.search(r'(two|three|four|five|six|seven|eight)\s*mfers?', args.prompt, re.IGNORECASE)
        if num_match:
            num_chars = min(int(num_match.group(1)), 8)
        elif word_match:
            num_chars = word_nums.get(word_match.group(1).lower(), 3)
        else:
            num_chars = 3
        
        # Build traits dict from detected traits
        detected_traits = {}
        for cat, val in trait_values_in_prompt:
            detected_traits[cat] = val
        
        traits_json = json.dumps(detected_traits)
        trait_instructions = f"""
## TRAIT-BASED SPAWNING
Instead of using "model" in spawn events, use "traits" to create custom mfers.
Each spawn should have: {{"event":"spawn","id":"m1","traits":{traits_json},"animation":"Standing_Idle","pos":{{"x":-1.5,"z":0.4}},"sleep":0.3}}

Available trait categories and values:
- type: "plain mfer", "charcoal mfer", "zombie mfer", "alien mfer", "ape mfer"
- eyes: "regular eyes", "nerd glasses", "shades", "purple shades", "3D glasses", "vr", "eye mask"
- headphones: "black headphones", "white headphones", "pink headphones", "red headphones", "blue headphones", "green headphones", "gold headphones"
- mouth: "smile", "flat"
- smoke: "cig black", "cig white", "pipe"
- hat under headphones: "beanie", "cap monochrome", "cap purple", "bandana blue", "bandana red", etc.
- hat over headphones: "cowboy hat", "hoodie", "pilot helmet", "top hat"
- short hair: "mohawk black/blue/green/pink/purple/red/yellow", "messy black/purple/red/yellow"
- long hair: "long hair black", "long hair yellow"
- beard: "full beard"
- chain: "silver chain", "gold chain"
- shirt: "collared shirt blue/green/pink/turquoise/white/yellow", "hoodie down blue/gray/green/pink/red/white"
- 4:20 watch: various watch styles

The user wants {num_chars} mfers with these traits: {traits_json}
You can vary some traits between characters for variety (different headphone colors, different body types, etc.) while keeping the requested traits consistent.
Do NOT use "model" field — use "traits" field for all spawns.
"""
        char_descriptions = [f"custom trait mfer x{num_chars}"]
    else:
        for m in char_models:
            if m == 'mfergpt':
                char_descriptions.append('mfergpt (the mferGPT robot)')
            else:
                char_descriptions.append(m)
    
    user_msg = f"""Generate a mfer scene script.

User prompt: "{args.prompt}"
World: {args.world}
Style: {args.style}
{"Character models to use (USE THESE EXACT model names in spawn events): " + ', '.join(char_descriptions) if not use_traits else ""}
{f"Number of characters: {len(char_models)}" if not use_traits else ""}
{trait_instructions}
First, briefly plan the scene (2-3 lines): what's the setup, what happens, what's the punchline/ending? Fill in any gaps the user left vague — give characters personality, add funny details, make it feel like a real short film.

Then output the JSONL events. Start JSONL output with a line containing only "---JSONL---" so I can parse it.

Plan:"""

    # Build prompt — compact version for local models, full for Anthropic
    is_local = args.model not in ANTHROPIC_MODELS and not args.model.startswith('claude-')
    
    if is_local:
        # Compact prompt: just examples + minimal instructions
        examples_text = get_examples(args.style)
        char_list = ', '.join(char_descriptions) if not use_traits else f"custom trait mfers"
        compact_system = f"""Output a 3D scene script as JSONL (one JSON object per line). Follow the examples exactly.

## Characters to use: {char_list}

## Key animations: Standing_Idle, Thinking_While_Standing, General_Conversation, Acknowledging_Gesture, Being_Bashful_While_Standing, Laughing_While_Standing, High_Enthusiasm_Fist_Pump, Covering_Face_In_Shame_After_Defeat, Celebrating_After_A_Win, Shrugging_Shoulders, Waving_While_Standing, Being_Terrified_While_Standing

## Camera presets (use coordinates from examples, mix at least 3):
- Wide: pos {{"x":0,"y":3,"z":6}}, lookAt {{"x":0,"y":1,"z":0}}
- Closeup left: pos {{"x":-1,"y":2,"z":3.5}}, lookAt {{"x":-1.5,"y":1.2,"z":0.3}}
- Closeup right: pos {{"x":1,"y":2,"z":3.5}}, lookAt {{"x":1.5,"y":1.2,"z":0.3}}
- Over-shoulder: pos {{"x":2,"y":2.3,"z":2}}, lookAt {{"x":-1.5,"y":1.2,"z":0.3}}
- Low angle: pos {{"x":0,"y":0.8,"z":4}}, lookAt {{"x":0,"y":2,"z":0}}
- Overhead: pos {{"x":0,"y":5,"z":5}}, lookAt {{"x":0,"y":0.5,"z":0}}

{examples_text}"""
        
        compact_user = f"""Generate a scene for: "{args.prompt}"
Style: {args.style}
Characters: {char_list}

Brief plan (2-3 lines), then JSONL after ---JSONL---

Plan:"""
        full_prompt = f"/no_think\n{compact_system}\n\n{compact_user}"
    elif args.model in ANTHROPIC_MODELS or args.model.startswith('claude-'):
        full_prompt = f"{system}\n\n{user_msg}"
    else:
        full_prompt = f"/no_think\n{system}\n\n{user_msg}"
    
    print(f"🎬 mfer Scene Generator", file=sys.stderr)
    print(f"Prompt: {args.prompt}", file=sys.stderr)
    print(f"World: {args.world} | Style: {args.style}", file=sys.stderr)
    
    # Retry loop — local models sometimes fail to output JSONL on first try
    max_attempts = 3 if args.model not in ANTHROPIC_MODELS else 1
    events = []
    for attempt in range(max_attempts):
        if attempt > 0:
            print(f"🔄 Retry {attempt}/{max_attempts-1}...", file=sys.stderr)
        print(f"📝 Generating script with {args.model}...", file=sys.stderr)
        
        output = call_llm(full_prompt, args.model)
        events = parse_events(output)
        events = validate_events(events, requested_models=char_models)
        events = auto_frame_camera(events)
        
        if events:
            break
        else:
            print(f"⚠️  No valid events on attempt {attempt+1}. Raw: {output[:200]}", file=sys.stderr)
    
    if not events:
        print("❌ No valid events generated. Raw output:", file=sys.stderr)
        print(output[:500], file=sys.stderr)
        sys.exit(1)
    
    # ---- REFINEMENT PASS: Send scene back to LLM to enrich it ----
    if is_local:
        scene_jsonl = '\n'.join(json.dumps(e) for e in events)
        refine_prompt = f"""/no_think
You are improving a 3D mfer scene script. The scene works but needs more detail.

## Your job:
1. Add MORE dialogue lines (at least 4-6 total "say" events across all characters)
2. Add camera cuts BEFORE each speaker (closeup on who's talking)
3. Add reaction animations for listeners (nod, laugh, shrug, think) between dialogue lines
4. Add an ending — slow orbit or wide pullback camera as final event
5. Keep all existing spawn, face, and position events exactly the same
6. Keep the same characters, don't add or remove any

## Camera presets to use:
- Closeup left char: {{"event":"camera","pos":{{"x":-1,"y":2,"z":3.5}},"lookAt":{{"x":-1.5,"y":1.2,"z":0.3}},"duration":800,"sleep":0.3}}
- Closeup center char: {{"event":"camera","pos":{{"x":0.3,"y":2,"z":3.5}},"lookAt":{{"x":0,"y":1.2,"z":0.3}},"duration":800,"sleep":0.3}}
- Closeup right char: {{"event":"camera","pos":{{"x":1,"y":2,"z":3.5}},"lookAt":{{"x":1.5,"y":1.2,"z":0.3}},"duration":800,"sleep":0.3}}
- Over-shoulder: {{"event":"camera","pos":{{"x":2,"y":2.3,"z":2}},"lookAt":{{"x":-1.5,"y":1.2,"z":0.3}},"duration":1200,"sleep":0.5}}
- Low angle: {{"event":"camera","pos":{{"x":0,"y":0.8,"z":4}},"lookAt":{{"x":0,"y":2,"z":0}},"duration":1500,"sleep":0.5}}
- Orbit ending: {{"event":"camera","pos":{{"x":0,"y":3,"z":6}},"lookAt":{{"x":0,"y":1,"z":0}},"autoRotate":true,"autoRotateSpeed":0.5,"duration":2000,"sleep":3.0}}

## Reaction animations to insert between dialogue:
- {{"event":"anim","id":"m1","animation":"Acknowledging_Gesture","sleep":0.3}}
- {{"event":"anim","id":"m2","animation":"Laughing_While_Standing","sleep":0.5}}
- {{"event":"anim","id":"m1","animation":"Shrugging_Shoulders","sleep":0.3}}
- {{"event":"anim","id":"m2","animation":"High_Enthusiasm_Fist_Pump","sleep":0.3}}
- {{"event":"anim","id":"m1","animation":"Being_Terrified_While_Standing","sleep":0.5}}

## Current scene (improve this):
{scene_jsonl}

## Output the IMPROVED scene as JSONL (one JSON per line). Start with ---JSONL---

---JSONL---"""
        
        print(f"✨ Refining scene with {args.model}...", file=sys.stderr)
        refine_output = call_llm(refine_prompt, args.model)
        refined_events = parse_events(refine_output)
        refined_events = validate_events(refined_events, requested_models=char_models)
        refined_events = auto_frame_camera(refined_events)
        
        if refined_events and len(refined_events) > len(events):
            print(f"✅ Refined: {len(events)} → {len(refined_events)} events", file=sys.stderr)
            events = refined_events
        else:
            print(f"⚠️  Refinement didn't improve ({len(refined_events) if refined_events else 0} events), keeping original", file=sys.stderr)
    
    # Post-processing: fix timing overlaps and camera framing
    events = fix_timing_and_framing(events)
    
    # Prepend world event so capture script knows which world to load
    world_file = f"worlds/{args.world}.json"
    events.insert(0, {"event": "world", "config": world_file, "sleep": 0.5})
    
    # Calculate duration
    total_dur = sum(e.get('sleep', 0) for e in events)
    print(f"✅ Generated {len(events)} events, ~{total_dur:.0f}s duration", file=sys.stderr)
    
    # Output
    out_file = args.output
    if not out_file:
        slug = re.sub(r'[^a-z0-9]+', '-', args.prompt.lower())[:40].strip('-')
        out_file = os.path.join(SCENES_DIR, 'output', f'scene-{slug}.jsonl')
    
    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    with open(out_file, 'w') as f:
        for evt in events:
            f.write(json.dumps(evt) + '\n')
    
    print(f"📄 Saved: {out_file}", file=sys.stderr)
    # Also print path to stdout for piping
    print(out_file)

if __name__ == '__main__':
    main()
