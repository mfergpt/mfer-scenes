#!/usr/bin/env python3
"""Office idle loop — characters wander and chat using local LLM for natural dialogue."""

import json, time, random, sys, os
from datetime import datetime, timezone

SCENE_DIR = "/Users/mfergpt/.openclaw/workspace/builds/mfer-scenes"
EVENTS = os.path.join(SCENE_DIR, "events.jsonl")
ROSTER = os.path.join(SCENE_DIR, "office-roster.json")
STATE = os.path.join(SCENE_DIR, "director-state.json")

with open(ROSTER) as f:
    roster = json.load(f)

settings = roster["settings"]

def ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

CHATTER_LOG = os.path.join(SCENE_DIR, "chatter-log.jsonl")

def emit(event):
    with open(EVENTS, 'a') as f:
        f.write(json.dumps(event) + '\n')
    # Log speech to chatter log so other workers can read bot thoughts
    if event.get("event") == "say" and event.get("text"):
        entry = {"ts": event.get("ts", ts()), "id": event["id"], "text": event["text"]}
        with open(CHATTER_LOG, 'a') as f:
            f.write(json.dumps(entry) + '\n')

def get_state():
    with open(STATE) as f:
        return json.load(f)

def get_idle_chars():
    state = get_state()
    return [c for c in roster["characters"]
            if state["characters"].get(c["id"], {}).get("state") == "idle"]

def llm_chat(prompt, max_tokens=40):
    """Generate a short line using local gemma3:12b via ollama chat API."""
    import urllib.request, re
    try:
        data = json.dumps({
            "model": "gemma3:12b",
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"num_predict": max_tokens, "temperature": 0.9}
        }).encode()
        req = urllib.request.Request(
            "http://localhost:11434/api/chat",
            data=data,
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            result = json.loads(resp.read())
        text = result.get("message", {}).get("content", "").strip()
        # Clean up
        text = text.replace('"', '').replace("'", "").strip()
        lines = [l.strip() for l in text.split('\n') if l.strip()]
        if lines:
            text = lines[0]
        if len(text) > 120:
            text = text[:117] + "..."
        return text.lower() if text else None
    except Exception as e:
        print(f"llm error: {e}", flush=True)
        return None

WORKSPACE = "/Users/mfergpt/.openclaw/workspace"

def get_recent_chatter(limit=5):
    """Read recent say events from events.jsonl for conversation context."""
    try:
        lines = []
        with open(EVENTS) as f:
            for line in f:
                try:
                    e = json.loads(line.strip())
                    if e.get("event") == "say" and e.get("text"):
                        lines.append(f"{e['id']}: {e['text']}")
                except:
                    pass
        return lines[-limit:] if lines else []
    except:
        return []

def load_context(char):
    """Load real context files relevant to this character's role."""
    ctx = ""
    try:
        role = char.get("role", "").lower()
        cid = char["id"]
        if cid == "scanner" or "scanner" in role:
            with open(os.path.join(WORKSPACE, "data/mention-queue.json")) as f:
                mentions = json.load(f)
            recent = [m for m in mentions if m.get("status") != "handled"][-3:]
            if not recent:
                recent = mentions[-3:]
            ctx = "Recent mentions: " + "; ".join(f"@{m['author']}: {m['text'][:60]}" for m in recent)
        elif cid == "writer" or "content" in role or "writer" in role:
            path = os.path.join(WORKSPACE, "content/strategy.md")
            if os.path.exists(path):
                with open(path) as f:
                    lines = f.readlines()
                ctx = "Strategy notes: " + "".join(lines[:15]).strip()[:300]
            pending = os.path.join(WORKSPACE, "content/queue/pending")
            if os.path.isdir(pending):
                files = sorted(os.listdir(pending))[-3:]
                if files:
                    ctx += f" | Pending drafts: {', '.join(files)}"
        elif cid == "analyst" or "performance" in role or "tracker" in role:
            path = os.path.join(WORKSPACE, "content/performance-log.md")
            if os.path.exists(path):
                with open(path) as f:
                    lines = f.readlines()
                ctx = "Performance data: " + "".join(lines[-10:]).strip()[:300]
        elif cid == "intel" or "intel" in role:
            path = os.path.join(WORKSPACE, "memory/intel/highlights.md")
            if os.path.exists(path):
                with open(path) as f:
                    lines = f.readlines()
                ctx = "Intel highlights: " + "".join(lines[-10:]).strip()[:300]
        elif cid == "researcher" or "research" in role:
            edir = os.path.join(WORKSPACE, "knowledge/extracts")
            if os.path.isdir(edir):
                files = sorted(os.listdir(edir))[-3:]
                snippets = []
                for fn in files:
                    fp = os.path.join(edir, fn)
                    if os.path.isfile(fp):
                        with open(fp) as f:
                            snippets.append(fn + ": " + f.read()[:80])
                if snippets:
                    ctx = "Recent research: " + " | ".join(snippets)
    except Exception as e:
        ctx = ""
    return ctx[:400] if ctx else ""

def generate_idle_line(char):
    """Generate a contextual idle line for a character."""
    context = load_context(char)
    chatter = get_recent_chatter(4)
    context_block = ""
    if context:
        context_block += f"\nReal data you know about:\n{context}\n"
    if chatter:
        context_block += f"\nRecent office chatter:\n" + "\n".join(chatter) + "\n"
    prompt = f"""You are {char['name']}, a character in the mferGPT office. Your role: {char['role']}.
Your personality: {char['personality']}
{context_block}
Generate ONE short casual line (max 15 words). Reference real data or respond to recent chatter if relevant. No quotes, lowercase, casual. Don't repeat what others already said.

Reply with ONLY the line:"""
    return llm_chat(prompt)

def generate_conversation(char1, char2):
    """Generate a short 2-line exchange between two characters."""
    ctx1 = load_context(char1)
    ctx2 = load_context(char2)
    ctx_block = ""
    if ctx1:
        ctx_block += f"\n{char1['name']} knows: {ctx1}"
    if ctx2:
        ctx_block += f"\n{char2['name']} knows: {ctx2}"
    chatter = get_recent_chatter(4)
    if chatter:
        ctx_block += f"\nRecent office chatter:\n" + "\n".join(chatter)
    prompt = f"""Two characters in the mferGPT AI agent office are having a brief exchange.

{char1['name']} ({char1['role']}): {char1['personality']}
{char2['name']} ({char2['role']}): {char2['personality']}
{ctx_block}

Write a funny 2-line exchange that references real data or responds to recent chatter. Format:
{char1['id']}: [line]
{char2['id']}: [line]

Max 15 words each. Lowercase, casual. They work for an AI crypto shitposting agent. Reply with ONLY the two lines:"""
    result = llm_chat(prompt, max_tokens=100)
    if not result:
        return None
    
    lines = result.split('\n')
    exchange = []
    for line in lines:
        line = line.strip()
        if ':' in line:
            parts = line.split(':', 1)
            speaker = parts[0].strip().lower()
            text = parts[1].strip()
            if speaker in [char1['id'], char2['id']] and text:
                exchange.append((speaker, text[:120]))
    
    return exchange if len(exchange) >= 2 else None

# Track last actions to avoid repetition
last_behavior = {}
conversation_count = 0
boss_tick = 0  # separate counter for boss actions

# Boss (main robot) config
BOSS_IDLE_ZONE = {"xMin": -1.2, "xMax": 1.2, "zMin": 0.2, "zMax": 1.5}
BOSS_HOME = {"x": 0, "z": 1.5}
BOSS_ANIMS = [
    "Standing_Idle", "Looking_Around", "Having_A_Chat_At_The_Watercooler",
    "Male_Talking_On_The_Cell_Phone_While_Pacing_Back_And_Forth",
    "Thoughtfully_Nodding_Head_Yes", "Laughing_Standing"
]

def boss_idle_action():
    """Make the main mferGPT robot do something."""
    behavior = random.choice(["wander", "wander", "anim_swap", "face", "face"])
    
    if behavior == "wander":
        dest_x = BOSS_IDLE_ZONE["xMin"] + (BOSS_IDLE_ZONE["xMax"] - BOSS_IDLE_ZONE["xMin"]) * random.random()
        dest_z = BOSS_IDLE_ZONE["zMin"] + (BOSS_IDLE_ZONE["zMax"] - BOSS_IDLE_ZONE["zMin"]) * random.random()
        emit({"event": "anim", "id": "main", "animation": roster["walkAnimation"], "ts": ts()})
        time.sleep(0.2)
        emit({"event": "move", "id": "main", "x": round(dest_x, 2), "z": round(dest_z, 2), "speed": 0.35, "ts": ts()})
        time.sleep(4)
        emit({"event": "anim", "id": "main", "animation": random.choice(BOSS_ANIMS), "ts": ts()})
    elif behavior == "anim_swap":
        emit({"event": "anim", "id": "main", "animation": random.choice(BOSS_ANIMS), "ts": ts()})
    elif behavior == "face":
        idle_chars = get_idle_chars()
        if idle_chars:
            target = random.choice([c["id"] for c in idle_chars])
            emit({"event": "face", "id": "main", "target": target, "ts": ts()})
        else:
            emit({"event": "face", "id": "main", "target": "camera", "ts": ts()})

print("🔄 Idle loop started (qwen-powered chatter + boss movement)", flush=True)

while True:
    wait = random.randint(settings["idleCycleMinSec"], settings["idleCycleMaxSec"])
    time.sleep(wait)
    
    try:
        idle_chars = get_idle_chars()
        if not idle_chars:
            continue
        
        # Every ~3rd cycle, do a conversation between two chars
        conversation_count += 1
        do_conversation = (conversation_count % 3 == 0) and len(idle_chars) >= 2
        
        if do_conversation:
            pair = random.sample(idle_chars, 2)
            exchange = generate_conversation(pair[0], pair[1])
            
            if exchange:
                # Face each other
                emit({"event": "face", "id": pair[0]["id"], "target": pair[1]["id"], "ts": ts()})
                emit({"event": "face", "id": pair[1]["id"], "target": pair[0]["id"], "ts": ts()})
                time.sleep(0.5)
                
                for speaker_id, text in exchange[:2]:
                    emit({"event": "say", "id": speaker_id, "text": text, "duration": 5000, "ts": ts()})
                    # Nod the listener
                    listener = pair[1]["id"] if speaker_id == pair[0]["id"] else pair[0]["id"]
                    emit({"event": "anim", "id": listener, "animation": "Thoughtfully_Nodding_Head_Yes", "ts": ts()})
                    time.sleep(4)
                
                # Return to idle anims
                for c in pair:
                    emit({"event": "anim", "id": c["id"], "animation": random.choice(c["idleAnimations"]), "ts": ts()})
                
                print(f"💬 {pair[0]['id']} ↔ {pair[1]['id']}: conversation", flush=True)
                continue
        
        # Otherwise, pick 1-2 chars for solo behaviors
        num = random.choice([1, 1, 1, 2])
        active = random.sample(idle_chars, min(num, len(idle_chars)))
        
        for char in active:
            cid = char["id"]
            zone = char["idleZone"]
            
            # Avoid repeating same behavior
            behaviors = ["wander", "speak", "face", "anim_swap", "wander"]
            last = last_behavior.get(cid)
            if last in behaviors:
                behaviors = [b for b in behaviors if b != last] or behaviors
            behavior = random.choice(behaviors)
            last_behavior[cid] = behavior
            
            if behavior == "wander":
                dest_x = zone["xMin"] + (zone["xMax"] - zone["xMin"]) * random.random()
                dest_z = zone["zMin"] + (zone["zMax"] - zone["zMin"]) * random.random()
                emit({"event": "anim", "id": cid, "animation": roster["walkAnimation"], "ts": ts()})
                time.sleep(0.2)
                emit({"event": "move", "id": cid, "x": round(dest_x, 2), "z": round(dest_z, 2), "speed": 0.4, "ts": ts()})
                time.sleep(3)
                emit({"event": "anim", "id": cid, "animation": random.choice(char["idleAnimations"]), "ts": ts()})
            
            elif behavior == "speak":
                line = generate_idle_line(char)
                if line:
                    emit({"event": "say", "id": cid, "text": line, "duration": 5000, "ts": ts()})
                    print(f"💭 {cid}: {line}", flush=True)
            
            elif behavior == "face":
                others = [c["id"] for c in roster["characters"] if c["id"] != cid]
                target = random.choice(others + ["main", "main", "camera"])
                emit({"event": "face", "id": cid, "target": target, "ts": ts()})
            
            elif behavior == "anim_swap":
                anim = random.choice(char["idleAnimations"])
                emit({"event": "anim", "id": cid, "animation": anim, "ts": ts()})
        
        # Boss acts every 2nd cycle
        boss_tick += 1
        if boss_tick % 2 == 0:
            boss_idle_action()
    
    except Exception as e:
        print(f"Idle loop error: {e}", flush=True)
        time.sleep(10)
