#!/usr/bin/env python3
"""Categorize all Mixamo animations by emotion/action using local LLM."""
import os, json, subprocess, sys, re

ANIM_DIR = os.path.join(os.path.dirname(__file__), '..', 'models', 'animations')
OUTPUT = os.path.join(os.path.dirname(__file__), '..', 'animation-catalog.json')
MODEL = "qwen3:8b"
BATCH_SIZE = 40

# Get all animation names
anims = sorted([f.replace('.fbx', '') for f in os.listdir(ANIM_DIR) if f.endswith('.fbx')])
print(f"Found {len(anims)} animations")

# Categories for scene generation
CATEGORIES = """Categories (assign 1 primary + optional tags):
- idle: standing still, waiting, resting
- walk: walking, strolling (any direction)  
- run: running, jogging, sprinting
- talk: talking, speaking, gesturing while speaking
- argue: arguing, confronting, aggressive talking
- celebrate: cheering, dancing, jumping for joy, fist pump
- sad: crying, mourning, defeated, ashamed
- scared: terrified, cowering, backing away
- angry: furious, stomping, punching walls
- think: pondering, scratching head, looking around
- react: surprised, shocked, double-take
- greet: waving, handshake, bow, salute
- sit: sitting, sitting at computer, sitting on chair
- work: typing, writing, using tools, working
- dance: dancing (any style)
- fight: punching, kicking, martial arts, boxing
- fall: falling, tripping, knocked down
- death: dying, collapsing
- laugh: laughing, LOL
- nod: nodding yes, head shake no
- point: pointing at something
- look: looking around, searching
- pickup: picking up object, bending down
- climb: climbing, jumping up
- crouch: crouching, sneaking, ducking
- magic: casting spell, supernatural gesture
- weapon: sword, gun, bow actions
- sport: sports-specific (golf, basketball, etc.)
- locomotion: turns, strafing, specific movement patterns
- other: doesn't fit above categories

Also assign emotion tags: neutral, happy, sad, angry, scared, excited, calm, confused, confident, nervous"""

catalog = {}

# Process in batches
for i in range(0, len(anims), BATCH_SIZE):
    batch = anims[i:i+BATCH_SIZE]
    batch_num = i // BATCH_SIZE + 1
    total_batches = (len(anims) + BATCH_SIZE - 1) // BATCH_SIZE
    print(f"\nBatch {batch_num}/{total_batches} ({len(batch)} animations)...")
    
    anim_list = "\n".join(f"- {a}" for a in batch)
    
    prompt = f"""/no_think
Categorize these Mixamo animations for use in 3D scene generation. For each, output ONLY a JSON object on one line.

Format: {{"name": "Animation_Name", "category": "primary_cat", "tags": ["tag1", "tag2"], "emotion": "emotion", "description": "brief 5-10 word description", "useful": true/false}}

Set useful=true if this would work well for a mfer (stick figure character) in a short video skit. Set useful=false for weapon-specific, sport-specific, or very niche animations that rarely apply.

{CATEGORIES}

Animations:
{anim_list}

Output ONLY the JSON lines, no other text:"""

    try:
        result = subprocess.run(
            ['ollama', 'run', MODEL],
            input=prompt, capture_output=True, text=True, timeout=120
        )
        
        output = result.stdout.strip()
        lines = output.split('\n')
        parsed = 0
        for line in lines:
            line = line.strip()
            if not line or not line.startswith('{'):
                continue
            # Clean up common JSON issues
            line = line.rstrip(',')
            try:
                obj = json.loads(line)
                name = obj.get('name', '')
                if name and name in batch:
                    catalog[name] = {
                        'category': obj.get('category', 'other'),
                        'tags': obj.get('tags', []),
                        'emotion': obj.get('emotion', 'neutral'),
                        'description': obj.get('description', ''),
                        'useful': obj.get('useful', False)
                    }
                    parsed += 1
            except json.JSONDecodeError:
                # Try to extract JSON from line
                match = re.search(r'\{.*\}', line)
                if match:
                    try:
                        obj = json.loads(match.group())
                        name = obj.get('name', '')
                        if name and name in batch:
                            catalog[name] = {
                                'category': obj.get('category', 'other'),
                                'tags': obj.get('tags', []),
                                'emotion': obj.get('emotion', 'neutral'),
                                'description': obj.get('description', ''),
                                'useful': obj.get('useful', False)
                            }
                            parsed += 1
                    except:
                        pass
        
        print(f"  Parsed {parsed}/{len(batch)} animations")
        
        # Save progress after each batch
        with open(OUTPUT, 'w') as f:
            json.dump(catalog, f, indent=2)
            
    except subprocess.TimeoutExpired:
        print(f"  Timeout on batch {batch_num}, skipping")
    except Exception as e:
        print(f"  Error: {e}")

# Final summary
useful_count = sum(1 for v in catalog.values() if v.get('useful'))
print(f"\n=== COMPLETE ===")
print(f"Cataloged: {len(catalog)}/{len(anims)}")
print(f"Useful for skits: {useful_count}")
print(f"Saved to: {OUTPUT}")

# Print category breakdown
from collections import Counter
cats = Counter(v['category'] for v in catalog.values())
print(f"\nCategory breakdown:")
for cat, count in cats.most_common():
    print(f"  {cat}: {count}")
