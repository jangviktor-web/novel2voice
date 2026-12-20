#!/usr/bin/env python3
"""auto_cast.py — 扔小说文本，自动多角色朗读（novel2voice 补丁模块，stdlib only）。

流程：切分旁白/对话 → 提取说话人 → 推断性别/年龄 → 每角色分配不同音色
（characters.json 持久化，跨章不漂移）→ 调 tts.kalaok.cc.cd 合成 → ffmpeg 合并。

用法：
    python3 auto_cast.py novel.txt out.mp3 [--characters characters.json] [--dry-run]
"""
import argparse, json, os, re, subprocess, sys, tempfile, urllib.request

API_URL = os.environ.get("EDGE_TTS_ENDPOINT", "https://tts.kalaok.cc.cd/v1/audio/speech")
API_KEY = os.environ.get("EDGE_TTS_KEY", "sk-1234567890")
NARRATOR, NARRATOR_VOICE = "旁白", "zh-CN-YunyangNeural"

# 每组多个音色，轮流分配 -> 同性别同年龄的不同角色声音也不同（原实现每组只有一个）
VOICE_POOLS = {
    ("male", "child"):   ["zh-CN-YunxiaNeural"],
    ("male", "young"):   ["zh-CN-YunxiNeural", "zh-CN-YunfengNeural"],
    ("male", "middle"):  ["zh-CN-YunjianNeural", "zh-CN-YunfengNeural"],
    ("male", "elder"):   ["zh-CN-YunzeNeural"],
    ("female", "child"): ["zh-CN-XiaoshuangNeural"],
    ("female", "young"): ["zh-CN-XiaoxiaoNeural", "zh-CN-XiaomengNeural", "zh-CN-XiaohanNeural"],
    ("female", "middle"):["zh-CN-XiaoyiNeural", "zh-CN-XiaomoNeural"],
    ("female", "elder"): ["zh-CN-XiaoruiNeural", "zh-CN-XiaoyiNeural"],
    ("unknown", "child"):["zh-CN-XiaoshuangNeural", "zh-CN-YunxiaNeural"],
    ("unknown", "young"):["zh-CN-XiaohanNeural", "zh-CN-YunfengNeural", "zh-CN-XiaomengNeural", "zh-CN-YunxiNeural"],
    ("unknown", "middle"):["zh-CN-XiaomoNeural", "zh-CN-YunjianNeural"],
    ("unknown", "elder"):["zh-CN-YunzeNeural", "zh-CN-XiaoruiNeural"],
}
VERBS = r"(?:说道|说|道|喊道|叫道|问道|答道|笑道|哭道|怒道|低声说|小声说|大声喊|缓缓说|开口|嘀咕|吼道|叹道)"
ADVERBS = r"(?:缓缓|小声|大声|冷冷|笑着|低声|高声|轻声|慢慢|忽然|突然|苦笑着|冷笑着)*"
NAME = r"([\u4e00-\u9fff]{2,4}?)"
BEFORE_RE = re.compile(NAME + ADVERBS + VERBS + r"[：:]?\s*$")
BEFORE_COLON_RE = re.compile(NAME + r"[：:]\s*$")
AFTER_RE = re.compile(r"^[，。！？\s]*" + NAME + ADVERBS + VERBS)
QUOTE_RE = re.compile(r"[“「『\"]([^”」』\"]+)[”」』\"]")
BAD = {"她的","他的","声音","眼里","后面","头摸","笑了","喊道","说道","什么","怎么","自己","他们","她们","孩子们","师兄","师姐"}
BAD_SUB = ("的", "了", "着", "在", "把", "被", "从", "到", "和", "与", "就", "也", "都", "不", "没", "有", "是")

def clean(name):
    if not name or name in BAD or any(s in name for s in BAD_SUB):
        return None
    # 去掉句首状语粘连：取最后 2-3 字若全名过长且含动词痕迹
    for suf in ("缓缓", "小声", "大声", "冷冷", "笑着"):
        if name.endswith(suf):
            name = name[: -len(suf)]
    return name if 2 <= len(name) <= 4 else None

def attribute(before, after, known):
    """从引号前后文找说话人：优先已知角色名，其次 名字+说话动词。"""
    head = re.split(r"[，。：:]", before.strip())[0]
    for k in known:
        if head.startswith(k):
            return k
    for ctx, rx in ((before, BEFORE_RE), (after, AFTER_RE), (before, BEFORE_COLON_RE)):
        m = rx.search(ctx)
        if m:
            n = clean(m.group(1))
            if n:
                # 若捕获名以已知角色名结尾/开头，归一到已知角色
                for k in known:
                    if n.endswith(k) or n.startswith(k):
                        return k
                return n
    # 无动词时：前文最近出现的已知角色
    hits = [(before.rfind(k), k) for k in known if k in before]
    hits = [h for h in hits if h[0] >= 0]
    if hits:
        return max(hits)[1]
    return None

def parse(text):
    segments, known = [], []
    # 第一遍收集候选角色名（名字+动词），供归一与无动词归属
    for m in re.finditer(NAME + ADVERBS + VERBS + r"[：:。！？“「]", text):
        n = clean(m.group(1))
        if n and n not in known:
            known.append(n)
    last_speaker = None
    for para in re.split(r"\n+", text):
        para = para.strip()
        if not para:
            continue
        pos = 0
        for m in QUOTE_RE.finditer(para):
            before = para[pos:m.start()]
            after = para[m.end():m.end() + 30]
            speaker = attribute(before, after, known) or last_speaker or "未知角色"
            if speaker not in known and speaker != "未知角色":
                known.append(speaker)
            last_speaker = speaker
            # 前文旁白：去掉尾部“某某说道：”归属语，避免旁白把归属念两遍时过长——保留原文更自然，故只去尾冒号
            narr = before.strip().rstrip("：:")
            if narr:
                segments.append((NARRATOR, narr))
            segments.append((speaker, m.group(1).strip()))
            pos = m.end()
            # 跳过引号后的归属语（某某喊道。），不让旁白重复念
            am = re.match(r"^[，。]?\s*[\u4e00-\u9fff]{2,4}?" + ADVERBS + VERBS + r"[。！？]?", para[pos:])
            if am and clean(am.group(0).strip("，。！？")) is not None or (am and speaker in am.group(0)):
                pos += am.end()
        tail = para[pos:].strip()
        if tail:
            segments.append((NARRATOR, tail))
    return segments, known

FEMALE_HINTS = ("她", "姑娘", "小姐", "师姐", "师妹", "女子", "姐姐", "妹妹", "妈妈", "母亲", "夫人", "奶奶", "婆婆", "丫鬟", "女王", "公主")
MALE_HINTS = ("师兄", "师弟", "少年", "公子", "少爷", "先生", "哥哥", "弟弟", "爸爸", "父亲", "爷爷", "老汉", "老者", "汉子", "将军", "皇帝", "他")
ELDER_HINTS = ("老", "爷爷", "奶奶", "婆婆", "长老", "掌门", "翁", "苍老", "白发")
CHILD_HINTS = ("八岁", "七岁", "六岁", "五岁", "十岁", "孩子", "小孩", "孩童", "幼", "丫鬟", "书童")
MIDDLE_HINTS = ("中年", "夫人", "母亲", "父亲", "妈妈", "爸爸", "大叔", "阿姨")

def infer(name, text):
    text = QUOTE_RE.sub('', text)  # 只看旁白语境，对话里的称呼不算本人特征
    # 只取含角色名的句子，避免邻近其他角色的特征串扰
    sents = [x for x in re.split(r"[。！？\n]", text) if name in x]
    ctx = " ".join(sents)
    f = sum(ctx.count(h) * (1 if h == "她" else 3) for h in FEMALE_HINTS)
    m_ = sum(ctx.count(h) * (1 if h == "他" else 3) for h in MALE_HINTS)
    gender = "female" if f > m_ else "male" if m_ > f else "unknown"
    if name.startswith("老") or any(h in ctx for h in ("爷爷", "奶奶", "婆婆", "长老", "白发", "苍老", "老翁", "老者")):
        age = "elder"
    elif any(h in ctx for h in CHILD_HINTS) or (name.startswith("小") and "岁" in ctx):
        age = "child"
    elif any(h in ctx for h in MIDDLE_HINTS):
        age = "middle"
    else:
        age = "young"
    return gender, age

def assign_cast(characters, text, saved):
    """saved: characters.json 已有映射，永不改派；新角色从对应池里挑未占用音色。"""
    cast = dict(saved)
    used = {v["voice"] for v in cast.values()} | {NARRATOR_VOICE}
    for name in characters:
        if name in cast:
            continue
        gender, age = infer(name, text)
        pool = VOICE_POOLS.get((gender, age), VOICE_POOLS[("unknown", "young")])
        voice = next((v for v in pool if v not in used), None)
        if voice is None:  # 池用完：跨池找任意未占用，实在没有才复用池首
            allv = [v for p in VOICE_POOLS.values() for v in p]
            voice = next((v for v in allv if v not in used), pool[0])
        cast[name] = {"voice": voice, "gender": gender, "age": age}
        used.add(voice)
    return cast

def synth(text, voice, out):
    # 用 curl 而非 urllib：Cloudflare 会对 Python 指纹返回 403（实测）
    body = json.dumps({"model": "tts-1", "input": text, "voice": voice})
    for attempt in range(3):
        r = subprocess.run(["curl", "-s", "-m", "60", "-o", out, "-w", "%{http_code}",
                            API_URL, "-H", f"Authorization: Bearer {API_KEY}",
                            "-H", "Content-Type: application/json", "-d", body],
                           capture_output=True, text=True)
        if r.stdout.strip() == "200" and os.path.exists(out) and os.path.getsize(out) > 1000:
            return True
        print(f"  retry {attempt+1} {voice}: HTTP {r.stdout.strip()}", file=sys.stderr)
    return False

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("output")
    ap.add_argument("--characters", default="characters.json")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    text = open(a.input, encoding="utf-8").read()
    segments, characters = parse(text)
    saved = {}
    if os.path.exists(a.characters):
        saved = json.load(open(a.characters, encoding="utf-8"))
    cast = assign_cast(characters, text, saved)
    json.dump(cast, open(a.characters, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("🎭 角色音色（已写入 %s，跨章复用）:" % a.characters)
    print(f"  {NARRATOR} -> {NARRATOR_VOICE}")
    for n, v in cast.items():
        print(f"  {n} -> {v['voice']} ({v['gender']}/{v['age']})")
    print(f"共 {len(segments)} 段")
    for sp, tx in segments:
        print(f"  [{sp}] {tx[:40]}")
    if a.dry_run:
        return
    with tempfile.TemporaryDirectory() as td:
        parts = []
        for i, (sp, tx) in enumerate(segments):
            voice = NARRATOR_VOICE if sp == NARRATOR else cast.get(sp, {}).get("voice", "zh-CN-XiaohanNeural")
            p = os.path.join(td, f"{i:04d}.mp3")
            if synth(tx, voice, p):
                parts.append(p)
            else:
                print(f"  ⚠ 跳过失败段 {i} [{sp}]", file=sys.stderr)
        lst = os.path.join(td, "list.txt")
        open(lst, "w").write("\n".join(f"file '{p}'" for p in parts))
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                        "-c:a", "libmp3lame", "-q:a", "4", a.output],
                       check=True, capture_output=True)
    print(f"✅ {a.output} ({os.path.getsize(a.output)} bytes, {len(parts)}/{len(segments)} 段)")

if __name__ == "__main__":
    main()
