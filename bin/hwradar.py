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
    ('tesla-old', 'Tesla V100 / P100 / P40 / M40 / K80', r'\b(tesla )?(v100|p100|p40|m40|k80|p4|t4)\b(?![a-z0-9])', True),
    ('sxm', 'SXM modules / adapters', r'\bsxm[2-5]?\b', True),
    ('instinct', 'AMD Instinct MI-series', r'\bmi(25|50|60|100|210|250)x?\b|\binstinct\b', True),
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
TENTATIVE = re.compile(r'\b(may|might|could|possibl\w*|potential\w*|attempt\w*|wip|research|investigat\w*|explor\w*|'
                       r'scaffold|probe|untested|theor\w*|rumou?r\w*|plan(ned)?|idea)\b|可能|尝试', re.I)
NOISE = re.compile(r'bootloader|android|iphone|xiaomi|samsung galaxy|game|dota|palworld|music|kugou|netease|spotify|'
                   r'netflix|premium|vip|crack(ed)? (game|app)|minecraft|f1 live|apk|cheat|license key|activation', re.I)
JUMP = re.compile(r'(\d{1,3}(?:\.\d)?)\s?(?:GB|GiB|G)\b[^\d\n]{1,25}?(?:→|->|=>|\bto\b|\binto\b|变成|成)\s?(\d{1,3}(?:\.\d)?)\s?(?:GB|GiB|G)\b', re.I)
SIZE = re.compile(r'(?:unlock\w*|restor\w*|expos\w*|full|解锁)\b.{0,60}?\b(\d{2,3}) ?(?:GB|GiB|G)\b', re.I)
MIB = re.compile(r'\b(\d{4,6})\s?MiB\b[^\n]{1,40}?\b(\d{4,6})\s?MiB\b')


MODEL_RX = re.compile(r'\bcmp[ -]?(\d{2,3}) ?hx\b|\bcmp ?(\d{2,3}-\d{3})\b|\b(v100|p100|p40|m40|k80|a100|a800|mi\d{2,3}x?|v620|'
                      r'w\d{4}|rtx ?\d{4}(?: ?ti| ?super)?|rx ?\d{4}(?: ?xtx?)?|7900 ?xtx|arc (?:pro )?[ab]\d{2,3}|b(?:50|60|65|70|580)|'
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
            label = f'{BRAND.get(key, "")} {model}'.strip()
            return f'{key}:{re.sub(r"[^a-z0-9]", "", model.lower())}', label, cheap
        return key, name, cheap
    return None


def jump_of(text):
    """'8 GB -> 64 GB' style capacity jump (ratio >= 1.5) -> (small, big) or None."""
    for a, b in JUMP.findall(text or ''):
        a, b = float(a), float(b)
        if b >= 1.5 * a and 2 <= a <= 512 and b <= 1024:
            return a, b
    for a, b in MIB.findall(text or ''):
        a, b = int(a), int(b)
        if b >= 1.5 * a and a >= 2048:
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
                '"mining gpu" OR "mining card" OR 矿卡 OR 显存 OR 解锁']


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
    for q in ['"memory working"', 'unlocked GPU', 'unlock VRAM', 'unlock HBM', '"MiB" unlock', 'vbios unlock', '解锁 显存']:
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
            if h and not NOISE.search(blob) and (MOD.search(blob) or jump_of(blob)):
                out.append({'repo': repo['full_name'], 'msg': msg, 'url': c['html_url'], 'hw': h,
                            'when': c['commit']['committer']['date'], 'owner': repo['owner']['login'], 'blob': blob,
                            'pop': (repo.get('forks_count') or 0) + (repo.get('stargazers_count') or 0)})
    return out


HN_Q = ['unlock gpu', 'unlocked vram', 'unlock memory gpu', 'vram mod', 'memory mod gpu', 'vbios', 'mining gpu', 'mining card',
        'hbm2', 'cmp 170hx', 'unlocker', 'p2p unlock', 'locked vram', 'gpu hack memory']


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
            if hw and (MOD.search(text) or jump_of(text)) and not NOISE.search(text):
                out.append({'text': text[:400], 'story': bool(h.get('title')), 'points': h.get('points') or 0,
                            'url': f'https://news.ycombinator.com/item?id={h["objectID"]}', 'hw': hw,
                            'when': h['created_at'], 'owner': h.get('author') or 'hn'})
        time.sleep(0.3)
    return out


def news(net):
    """Google News, English + Chinese (live runs only: it cannot be bounded to a past date)."""
    out = []
    feeds = [('en', 'GPU OR VRAM OR HBM unlock OR unlocked OR "memory mod" OR "vram mod" when:2d', 'en-US', 'US', 'US:en'),
             ('zh', '解锁 显存 OR 矿卡 OR 魔改 显存 when:2d', 'zh-CN', 'CN', 'CN:zh-Hans')]
    import xml.etree.ElementTree as ET
    for lang, q, hl, gl, ceid in feeds:
        try:
            raw = net.get('https://news.google.com/rss/search?' + urllib.parse.urlencode({'q': q, 'hl': hl, 'gl': gl, 'ceid': ceid}))
            for it in ET.fromstring(raw).findall('.//item'):
                title = it.findtext('title') or ''
                m = re.match(r'(.*) - ([^-]{2,60})$', title.strip())
                t, src = (m.group(1), m.group(2)) if m else (title, 'News')
                hw = hw_of(t)
                if hw and (MOD.search(t) or jump_of(t)) and not NOISE.search(t):
                    out.append({'text': t, 'url': it.findtext('link'), 'hw': hw, 'when': it.findtext('pubDate'),
                                'owner': src, 'lang': lang})
        except Exception as e:
            net.log(f'  radar: news {lang} failed: {type(e).__name__}')
    return out


# ---------------------------------------------------------------- ladder
LADDER = {1: 'research / "may be"', 2: 'claimed working', 3: 'independently confirmed', 4: 'in the press'}


def assess(net, start, end, replay=False):
    """-> list of radar items (one per hardware family + main project), strongest first."""
    repos = github_repos(net, start, end, replay)
    commits = github_commits(net, start, end)
    hns = hn(net, start, end)
    nws = [] if replay else news(net)
    items = {}

    def bucket(hwkey):
        return items.setdefault(hwkey, {'hw': None, 'signals': [], 'actors': set(), 'jump': None, 'success': False,
                                        'tentative': False, 'press': False, 'jumps': [], 'forks': 0, 'copies': 0, 'cheap': False})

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
        b['signals'].append({'kind': 'news' + (' (中文)' if n['lang'] == 'zh' else ''), 'title': n['text'][:160],
                             'url': n['url'], 'when': n['when'], 'note': n['owner']})
    for fam in [k for k in list(items) if ':' not in k]:       # 'a CMP card' + exactly one CMP model seen -> same story
        kids = [k for k in items if k.startswith(fam + ':')]
        if len(kids) == 1:
            kid, b0 = items[kids[0]], items.pop(fam)
            for f in ('signals', 'jumps'):
                kid[f] += b0[f]
            kid['actors'] |= b0['actors']
            for f in ('success', 'tentative', 'press', 'cheap'):
                kid[f] = kid[f] or b0[f]
            kid['forks'], kid['copies'] = max(kid['forks'], b0['forks']), max(kid['copies'], b0['copies'])
    rank = {'success commit': 0}
    order = {'HN story': 1, 'news': 2, 'news (中文)': 2, 'GitHub repo': 3, 'HN comment': 4, 'commit': 5}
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
        if key == 'gpu-generic' and not b['jump']:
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
        prio = stage * 10 + (6 if b['cheap'] else 0) + (8 if b['jump'] else 0) + min(10, b['forks'] / 5 + b['copies'] + indep)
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
        if it['stage'] >= 2 and s['max_stage'] < 2:
            fresh.append(it['key'])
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
    show = [i for i in items if i['stage'] >= 2]
    watch = [i for i in items if i['stage'] == 1][:4]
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
        out.append(f'<div class="item radar-{i["stage"]}"><span class="chip multi">{esc(i["label"])}</span> '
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
            subprocess.run(['notify-send', '-a', 'AI-Daily', '-u', 'critical', '-i', 'dialog-information',
                            f'Hardware mod: {i["hw"]}{jump}', f'{i["label"]} - {i["signals"][0]["title"][:150]}\n'
                            'See timodonnell.info/ai-daily'], check=False)


def replay(at, log=print, hours=48):
    """Run the GitHub + HN part as if it were `at` (UTC). Nothing is saved."""
    net = Net(log)
    end = at
    return assess(net, end - dt.timedelta(hours=hours), end, replay=True), net.calls
