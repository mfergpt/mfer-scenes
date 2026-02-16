#!/usr/bin/env python3
"""Pick mfer IDs based on a scene prompt using LLM trait reasoning.

Usage: 
  python3 pick-mfer.py --prompt "mfer explaining ethereum to his mom" --model sonnet
  python3 pick-mfer.py --prompt "cool punk argues with a nerd" --count 2 --model sonnet

The LLM analyzes the prompt, decides what traits each character should have,
and we find the best matching mfers from the metadata.
"""
import json, os, sys, random, argparse, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCENES_DIR = os.path.join(SCRIPT_DIR, '..')
METADATA_PATH = os.path.join(SCENES_DIR, 'data', 'mfers-metadata.json')

# Load metadata
with open(METADATA_PATH) as f:
    ALL_MFERS = json.load(f)

# Available traits summary for the LLM
AVAILABLE_TRAITS = {
    "type": ["plain mfer", "charcoal mfer", "zombie mfer", "ape mfer", "alien mfer"],
    "long hair": ["long hair black", "long hair yellow"],
    "short hair": ["messy black", "messy purple", "messy red", "messy yellow", 
                   "mohawk black", "mohawk blue", "mohawk green", "mohawk pink", "mohawk purple", "mohawk red", "mohawk yellow"],
    "eyes": ["regular eyes", "nerd glasses", "shades", "purple shades", "3D glasses", "eye mask", "vr", "alien eyes", "zombie eyes"],
    "hat over headphones": ["cowboy hat", "hoodie", "pilot helmet", "top hat"],
    "hat under headphones": ["bandana blue", "bandana red", "beanie", "cap purple", "cap monochrome", "headband blue/red"],
    "beard": ["full beard"],
    "chain": ["gold chain", "silver chain"],
    "smoke": ["cig black", "cig white", "pipe"],
    "headphones": ["black headphones", "blue headphones", "gold headphones", "green headphones", "pink headphones", "red headphones", "white headphones"],
    "mouth": ["smile", "flat"],
    "shirt": ["collared shirt blue", "collared shirt white", "hoodie down gray", "hoodie down blue"],
    "background": ["blue", "green", "orange", "red", "yellow", "graveyard", "space", "tree"]
}


def get_traits(mfer):
    return {a['trait_type']: a['value'] for a in mfer.get('attributes', [])}


def score_mfer(mfer_traits, desired):
    """Score how well a mfer matches desired traits. Higher = better."""
    score = 0
    for trait_type, trait_value in desired.items():
        if trait_type in mfer_traits:
            if trait_value is None:
                score += 1  # just has the trait type
            elif mfer_traits[trait_type].lower() == trait_value.lower():
                score += 3  # exact match
            elif trait_value.lower() in mfer_traits[trait_type].lower():
                score += 2  # partial match
        # Penalize if desired trait is missing
        elif trait_value is not None:
            score -= 1
    return score


def find_best_mfer(desired_traits, exclude=None):
    """Find the mfer that best matches desired traits."""
    exclude = exclude or set()
    candidates = []
    
    for idx, mfer in enumerate(ALL_MFERS):
        if idx in exclude:
            continue
        traits = get_traits(mfer)
        score = score_mfer(traits, desired_traits)
        if score > 0:
            candidates.append((score, idx))
    
    if candidates:
        candidates.sort(key=lambda x: -x[0])
        # Pick randomly from top tier for variety
        top_score = candidates[0][0]
        top_tier = [c for c in candidates if c[0] >= top_score - 1]
        return random.choice(top_tier)[1]
    
    # Fallback random
    mid = random.randint(0, len(ALL_MFERS) - 1)
    while mid in exclude:
        mid = random.randint(0, len(ALL_MFERS) - 1)
    return mid


def llm_pick_traits(prompt, num_characters, model="sonnet"):
    """Ask the LLM what traits each character should have based on the prompt."""
    
    system = f"""You are a character designer for mfer NFT scenes. Given a scene prompt, decide what visual traits each character should have.

Available mfer traits:
{json.dumps(AVAILABLE_TRAITS, indent=2)}

Rules:
- Not every character needs every trait. Only specify traits that matter for the character's identity in the scene.
- "long hair" suggests feminine/woman characters. "short hair" with mohawk suggests punk/rebellious.
- Use "type" for special characters: alien, zombie, ape are rare and distinctive.
- Think about what makes each character visually distinct from the others.
- A character with no specified traits will be a random mfer (which is fine for generic roles).

Respond with ONLY a JSON array of objects, one per character. Each object has:
- "role": short description (e.g. "the mom", "punk dude", "the nerd")  
- "traits": object mapping trait_type to desired value (use exact values from the list above)

Example for "a punk argues with a nerd at a bar":
[
  {{"role": "punk", "traits": {{"short hair": "mohawk red", "eyes": "shades", "mouth": "flat"}}}},
  {{"role": "nerd", "traits": {{"eyes": "nerd glasses", "mouth": "smile"}}}}
]"""

    user = f"Scene prompt: \"{prompt}\"\nNumber of characters needed: {num_characters}\n\nWhat traits should each character have?"

    # Try Anthropic first
    try:
        return _call_anthropic(system, user, model)
    except Exception as e:
        print(f"⚠️ Anthropic failed ({e}), trying ollama...", file=sys.stderr)
    
    # Fallback to ollama
    try:
        return _call_ollama(system + "\n\n" + user, "qwen3:8b")
    except Exception:
        return None


def _resolve_anthropic_token():
    """Find Anthropic API key from env or OpenClaw auth profiles."""
    key = os.environ.get('ANTHROPIC_API_KEY', '').strip()
    if key:
        return key
    env_local = os.path.join(SCENES_DIR, '..', '..', '.env.local')
    if os.path.exists(env_local):
        with open(env_local) as ef:
            for line in ef:
                if line.startswith('ANTHROPIC_API_KEY='):
                    key = line.split('=', 1)[1].strip().strip('"').strip("'")
                    if key: return key
    agents_dir = os.path.expanduser('~/.openclaw/agents')
    if os.path.isdir(agents_dir):
        for agent in ['main', 'haiku', 'sonnet', 'opus']:
            auth_file = os.path.join(agents_dir, agent, 'agent', 'auth-profiles.json')
            if os.path.exists(auth_file):
                try:
                    with open(auth_file) as f:
                        data = json.load(f)
                    profile = data.get('profiles', {}).get('anthropic:default', {})
                    token = profile.get('token', '').strip() or profile.get('key', '').strip()
                    if token: return token
                except: pass
    return None


def _call_anthropic(system, user, model_alias):
    import urllib.request
    aliases = {'haiku': 'claude-haiku-4-5', 'sonnet': 'claude-sonnet-4-5', 'opus': 'claude-opus-4-6'}
    model = aliases.get(model_alias, model_alias)
    token = _resolve_anthropic_token()
    if not token:
        raise Exception("No Anthropic API key found")
    
    payload = json.dumps({
        "model": model, "max_tokens": 1024,
        "system": system,
        "messages": [{"role": "user", "content": user}]
    }).encode()
    
    headers = {"Content-Type": "application/json", "anthropic-version": "2023-06-01"}
    # Support both API key and OAuth token
    if token.startswith('sk-ant-oat'):
        headers["Authorization"] = f"Bearer {token}"
        headers["anthropic-beta"] = "claude-code-20250219,oauth-2025-04-20"
    else:
        headers["x-api-key"] = token
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=payload, headers=headers)
    
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    
    text = data['content'][0]['text']
    # Extract JSON from response
    start = text.find('[')
    end = text.rfind(']') + 1
    if start >= 0 and end > start:
        return json.loads(text[start:end])
    return None


def _call_ollama(prompt, model):
    result = subprocess.run(['ollama', 'run', model], input=prompt, capture_output=True, text=True, timeout=60)
    text = result.stdout.strip()
    start = text.find('[')
    end = text.rfind(']') + 1
    if start >= 0 and end > start:
        return json.loads(text[start:end])
    return None


def smart_pick(prompt, num_characters=None, model="sonnet", exclude=None):
    """Main entry point: LLM analyzes prompt → picks best matching mfers."""
    exclude = exclude or set()
    
    if num_characters is None:
        # Guess from prompt
        import re
        num_match = re.search(r'(\d+)\s*mfers?', prompt, re.IGNORECASE)
        word_nums = {'two': 2, 'three': 3, 'four': 4, 'five': 5}
        word_match = re.search(r'(two|three|four|five)\s*mfers?', prompt, re.IGNORECASE)
        if num_match:
            num_characters = min(int(num_match.group(1)), 30)  # cap at 30 for performance
        elif word_match:
            num_characters = word_nums.get(word_match.group(1).lower(), 2)
        else:
            num_characters = 2
    
    print(f"🧠 LLM analyzing prompt for {num_characters} character(s)...", file=sys.stderr)
    
    characters = llm_pick_traits(prompt, num_characters, model)
    
    if not characters:
        print("⚠️ LLM trait analysis failed, using random mfers", file=sys.stderr)
        results = []
        for _ in range(num_characters):
            mid = random.randint(0, len(ALL_MFERS) - 1)
            while mid in exclude:
                mid = random.randint(0, len(ALL_MFERS) - 1)
            results.append(mid)
            exclude.add(mid)
        return results
    
    results = []
    for char in characters[:num_characters]:
        role = char.get('role', '?')
        desired = char.get('traits', {})
        mid = find_best_mfer(desired, exclude)
        actual = get_traits(ALL_MFERS[mid]) if mid < len(ALL_MFERS) else {}
        
        # Log the pick
        hair = actual.get('long hair', actual.get('short hair', '-'))
        type_ = actual.get('type', '-')
        eyes = actual.get('eyes', '-')
        print(f"  🎭 {role}: mfer #{mid} ({type_}, {hair}, {eyes})", file=sys.stderr)
        
        results.append(mid)
        exclude.add(mid)
    
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--prompt', '-p', required=True)
    parser.add_argument('--count', '-n', type=int, default=None)
    parser.add_argument('--model', '-m', default='sonnet')
    args = parser.parse_args()
    
    ids = smart_pick(args.prompt, args.count, args.model)
    for mid in ids:
        print(mid)
