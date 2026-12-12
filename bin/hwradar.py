"""hwradar - the hardware-mod radar for ai-daily.

Goal: flag a hardware mod that helps local-AI homelabs (memory/compute unlocks, VRAM mods, firmware/fuse tricks,
P2P/PCIe unlocks) within ~24 h of its first public mention, BEFORE the press and before used prices move.
Built from the CMP 170HX case (2026-07-18): the first signals were a GitHub commit "Memory working!", copies of the
repo, a fork surge and two Hacker News posts with 2-3 points. The press came 3-8 weeks later.

Signals (all honest, a few dozen requests a night):
  GitHub repo search  - mod words / hardware names, created or pushed in the window
  GitHub commit search - success phrases ("memory working", "unlocked", MiB figures)
  Hacker News          - stories AND comments, no points floor
  Google News          - English + Chinese (解锁 显存 / 矿卡 / 魔改)
Rules (script, never the model): a hardware name must appear with a mod word or a capacity jump (8GB -> 64GB).
Signals are grouped per hardware and climb a claim ladder:
  1 research ("may be unlockable")  2 claimed working  3 independently confirmed  4 in the press
Tracked for 14 days in DATA/radar.json. Standard library only.

  replay(datetime) re-runs the GitHub + HN part with every query bounded to that moment (forks and copies counted
  only up to then, README read at the last commit before then) - used to test against past events.
"""
import datetime as dt
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

UA = 'ai-daily/1.0 (personal news digest; hardware-mod radar)'
TRACK_DAYS = 14

HW = [  # (key, display name, regex, cheap-used class?)
    ('cmp-hx', 'NVIDIA CMP mining cards', r'\bcmp[ -]?\d{2,3} ?hx\b|\bcmp ?\d{2,3}-\d{3}\b|cmp ?unlock|矿卡', True),
    ('ga100', 'GA100 / A100-class', r'\bga100\b|\ba100\b|\ba800\b', True),
    ('tesla-old', 'Tesla V100 / P100 / P40 / M40 / K80', r'\b(tesla )?(v100|p100|p40|m40|k80|p4|t4)\b(?![a-z0-9])|\bgv100\b|\bgp100\b|titan ?v\b', True),
    ('sxm', 'SXM modules / adapters', r'\bsxm[2-5]?\b', True),
    ('instinct', 'AMD Instinct MI-series', r'\bmi(25|50|60|100|210|250)x?\b|\binstinct\b', True),
    ('amd-hbm', 'AMD Vega / Fury (HBM)', r'vega ?(56|64|frontier|20)|r9 ?(fury|nano)|fury ?x|\bwx ?9100\b', True),
    ('amd-pro', 'AMD Radeon Pro V620 / W-series / VII', r'\bv620\b|\bw(6800|7800|7900)\b|radeon (pro )?vii', True),
    ('arc', 'Intel Arc / Arc Pro', r'\barc (pro )?[ab]\d{2,3}\b|\bb(50|60|65|70|580)\b(?=.{0,30}(gpu|arc|gb))|battlemage', False),
    ('rtx', 'GeForce RTX (memory mods)', r'\brtx ?(20[6-8]0|30[6-9]0|40[6-9]0|50[6-9]0)( ?ti| ?super)?\b', False),
    ('radeon', 'Radeon RX', r'\brx ?(6[6-9]00|7[6-9]00|9070)( ?xtx?)?\b|7900 ?xtx', False),
    ('quadro', 'Quadro / RTX A-series workstation', r'\bquadro\b|\brtx ?a(2000|4000|4500|5000|6000)\b|\ba(40|6000)\b(?= ?(gpu|48|card))', True),
    ('apu', 'Strix Halo / unified-memory boxes', r'strix halo|ai max\+? ?\d{3}|ryzen ai max|dgx spark|\bgb10\b', False),
    ('sbc', 'NPUs / small boards', r'\brk3588\b|\bxdna\d?\b|\bnpu\b(?=.{0,30}(unlock|llm|driver))|hailo|tenstorrent|jetson', False),
    ('mini', 'N100/N150 mini PCs', r'\bn(97|100|150|200|305|355)\b(?=.{0,40}(ram|bios|memory|mini|laptop))', False),
    ('gpu-generic', 'GPU (other)', r'mining (gpu|card)|\bhbm2e?\b|\bgpu\b|graphics card|显卡|显存', False),
]
MOD = re.compile(r'unlock(s|ed|er|ing|able)?\b|unlobotom|\bv?bios mod|(flash|flashed|flashing|cross-?flash)\w* .{0,15}(v?bios|firmware)|'
                 r'\bfuses?\b|\bjtag\b|(memory|vram|ram) (mod|unlock|upgrade|expan\w*|doubl\w*)|\b\d{2,3} ?gb mod|reball|re-?solder|'
                 r'\bp2p\b.{0,20}(unlock|enabl|patch|work)|pcie gen ?\d (unlock|retrain)|link retrain|soft[- ]?unlock|'
                 r'restor\w* (full|locked|the locked)|locked[- ]away|hack(ed|s)? .{0,20}(gpu|card|vram|memory)|voltage glitch|'
                 r'解锁|魔改|破解|扩容', re.I)
SUCCESS = re.compile(r'\b(working|works|worked|unlocked|confirmed|verified|tested|success\w*|passes|passed|stable|'
                     r'achiev\w*|now (shows|reports|has|runs)|done|it lives|is real)\b|成功|实测|亲测', re.I)
TENTATIVE = re.compile(r'\?|\b(claims?|claimed|anyone|rumou?red|can be|supposedly|reportedly|apparently|may|might|could|possibl\w*|potential\w*|attempt\w*|wip|research|investigat\w*|explor\w*|'
                       r'scaffold|probe|untested|theor\w*|rumou?r\w*|plan(ned)?|idea)\b|可能|尝试', re.I)
NOISE = re.compile(r'bootloader|android|iphone|xiaomi|samsung galaxy|game|dota|palworld|music|kugou|netease|spotify|'
                   r'netflix|premium|vip|crack(ed)? (game|app)|minecraft|f1 live|apk|cheat|license key|activation', re.I)
JUMP = re.compile(r'(?<![\d.])(\d{1,3}(?:\.\d)?)\s?(?:GB|GiB|G)\b(?!\s?/\s?s)[^\d\n]{1,25}?(?:→|->|=>|\bto\b|\binto\b|变成|成)\s?(\d{1,3}(?:\.\d)?)\s?(?:GB|GiB|G)\b(?!\s?/\s?s)', re.I)
SIZE = re.compile(r'(?:unlock\w*|restor\w*|expos\w*|full|解锁)\b.{0,60}?(?<![\d.])(\d{2,3}) ?(?:GB|GiB|G)\b(?!\s?/\s?s)', re.I)
MIB = re.compile(r'\b(\d{4,6})\s?MiB\b[^\n]{1,40}?\b(\d{4,6})\s?MiB\b')


MODEL_RX = re.compile(r'\bcmp[ -]?(\d{2,3}) ?hx\b|\bcmp ?(\d{2,3}-\d{3})\b|\b(v100|p100|p40|m40|k80|a100|a800|mi\d{2,3}x?|v620|'
                      r'w\d{4}|titan ?v|radeon (?:pro )?vii|gv100|gp100|vega ?(?:56|64|20)|fury ?x?|rtx ?\d{4}(?: ?ti| ?super)?|rx ?\d{4}(?: ?xtx?)?|7900 ?xtx|arc (?:pro )?[ab]\d{2,3}|b(?:50|60|65|70|580)|'
                      r'rk3588|n(?:97|100|150|200|305|355)|strix halo|dgx spark|gb10|jetson \w+)\b', re.I)


BRAND = {'cmp-hx': 'NVIDIA', 'ga100': 'NVIDIA', 'tesla-old': 'NVIDIA Tesla', 'sxm': 'NVIDIA', 'quadro': 'NVIDIA', 'rtx': 'NVIDIA',
         'instinct': 'AMD Instinct', 'amd-pro': 'AMD Radeon Pro', 'radeon': 'AMD', 'arc': 'Intel', 'mini': 'Intel', 'apu': '', 'sbc': ''}


def hw_of(text):
    """-> (key, display name, cheap-used?) for the most specific hardware named: one card model = one story
    (a CMP 40HX unlock is different news from the CMP 170HX one)."""
    t = text or ''
    for key, name, rx, cheap in HW:
        if not re.search(rx, t, re.I):
            continue
        model = None
        m = MODEL_RX.search(t)
        if m:
            if m.group(1) or m.group(2):
                model = f'CMP {m.group(1)}HX' if m.group(1) else f'CMP {m.group(2)}'
            else:
                model = re.sub(r'\s+', ' ', m.group(3)).upper()
        elif key == 'cmp-hx':
            m2 = re.search(r'(\d{2,3}) ?hx\b', t, re.I)
            model = f'CMP {m2.group(1)}HX' if m2 else ('CMP 170HX' if re.search(r'ga100|a100', t, re.I) else None)
        if model:
            if key == 'cmp-hx' and not model.startswith('CMP'):
                model = 'CMP 170HX' if model in ('A100', 'GA100') else model
            brand = 'NVIDIA' if model.startswith('TITAN') else 'AMD' if 'RADEON' in model else BRAND.get(key, '')
            label = f'{brand} {model}'.replace('RADEON', 'Radeon').replace('TITAN', 'Titan').strip()
            return f'{key}:{re.sub(r"[^a-z0-9]", "", model.lower())}', label, cheap
        return key, name, cheap
    return None


# ---------------------------------------------------------------- HBM unlock watch (the user's top priority)
# Every GPU with HBM memory, its stock sizes, and the GPU-model key hw_of() gives it. A claim that one of these shows MORE
# memory than it shipped with (V100 16 GB -> 32 GB, MI50 16 -> 32, CMP 170HX 8 -> 64) is alerted from the first chatter.
HBM_CARDS = [  # (display, regex, stock sizes in GB)
    ('NVIDIA CMP 170HX', r'cmp[ -]?170 ?hx', (8, 10)),
    ('NVIDIA CMP 100-210', r'cmp ?100-?210', (16,)),
    ('NVIDIA V100 / GV100 / Titan V', r'\bv100\b|\bgv100\b|titan ?v\b', (12, 16, 32)),
    ('NVIDIA P100', r'\bp100\b|\bgp100\b', (12, 16)),
    ('NVIDIA A100 / A800 / A30', r'\ba100\b|\ba800\b|\ba30\b', (24, 40, 80)),
    ('NVIDIA H100 / H800', r'\bh100\b|\bh800\b|\bgh100\b', (80, 94)),
    ('AMD MI50 / MI60 / Radeon VII', r'\bmi ?(50|60)\b|radeon (pro )?vii|vega ?20', (16, 32)),
    ('AMD MI100 / MI210', r'\bmi ?(100|210)\b', (32, 64)),
    ('AMD MI25 / Vega HBM2', r'\bmi ?25\b|vega ?(56|64|frontier)|\bwx ?9100\b', (8, 16)),
    ('AMD Fury / Nano (HBM1)', r'\br9 ?(fury|nano)\b|fury ?x', (4,)),
]
MEMW = r'(?:hbm\d?e?|vram|memory|mem\b|显存|内存|\d{1,3} ?(?:gb|gib|g)\b)'
UNLOCKW = r'(?:unlock\w*|mod(?:ded|ding)?\b|flash\w*|expan\w*|doubl\w*|enabl\w*|restor\w*|upgrad\w*|hack\w*|解锁|扩容|魔改|破解)'
HBM_TALK = re.compile(UNLOCKW + r'[^.\n]{0,60}?' + MEMW + '|' + MEMW + r'[^.\n]{0,60}?' + UNLOCKW, re.I)
SALE = re.compile(r'\b(for sale|wts|selling|sold|price|\$\d|listing|ebay|benchmark|vs\.?)\b', re.I)


def hbm_check(text):
    """-> {'card', 'stock', 'jump', 'firm'} when the text talks about MORE memory on an HBM card, else None.
    Needs the card + (an explicit 'N GB to M GB' above stock, or unlock/mod words next to memory words)."""
    t = text or ''
    for name, rx, stock in HBM_CARDS:
        if not re.search(rx, t, re.I):
            continue
        j = jump_of(t)
        explicit = bool(j and j[0] and j[1] > j[0])
        talk = HBM_TALK.search(t)
        if not explicit and not talk:
            return None
        if not explicit and SALE.search(t) and not re.search(r'unlock|解锁|扩容|魔改', t, re.I):
            return None                                   # 'V100 32GB for sale' is not an unlock
        if NOISE.search(t) and not explicit:
            return None
        if not explicit:
            # 'cheap 16 GB card once unlocked' talks about STOCK memory: needs a size above stock, two stock sizes
            # (16 and 32 for a V100 = a jump), or 'memory/VRAM/HBM' right next to the unlock word
            nums = {float(n) for n in re.findall(r'(?<![\d.])(\d{1,3}(?:\.\d)?) ?(?:gb|gib|g)\b(?!\s?/\s?s|ps|\s?per\s?s)', t, re.I)}
            bigger = any(n > min(stock) and n not in stock for n in nums)
            implied = len({n for n in nums if n in stock}) >= 2
            memtalk = re.search(UNLOCKW + r'.{0,20}?(?:hbm\d?e?|vram|memory|显存)|(?:hbm\d?e?|vram|memory|显存).{0,20}?' + UNLOCKW, t, re.I)
            if not (bigger or implied or (memtalk and not nums) or (memtalk and (bigger or implied))):
                return None
        firm = bool(SUCCESS.search(t)) and not TENTATIVE.search(t)
        return {'card': name, 'stock': stock, 'jump': j, 'firm': firm}
    return None


def jump_of(text):
    """'8 GB -> 64 GB' style capacity jump (ratio >= 1.5) -> (small, big) or None."""
    for a, b in JUMP.findall(text or ''):
        a, b = float(a), float(b)
        if b >= 1.25 * a and 2 <= a <= 512 and b <= 1024:
            return a, b
    for a, b in MIB.findall(text or ''):
        a, b = int(a), int(b)
        if b >= 1.25 * a and a >= 2048:
            return round(a / 1024), round(b / 1024)
    m = SIZE.search(text or '')                         # 'unlock ... 64GB HBM2e': the new size without the old one
    if m and 16 <= float(m.group(1)) <= 1024:
        return None, float(m.group(1))
    return None


class Net:
    """Honest, rate-limited HTTP for GitHub (uses the gh login when the keyring is unlocked) and others."""

    def __init__(self, log):
        self.log, self.last_search, self.calls = log, 0.0, 0
        self.token = None
        try:
            r = subprocess.run(['gh', 'auth', 'token'], capture_output=True, text=True, timeout=8)
            if r.returncode == 0 and r.stdout.strip():
                self.token = r.stdout.strip()
        except Exception:
            pass
        self.gap = 2.2 if self.token else 6.5          # search limit: 30/min with login, 10/min without

    def get(self, url, gh=False, search=False, timeout=25):
        h = {'User-Agent': UA}
        if gh:
            h['Accept'] = 'application/vnd.github+json'
            if self.token:
                h['Authorization'] = 'Bearer ' + self.token
        if search:
            wait = self.last_search + self.gap - time.time()
            if wait > 0:
                time.sleep(wait)
            self.last_search = time.time()
        for attempt in range(3):
            self.calls += 1
            try:
                req = urllib.request.Request(url, headers=h)
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return r.read(3_000_000)
            except urllib.error.HTTPError as e:
                if e.code in (403, 429) and attempt < 2:   # rate limit: wait for the window, then retry
                    reset = e.headers.get('x-ratelimit-reset') or e.headers.get('retry-after')
                    wait = 20
                    if reset and reset.isdigit():
                        wait = int(reset) - time.time() if int(reset) > 1e9 else int(reset)
                    time.sleep(min(70, max(5, wait + 1)))
                    continue
                raise

    def gh(self, path, search=False, **params):
        q = ('?' + urllib.parse.urlencode(params)) if params else ''
        return json.loads(self.get('https://api.github.com' + path + q, gh=True, search=search))


def _day(d):
    return d.strftime('%Y-%m-%d')


def _iso(d):
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')


def _pd(s):
    try:
        return dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
    except Exception:
        return None


# ---------------------------------------------------------------- collectors
REPO_QUERIES = ['unlock OR unlocker OR unlocked', 'vbios OR "bios mod" OR fuse OR jtag OR "voltage glitch"',
                'vram OR hbm OR "memory mod" OR "vram mod"', 'p2p OR "pcie gen" OR nvlink OR sxm',
                'CMP OR GA100 OR A100 OR V100 OR P40', 'MI50 OR MI60 OR MI100 OR Instinct OR V620',
                '"mining gpu" OR "mining card" OR 矿卡 OR 显存 OR 解锁',
                'V100 OR P100 OR GV100 OR "Titan V" OR "CMP 100-210"', 'HBM OR HBM2 OR HBM2e OR "Radeon VII" OR MI25']


def github_repos(net, start, end, replay):
    """New repos (created in the window); live runs also take repos with new pushes (a success commit to an
    existing repo, as on 2026-07-18). Kept: hardware name + (mod word or capacity jump), no game/phone noise."""
    found = {}
    ranges = [('created', start, end)] + ([] if replay else [('pushed', start, end)])
    for field, a, b in ranges:
        for q in REPO_QUERIES:
            try:
                d = net.gh('/search/repositories', search=True, q=f'{q} {field}:{_iso(a)}..{_iso(b)}', per_page=100)
            except Exception as e:
                net.log(f'  radar: github search failed ({field} "{q[:30]}"): {type(e).__name__}')
                continue
            for r in d.get('items', []):
                blob = f'{r["name"].replace("-", " ").replace("_", " ")} {r.get("description") or ""} {" ".join(r.get("topics") or [])}'
                h = hw_of(blob)
                if not h or NOISE.search(blob) or not (MOD.search(blob) or jump_of(blob)):
                    continue
                found[r['full_name']] = {'repo': r, 'hw': h, 'blob': blob}
    return found


def readme_at(net, full, until, replay):
    try:
        if replay:
            cs = net.gh(f'/repos/{full}/commits', until=_iso(until), per_page=1)
            if not cs:
                return ''
            d = net.gh(f'/repos/{full}/readme', ref=cs[0]['sha'])
        else:
            d = net.gh(f'/repos/{full}/readme')
        import base64
        return base64.b64decode(d.get('content', '')).decode('utf-8', 'replace')[:20000]
    except Exception:
        return ''


def forks_before(net, full, until, cap=300):
    n = 0
    try:
        for page in (1, 2, 3):
            fs = net.gh(f'/repos/{full}/forks', sort='oldest', per_page=100, page=page)
            n += sum(1 for f in fs if _pd(f['created_at']) and _pd(f['created_at']) <= until)
            if len(fs) < 100 or n >= cap:
                break
    except Exception:
        pass
    return n


def copies_before(net, name, until):
    """Same-name repos made by other people in the 7 days before `until` - people grabbing the tool."""
    try:
        d = net.gh('/search/repositories', search=True,
                   q=f'{name} in:name created:{_iso(until - dt.timedelta(days=7))}..{_iso(until)}', per_page=100)
        return len({r['owner']['login'] for r in d.get('items', [])})
    except Exception:
        return 0


def github_commits(net, start, end):
    out = []
    for q in ['"memory working"', 'unlocked GPU', 'unlock VRAM', 'unlock HBM', '"MiB" unlock', 'vbios unlock', '解锁 显存',
              'V100 32GB', 'HBM 32GB unlock']:
        try:
            d = net.gh('/search/commits', search=True, q=f'{q} committer-date:{_iso(start)}..{_iso(end)}', per_page=50)
        except Exception as e:
            net.log(f'  radar: commit search failed ("{q}"): {type(e).__name__}')
            continue
        for c in d.get('items', []):
            repo = c['repository']
            msg = c['commit']['message'].split('\n')[0]
            blob = f'{repo["full_name"].replace("-", " ")} {repo.get("description") or ""} {msg}'
            h = hw_of(blob)
            if h and not NOISE.search(blob) and (MOD.search(blob) or jump_of(blob) or hbm_check(blob)):
                out.append({'repo': repo['full_name'], 'msg': msg, 'url': c['html_url'], 'hw': h,
                            'when': c['commit']['committer']['date'], 'owner': repo['owner']['login'], 'blob': blob,
                            'pop': (repo.get('forks_count') or 0) + (repo.get('stargazers_count') or 0)})
    return out


HN_Q = ['unlock gpu', 'unlocked vram', 'unlock memory gpu', 'vram mod', 'memory mod gpu', 'vbios', 'mining gpu', 'mining card',
        'hbm2', 'cmp 170hx', 'unlocker', 'p2p unlock', 'locked vram', 'gpu hack memory',
        'v100 32gb', 'v100 unlock', 'v100 16gb', 'p100 unlock', 'hbm unlock', 'unlock hbm', 'mi50 32gb', 'mi50 unlock',
        'radeon vii unlock', 'titan v unlock', '16gb to 32gb', 'hbm2 mod']


def hn(net, start, end):
    out, seen = [], set()
    for q in HN_Q:
        url = 'https://hn.algolia.com/api/v1/search_by_date?' + urllib.parse.urlencode(
            {'query': q, 'tags': '(story,comment)', 'hitsPerPage': 50,
             'numericFilters': f'created_at_i>{int(start.timestamp())},created_at_i<{int(end.timestamp())}'})
        try:
            hits = json.loads(net.get(url))['hits']
        except Exception:
            continue
        for h in hits:
            if h['objectID'] in seen:
                continue
            seen.add(h['objectID'])
            text = re.sub(r'<[^>]+>', ' ', h.get('title') or h.get('comment_text') or '')
            import html as _h
            text = _h.unescape(text)
            hw = hw_of(text)
            if hw and (MOD.search(text) or jump_of(text) or hbm_check(text)) and not NOISE.search(text):
                out.append({'text': text[:400], 'story': bool(h.get('title')), 'points': h.get('points') or 0,
                            'url': f'https://news.ycombinator.com/item?id={h["objectID"]}', 'hw': hw,
                            'when': h['created_at'], 'owner': h.get('author') or 'hn'})
        time.sleep(0.3)
    return out


def news(net):
    """Google News, English + Chinese (live runs only: it cannot be bounded to a past date)."""
    out = []
    feeds = [('en', 'GPU OR VRAM OR HBM unlock OR unlocked OR "memory mod" OR "vram mod" when:2d', 'en-US', 'US', 'US:en'),
             ('zh', '解锁 显存 OR 矿卡 OR 魔改 显存 when:2d', 'zh-CN', 'CN', 'CN:zh-Hans'),
             ('en', 'V100 OR P100 OR MI50 OR HBM OR HBM2 unlock OR unlocked OR "16GB to 32GB" when:2d', 'en-US', 'US', 'US:en'),
             ('zh', 'V100 解锁 OR HBM 解锁 OR 显存 32G 解锁 OR MI50 解锁 when:2d', 'zh-CN', 'CN', 'CN:zh-Hans')]
    import xml.etree.ElementTree as ET
    for lang, q, hl, gl, ceid in feeds:
        try:
            raw = net.get('https://news.google.com/rss/search?' + urllib.parse.urlencode({'q': q, 'hl': hl, 'gl': gl, 'ceid': ceid}))
            for it in ET.fromstring(raw).findall('.//item'):
                title = it.findtext('title') or ''
                m = re.match(r'(.*) - ([^-]{2,60})$', title.strip())
                t, src = (m.group(1), m.group(2)) if m else (title, 'News')
                hw = hw_of(t)
                if hw and (MOD.search(t) or jump_of(t) or hbm_check(t)) and not NOISE.search(t):
                    out.append({'text': t, 'url': it.findtext('link'), 'hw': hw, 'when': it.findtext('pubDate'),
                                'owner': src, 'lang': lang})
        except Exception as e:
            net.log(f'  radar: news {lang} failed: {type(e).__name__}')
    return out


# ---------------------------------------------------------------- where mods surface first (2026-12-12 survey)
# CMP 170HX: GitHub -> Discord -> HN (2-3 pts) -> Chinese community -> news (3 weeks) -> Level1Techs (4 weeks).
# 2080 Ti 22GB / 3070 16GB / 4090 48GB: a modder's YouTube video (VIK-on) and the Chinese market (AutoDL, Xianyu, X posts),
# press months later. V100 SXM2->PCIe adapters: Chinese hobbyist hardware sold on Xianyu. Readable here, honestly:
# forum and channel feeds below, 4chan /lmg/ (public JSON API), TechPowerUp's VGA BIOS database (a modded card's BIOS
# with a never-sold memory size). Refused / not readable: Chiphell (567), Bilibili (412), Gitee, Xianyu, Discord, X, Reddit.
FORUM_FEEDS = [
    ('ServeTheHome forums', 'https://forums.servethehome.com/index.php?forums/-/index.rss'),
    ('Overclock.net', 'https://www.overclock.net/forums/-/index.rss'),
    ('EEVblog forum', 'https://www.eevblog.com/forum/index.php?action=.xml;type=rss'),
    ('V2EX 硬件', 'https://www.v2ex.com/feed/hardware.xml'),
    ('V2EX tech', 'https://www.v2ex.com/feed/tab/tech.xml'),
    ('Lemmy LocalLLaMA', 'https://sh.itjust.works/feeds/c/localllama.xml'),
    ('YouTube: Level1Techs', 'https://www.youtube.com/feeds/videos.xml?channel_id=UC4w1YQAJMWOz4qtxinq55LQ'),
    ('YouTube: ServeTheHome', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCv6J_jJa8GJqFwQNgNrMuww'),
    ('YouTube: Digital Spaceport', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCiaQzXI5528Il6r2NNkrkJA'),
    ('YouTube: Alex Ziskind', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCajiMK_CY9icRhLepS8_3ug'),
    ('YouTube: Hardware Haven', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCgdTVe88YVSrOZ9qKumhULQ'),
    ('YouTube: Jeff Geerling', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCR-DXc1voovS8nhAvccRZhg'),
]


def _feed(raw, label):
    import xml.etree.ElementTree as ET
    import html as _h
    A, M = '{http://www.w3.org/2005/Atom}', '{http://search.yahoo.com/mrss/}'
    root, out = ET.fromstring(raw), []
    for e in root.findall(A + 'entry') or root.findall('.//item'):
        if e.tag == A + 'entry':
            link = next((l.get('href') for l in e.findall(A + 'link') if l.get('rel') in (None, 'alternate')), '')
            body = e.findtext(A + 'content') or e.findtext(A + 'summary') or e.findtext(f'{M}group/{M}description') or ''
            when = e.findtext(A + 'published') or e.findtext(A + 'updated')
            title = e.findtext(A + 'title') or ''
        else:
            link, title = (e.findtext('link') or '').strip(), e.findtext('title') or ''
            body, when = e.findtext('description') or '', e.findtext('pubDate')
        body = re.sub(r'\s+', ' ', _h.unescape(re.sub(r'<[^>]+>', ' ', body)))
        out.append({'title': _h.unescape(title).strip(), 'text': body[:2000], 'url': link, 'source': label, 'when': when})
    return out


def _when(w):
    import email.utils
    if not w:
        return None
    try:
        d = email.utils.parsedate_to_datetime(w)
    except Exception:
        d = _pd(str(w))
    if d and not d.tzinfo:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d


def forums(net, start):
    out = []
    for label, url in FORUM_FEEDS:
        # YouTube's channel feeds now and then answer 404/5xx for channels that exist (seen 2026-12-11/12:
        # one night all six failed, the next only Hardware Haven; minutes later all answered 200). Retry those.
        tries = 3 if 'youtube.com/feeds' in url else 1
        for attempt in range(tries):
            try:
                for x in _feed(net.get(url), label):
                    d = _when(x['when'])
                    if d is None or d >= start:
                        out.append(x)
                break
            except Exception as e:
                code = getattr(e, 'code', None)
                if attempt + 1 < tries and (code is None or code == 404 or code >= 500):
                    time.sleep((8, 30)[attempt])
                    continue
                why = f'HTTP {code}' if code else type(e).__name__
                net.log(f'  radar: {label} failed: {why}' + (f' after {tries} tries' if tries > 1 else ''))
                break
    return out


def lmg(net, start, end):
    """4chan /g/ 'Local Models General' (public JSON API, 1 request/s). Only posts that pass the hardware-mod or HBM
    rules are kept, and only the matching phrase is shown on the page - never whole posts."""
    import html as _h
    out = []
    try:
        cat = json.loads(net.get('https://a.4cdn.org/g/catalog.json'))
    except Exception as e:
        net.log(f'  radar: 4chan catalog failed: {type(e).__name__}')
        return out
    threads = [t['no'] for pg in cat for t in pg['threads'] if '/lmg/' in (t.get('sub') or '') + (t.get('com') or '')[:200]]
    for no in threads[:2]:
        time.sleep(1.1)
        try:
            posts = json.loads(net.get(f'https://a.4cdn.org/g/thread/{no}.json'))['posts']
        except Exception:
            continue
        for p in posts:
            d = dt.datetime.fromtimestamp(p['time'], dt.timezone.utc)
            if not (start <= d <= end):
                continue
            text = re.sub(r'\s+', ' ', _h.unescape(re.sub(r'<br\s*/?>', ' ', re.sub(r'<(?!br)[^>]+>', '', p.get('com') or ''))))
            hw = hw_of(text)
            if not hw or NOISE.search(text):
                continue
            hb = hbm_check(text)
            if not hb and not (MOD.search(text) and (SUCCESS.search(text) or jump_of(text))):
                continue
            m = HBM_TALK.search(text) or MOD.search(text)
            a = max(0, m.start() - 70)
            snippet = ('…' if a else '') + text[a:m.end() + 70].strip() + '…'
            out.append({'title': snippet[:170], 'text': text[:800], 'source': '4chan /lmg/',
                        'url': f'https://boards.4chan.org/g/thread/{no}#p{p["no"]}', 'when': d.isoformat()})
    return out


def tpu_bios(net, data_dir, save=True):
    """TechPowerUp VGA BIOS database, newest uploads. A BIOS whose memory size is the FIRST of its size for that card
    in the database (RTX 2080 Ti 22 GB, RTX 4090 48 GB...) means someone dumped a modded card. First run = baseline."""
    import html as _h
    f = os.path.join(data_dir, 'tpu-bios-seen.json')
    seen = set(json.load(open(f))) if os.path.exists(f) else None
    try:
        page = net.get('https://www.techpowerup.com/vgabios/?latest').decode('utf-8', 'replace')
    except Exception as e:
        net.log(f'  radar: TPU BIOS database failed: {type(e).__name__}')
        return []

    def rows(html_):
        out = []
        for r in re.findall(r'<tr[^>]*>(.*?)</tr>', html_, re.S):
            cells = [re.sub(r'\s+', ' ', _h.unescape(re.sub('<[^>]+>', '', c))).strip() for c in re.findall(r'<td[^>]*>(.*?)</td>', r, re.S)]
            link = re.search(r'href="(/vgabios/(\d+)/[^".]+)"', r)
            m = re.match(r'(.*?)\s(\d{1,3})\s?GB\b', cells[1]) if len(cells) > 1 else None
            if link and m:
                out.append({'id': link.group(2), 'url': 'https://www.techpowerup.com' + link.group(1), 'brand': cells[0],
                            'model': m.group(1).strip(), 'gb': int(m.group(2)), 'mem': next((c for c in cells if re.match(r'(G?DDR|HBM)', c)), '')})
        return out
    latest = rows(page)
    found = []
    if seen is not None:
        for r in [r for r in latest if r['id'] not in seen][:8]:
            try:
                time.sleep(1)
                others = rows(net.get('https://www.techpowerup.com/vgabios/?' + urllib.parse.urlencode({'model': r['model']})).decode('utf-8', 'replace'))
            except Exception:
                continue
            same = [o for o in others if o['model'] == r['model']]
            sizes = {o['gb'] for o in same}
            if same and sum(1 for o in same if o['gb'] == r['gb']) <= 1 and len(sizes) > 1 and r['gb'] > max(sizes - {r['gb']}):
                usual = sorted(sizes - {r['gb']})
                found.append({'title': f'TechPowerUp BIOS database: first {r["model"]} {r["gb"]} GB BIOS ({r["brand"]}, {r["mem"]}) - '
                                       f'this card is otherwise {"/".join(map(str, usual))} GB',
                              'url': r['url'], 'model': r['model'], 'gb': r['gb'], 'usual': usual})
    if save:
        json.dump(sorted((seen or set()) | {r['id'] for r in latest})[-5000:], open(f, 'w'))
    return found


# ---------------------------------------------------------------- ladder
LADDER = {1: 'research / "may be"', 2: 'claimed working', 3: 'independently confirmed', 4: 'in the press'}


def assess(net, start, end, replay=False, extra=(), data_dir=None, save=True):
    """-> list of radar items (one per hardware family + main project), strongest first.
    extra = ai-daily's own forum/news/blog items of the night (title, text, url, source, when)."""
    repos = github_repos(net, start, end, replay)
    commits = github_commits(net, start, end)
    hns = hn(net, start, end)
    nws = [] if replay else news(net)
    if not replay:
        extra = list(extra) + forums(net, start) + lmg(net, start, end)
    bios = [] if replay or not data_dir else tpu_bios(net, data_dir, save)
    items = {}

    def bucket(hwkey):
        return items.setdefault(hwkey, {'hw': None, 'signals': [], 'actors': set(), 'jump': None, 'success': False,
                                        'tentative': False, 'press': False, 'jumps': [], 'forks': 0, 'copies': 0, 'cheap': False,
                                        'hbm': None})

    def mark_hbm(b, text):
        hb = hbm_check(text)
        if hb:
            this = {'card': hb['card'], 'stock': list(hb['stock'])}
            short = hb['card'].split(' / ')[0].replace('NVIDIA ', '').replace('AMD ', '')
            if not b['hbm'] or (short.lower() in (b['hw'] or '').lower() and short.lower() not in b['hbm']['card'].lower()):
                b['hbm'] = this                         # the card this radar item is about wins over one merely mentioned
            if hb['firm']:
                b['success'] = True
        return hb

    # repos: read README (at that moment for replays), count forks and same-name copies up to `end`
    ranked = sorted(repos.values(), key=lambda x: -(x['repo'].get('forks_count', 0) + x['repo'].get('stargazers_count', 0)))
    for x in ranked[:8]:
        r, (key, name, cheap) = x['repo'], x['hw']
        readme = readme_at(net, r['full_name'], end, replay)
        blob = x['blob'] + ' ' + readme[:6000]
        b = bucket(key)
        b['hw'], b['cheap'] = name, cheap
        b['actors'].add(r['owner']['login'])
        j = jump_of(blob)
        b['jumps'].append((j, bool(TENTATIVE.search(x['blob']))))
        ok = bool(SUCCESS.search(x['blob'])) or bool(j and re.search(r'unlock\w*|now|shows|exposes|restor', blob, re.I))
        b['success'] |= ok
        b['tentative'] |= bool(TENTATIVE.search(x['blob']))
        f = forks_before(net, r['full_name'], end) if r.get('forks_count') else 0
        c = copies_before(net, r['name'], end)
        b['forks'] = max(b['forks'], f)
        b['copies'] = max(b['copies'], c)
        mark_hbm(b, x['blob'] + ' ' + readme[:3000])
        b['signals'].append({'kind': 'GitHub repo', 'title': f'{r["full_name"]}: {(r.get("description") or "")[:120]}',
                             'url': r['html_url'], 'when': r['created_at'],
                             'note': f'{f} forks, {c} same-name copies' + (f', {j[0]:g} GB → {j[1]:g} GB' if j and j[0] else f', → {j[1]:g} GB' if j else '')})
    for c in commits:
        key, name, cheap = c['hw']
        b = bucket(key)
        b['hw'], b['cheap'] = b['hw'] or name, cheap
        b['actors'].add(c['owner'])
        s = bool(SUCCESS.search(c['msg']))
        b['success'] |= s
        mark_hbm(b, c['blob'])
        b['signals'].append({'kind': 'commit', 'title': f'{c["repo"]}: "{c["msg"][:100]}"', 'url': c['url'], 'when': c['when'],
                             'note': 'success commit' if s else '', 'pop': c.get('pop', 0)})
    for h in hns:
        key, name, cheap = h['hw']
        b = bucket(key)
        b['hw'], b['cheap'] = b['hw'] or name, cheap
        b['actors'].add('hn:' + h['owner'])
        j = jump_of(h['text'])
        b['jumps'].append((j, bool(TENTATIVE.search(h['text']))))
        b['success'] |= bool(SUCCESS.search(h['text']) or (j and not TENTATIVE.search(h['text'])))
        b['tentative'] |= bool(TENTATIVE.search(h['text']))
        mark_hbm(b, h['text'])
        b['signals'].append({'kind': 'HN story' if h['story'] else 'HN comment', 'title': h['text'][:160], 'url': h['url'],
                             'when': h['when'], 'note': f'{h["points"]} pts' if h['story'] else ''})
    for n in nws:
        key, name, cheap = n['hw']
        b = bucket(key)
        b['hw'], b['cheap'] = b['hw'] or name, cheap
        b['actors'].add('news:' + n['owner'])
        j = jump_of(n['text'])
        b['jumps'].append((j, bool(TENTATIVE.search(n['text']))))
        if SUCCESS.search(n['text']) or j or re.search(r'unlock(s|ed)\b|解锁', n['text'], re.I):
            b['press'] = True
            b['success'] = True
        mark_hbm(b, n['text'])
        b['signals'].append({'kind': 'news' + (' (中文)' if n['lang'] == 'zh' else ''), 'title': n['text'][:160],
                             'url': n['url'], 'when': n['when'], 'note': n['owner']})
    for x in extra:                                     # forums, blogs and news ai-daily already read tonight
        text = f'{x.get("title", "")} {x.get("text", "")[:1500]}'
        hw = hw_of(text)
        if not hw or NOISE.search(x.get('title', '')):
            continue
        hb = hbm_check(text)
        if not hb and not ((MOD.search(x.get('title', '')) or jump_of(x.get('title', ''))) and SUCCESS.search(text)):
            continue                                     # outside HBM talk, only a title-level mod that says it works
        key, name, cheap = hw
        b = bucket(key)
        b['hw'], b['cheap'] = b['hw'] or name, cheap
        b['actors'].add('feed:' + x.get('source', ''))
        j = jump_of(text)
        b['jumps'].append((j, bool(TENTATIVE.search(text))))
        mark_hbm(b, text)
        b['success'] |= bool(SUCCESS.search(text) and not TENTATIVE.search(text))
        b['signals'].append({'kind': x.get('source', 'feed'), 'title': x.get('title', '')[:160], 'url': x.get('url', ''),
                             'when': str(x.get('when') or ''), 'note': 'HBM memory talk' if hb else ''})
    for bb in bios:                                     # a never-before-seen memory size in the BIOS database
        hw = hw_of(bb['model']) or ('gpu-generic', 'GPU', False)
        b = bucket(hw[0])
        b['hw'], b['cheap'] = b['hw'] or hw[1], hw[2]
        b['actors'].add('TechPowerUp BIOS database')
        b['jumps'].append(((bb['usual'][-1], float(bb['gb'])) if bb['usual'] and bb['gb'] > bb['usual'][-1] else (None, float(bb['gb'])), False))
        b['success'] = True
        mark_hbm(b, bb['title'])
        b['signals'].append({'kind': 'BIOS database', 'title': bb['title'], 'url': bb['url'], 'when': '', 'note': 'new memory size'})
    for fam in [k for k in list(items) if ':' not in k]:       # 'a CMP card' + exactly one CMP model seen -> same story
        kids = [k for k in items if k.startswith(fam + ':')]
        if len(kids) == 1:
            kid, b0 = items[kids[0]], items.pop(fam)
            for f in ('signals', 'jumps'):
                kid[f] += b0[f]
            kid['actors'] |= b0['actors']
            for f in ('success', 'tentative', 'press', 'cheap', 'hbm'):
                kid[f] = kid[f] or b0[f]
            kid['forks'], kid['copies'] = max(kid['forks'], b0['forks']), max(kid['copies'], b0['copies'])
    rank = {'success commit': 0}
    order = {'HN story': 1, 'BIOS database': 1, 'news': 2, 'news (中文)': 2, '4chan /lmg/': 2, 'GitHub repo': 3, 'HN comment': 4, 'commit': 5}
    out = []
    for key, b in items.items():
        firm = [j for j, maybe in b['jumps'] if j and not maybe]
        b['jump'] = min(firm, key=lambda j: j[1]) if firm else next((j for j, _ in b['jumps'] if j), None)   # a 'may be' size only if nothing firmer
        b.pop('jumps')
        b['signals'].sort(key=lambda s: (rank.get(s['note'], order.get(s['kind'], 6)), -s.get('pop', 0), str(s['when'])))
        groups_ = {}
        for sg in b['signals']:                         # the same commit in 5 copies = one line, from the original repo
            groups_.setdefault(re.sub(r'^[^:]+: ', '', sg['title']), []).append(sg)
        uniq = []
        for k, sgs in groups_.items():
            if len(sgs) > 1 and sgs[0]['kind'] == 'commit':
                def made(sg):
                    try:
                        return net.gh('/repos/' + sg['title'].split(':')[0])['created_at']
                    except Exception:
                        return '9999'
                sgs = sorted(sgs[:6], key=made)
                sgs[0] = dict(sgs[0], note=(sgs[0]['note'] + ', ' if sgs[0]['note'] else '') + f'also in {len(sgs) - 1} copies')
            uniq.append(sgs[0])
        uniq.sort(key=lambda s: (rank.get(s['note'].split(',')[0], order.get(s['kind'], 6)), str(s['when'])))
        b['signals'] = uniq
        if key == 'gpu-generic' and not b['jump'] and not b['hbm']:
            continue                                     # 'a GPU' with no named hardware and no jump: too vague
        indep = len(b['actors'])
        if b['press']:
            stage = 4
        elif b['success'] and (indep >= 3 or b['forks'] >= 10 or b['copies'] >= 3):
            stage = 3
        elif b['success']:
            stage = 2
        else:
            stage = 1
        prio = stage * 10 + (40 if b['hbm'] else 0) + (6 if b['cheap'] else 0) + (8 if b['jump'] else 0) + min(10, b['forks'] / 5 + b['copies'] + indep)
        out.append(dict(b, key=key, stage=stage, label=LADDER[stage], prio=prio, actors=sorted(b['actors'])))
    return sorted(out, key=lambda x: -x['prio'])


# ---------------------------------------------------------------- state, page box, pop-up
def track(items, data_dir, now, save=True):
    """Remember each hardware's first sighting and daily progress for 14 days. Returns (items with history,
    keys that reached 'claimed working' or higher for the first time)."""
    f = os.path.join(data_dir, 'radar.json')
    st = json.load(open(f)) if os.path.exists(f) else {}
    now = now.astimezone()                             # the page's dates are local
    today, fresh = _day(now), []
    for it in items:
        s = st.setdefault(it['key'], {'first_seen': today, 'hw': it['hw'], 'max_stage': 0, 'days': {}})
        if (it['stage'] >= 2 and s['max_stage'] < 2) or (it.get('hbm') and not s.get('hbm_alerted')):
            fresh.append(it['key'])
            if it.get('hbm'):
                s['hbm_alerted'] = today
        s['max_stage'] = max(s['max_stage'], it['stage'])
        s['days'][today] = {'stage': it['stage'], 'forks': it['forks'], 'copies': it['copies'], 'actors': len(it['actors']),
                            'signals': len(it['signals'])}
        it['first_seen'], it['history'] = s['first_seen'], s['days']
    cutoff = _day(now - dt.timedelta(days=TRACK_DAYS))
    st = {k: v for k, v in st.items() if max(v['days']) >= cutoff}
    if save:
        json.dump(st, open(f, 'w'), indent=1)
    return items, fresh


def html_box(items, esc, ebay_link):
    show = [i for i in items if i['stage'] >= 2 or i.get('hbm')]
    watch = [i for i in items if i['stage'] == 1 and not i.get('hbm')][:4]
    if not show and not watch:
        return ('<section class="radar"><h2>Hardware-mod radar<small>unlocks, VRAM mods, firmware tricks - checked every night'
                '</small></h2><p class="muted">Nothing new in the last 48 hours.</p></section>')
    out = ['<section class="radar"><h2>Hardware-mod radar<small>unlocks, VRAM mods, firmware tricks - shown from the first '
           'credible sign, before the press</small></h2>']
    for i in show:
        jump = (f' · <b>{i["jump"][0]:g} GB → {i["jump"][1]:g} GB</b>' if i['jump'] and i['jump'][0] else
                f' · <b>→ {i["jump"][1]:g} GB</b>' if i['jump'] else '')
        days = sorted(i.get('history', {}))
        age = f' · first seen {esc(i.get("first_seen", ""))}' + (f' (day {len(days)})' if len(days) > 1 else '')
        trail = ''
        if len(days) > 1:
            trail = ' · ' + ' → '.join(f'{d[5:]}: {i["history"][d]["forks"]} forks' for d in days[-4:])
        sig = ''.join(f'<li><span class="muted">{esc(s["kind"])}</span> <a href="{esc(s["url"])}">{esc(s["title"])}</a>'
                      f'{" <span class=muted>(" + esc(s["note"]) + ")</span>" if s["note"] else ""}</li>' for s in i['signals'][:6])
        hb = i.get('hbm')
        hbm_chip = (f'<span class="chip hbm">HBM memory unlock · stock {"/".join(str(x) for x in hb["stock"])} GB</span> '
                    if hb else '')
        out.append(f'<div class="item radar-{i["stage"]}">{hbm_chip}<span class="chip multi">{esc(i["label"])}</span> '
                   f'<b>{esc(i["hw"])}</b>{jump}{" · cheap used hardware" if i["cheap"] else ""}'
                   f'<div class="m">{len(i["actors"])} independent sources · {i["forks"]} forks · {i["copies"]} copies{age}{trail}'
                   f' · <a href="{esc(ebay_link(i["hw"]))}">eBay sold</a></div><ul class="eng">{sig}</ul></div>')
    if watch:
        out.append('<p class="muted">Watching (research, nothing working yet): ' + ' · '.join(
            f'<a href="{esc(w["signals"][0]["url"])}">{esc(w["hw"])}</a>' for w in watch if w['signals']) + '</p>')
    out.append('</section>')
    return ''.join(out)


def popup(items, fresh):
    import shutil
    if not fresh or not shutil.which('notify-send'):
        return
    for i in items:
        if i['key'] in fresh:
            jump = (f' {i["jump"][0]:g}→{i["jump"][1]:g} GB' if i['jump'] and i['jump'][0] else
                    f' →{i["jump"][1]:g} GB' if i['jump'] else '')
            kind = 'HBM memory unlock' if i.get('hbm') else 'Hardware mod'
            subprocess.run(['notify-send', '-a', 'AI-Daily', '-u', 'critical', '-i', 'dialog-information',
                            f'{kind}: {i["hw"]}{jump}', f'{i["label"]} - {i["signals"][0]["title"][:150]}\n'
                            'See timodonnell.info/ai-daily'], check=False)


def replay(at, log=print, hours=48):
    """Run the GitHub + HN part as if it were `at` (UTC). Nothing is saved."""
    net = Net(log)
    end = at
    return assess(net, end - dt.timedelta(hours=hours), end, replay=True), net.calls
