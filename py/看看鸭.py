import re, json, base64, random, time
try:
    import requests as _requests
except Exception:
    _requests = None
try:
    from urllib.parse import quote as _quote
except Exception:
    _quote = None


def _html_unescape(s):
    import html as _h
    return _h.unescape(s) if s else s


_CHARS = "PXhw7UT1B0a9kQDKZsjIASmOezxYG4CHo5Jyfg2b8FLpEvRr3WtVnlqMidu6cN"


def _enc(s):
    out = []
    for ch in s:
        i = _CHARS.find(ch)
        code = _CHARS[(i + 3) % 62] if i >= 0 else ch
        out.append(_CHARS[random.randrange(62)] + code + _CHARS[random.randrange(62)])
    return base64.b64encode("".join(out).encode()).decode()


def _q(v):
    if _quote is None:
        return str(v)
    return _quote(str(v), safe="")


_B64A = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def _b64(s):
    if isinstance(s, bytes):
        s = s.decode("latin1")
    s = "".join(c for c in s if c in _B64A)
    if len(s) % 4 == 1:
        s = s[:-1]
    s = s + "=" * (-len(s) % 4)
    try:
        return base64.b64decode(s)
    except Exception:
        return b""


def _resolve_url(blob):
    import hashlib
    key = hashlib.md5(b"test").hexdigest()
    try:
        data = _b64(blob)
        code = bytes(b ^ ord(key[i % len(key)]) for i, b in enumerate(data))
        s = _b64(code).decode("latin1")
        parts = s.split("/")
        a1 = json.loads(_b64(parts[0]).decode("latin1"))
        a2 = json.loads(_b64(parts[1]).decode("latin1"))
        payload = _b64("/".join(parts[2:])).decode("latin1")
        m = {c2: c1 for c1, c2 in zip(a1, a2)}
        return "".join(m.get(ch, ch) for ch in payload)
    except Exception:
        return ""


class Spider:
    CATS = [("dianying", "电影"), ("juji", "剧集"), ("zongyi", "综艺"), ("dongman", "动漫")]
    SORTS = [("time", "时间排序"), ("hits", "人气排序"), ("score", "评分排序")]
    YEARS_DY = ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011", "2010"]
    YEARS_JJ = ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011", "2010", "2009", "2008", "2006", "2005", "2004"]
    YEARS_ZY = ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011", "2010", "2009", "2008", "2007", "2006", "2005", "2004"]
    LANGS = ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"]
    LANGS_DY = ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语", "其它"]
    GENRE_DY = ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪", "犯罪", "动画", "奇幻", "武侠", "冒险", "枪战", "悬疑", "惊悚", "经典", "青春", "文艺", "微电影", "古装", "历史", "运动", "农村", "儿童", "网络电影"]
    AREA_DY = ["大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国", "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"]
    GENRE_JJ = ["古装", "战争", "青春偶像", "喜剧", "家庭", "犯罪", "动作", "奇幻", "剧情", "历史", "经典", "乡村", "情景", "商战", "网剧", "其他"]
    AREA_JJ = ["内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国", "新加坡", "其他"]
    GENRE_ZY = ["选秀", "情感", "访谈", "播报", "旅游", "音乐", "美食", "纪实", "曲艺", "生活", "游戏互动", "财经", "求职"]
    AREA_ZY = ["内地", "港台", "日韩", "欧美"]
    GENRE_DM = ["情感", "科幻", "热血", "推理", "搞笑", "冒险", "萝莉", "校园", "动作", "机战", "运动", "战争", "少年", "少女", "社会", "原创", "亲子", "益智", "励志", "其他"]
    AREA_DM = ["国产", "日本", "欧美", "其他"]
    LIMITS = {"zongyi": 12}

    def __init__(self):
        self.site = "https://www.kankanya.me"
        self.name = "看看鸭"
        self.header = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
            "Referer": self.site,
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        self.s = self.session = self.sess = _requests.Session() if _requests else None
        self._extend = {}
        self._home = None
        self._challenged = False

    def getName(self):
        return self.name

    def getDependence(self):
        return []

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        if not url:
            return False
        u = str(url).lower()
        return u.endswith((".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".avi")) or "m3u8" in u

    def destroy(self):
        pass

    def action(self, action):
        return {}

    def _u(self, u):
        if not u:
            return u
        u = u.strip()
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("http"):
            return u
        if u.startswith("/"):
            m = re.match(r"(https?://[^/]+)", self.site)
            return (m.group(1) if m else self.site) + u
        return self.site.rstrip("/") + "/" + u.lstrip("/")

    def _reset_session(self):
        if _requests is not None:
            self.s = self.session = self.sess = _requests.Session()
        self._challenged = False
        self._home = None
        return self._challenge()

    def _challenge(self):
        if self.s is None:
            return False
        for _ in range(3):
            try:
                r = self.s.get(self.site + "/", headers=self.header, timeout=12)
                t = r.text
            except Exception:
                time.sleep(2)
                continue
            if "人机验证" not in t:
                self._home = t
                self._challenged = True
                return True
            m = re.search(r'encrypt\("([^"]+)"\)', t)
            if not m:
                return False
            data = "value=" + _q(_enc(self.site + "/")) + "&token=" + _q(_enc(m.group(1)))
            try:
                h = dict(self.header)
                h["Content-Type"] = "application/x-www-form-urlencoded"
                rr = self.s.post(self.site + "/robot.php", data=data, headers=h, timeout=12)
                if rr.status_code == 200 and "ok" in rr.text:
                    self._challenged = True
                    return True
            except Exception:
                pass
            time.sleep(2)
        return False

    def _get(self, url, referer=None, _depth=0):
        h = dict(self.header)
        if referer:
            h["Referer"] = referer
        text = ""
        if self.s is not None:
            try:
                r = self.s.get(url, headers=h, timeout=12, allow_redirects=True)
                if r.status_code < 400:
                    text = r.text
            except Exception:
                text = ""
        if not text:
            try:
                import urllib.request
                req = urllib.request.Request(url, headers=h)
                with urllib.request.urlopen(req, timeout=12) as resp:
                    text = resp.read().decode("utf-8", "ignore")
            except Exception:
                text = ""
        if "人机验证" in text and _depth < 2:
            if self._challenge():
                return self._get(url, referer=referer, _depth=_depth + 1)
        return text

    def _filters(self):
        def grp(key, name, vals, is_sort=False):
            vs = [{"n": "全部", "v": ""}]
            for v in vals:
                if is_sort:
                    vs.append({"n": v[1], "v": v[0]})
                else:
                    vs.append({"n": v, "v": v})
            return {"key": key, "name": name, "value": vs}
        f = {}
        f["dianying"] = [grp("class", "剧情", self.GENRE_DY), grp("area", "地区", self.AREA_DY), grp("lang", "语言", self.LANGS_DY), grp("year", "年份", self.YEARS_DY), grp("by", "排序", self.SORTS, True)]
        f["juji"] = [grp("class", "剧情", self.GENRE_JJ), grp("area", "地区", self.AREA_JJ), grp("lang", "语言", self.LANGS), grp("year", "年份", self.YEARS_JJ), grp("by", "排序", self.SORTS, True)]
        f["zongyi"] = [grp("class", "剧情", self.GENRE_ZY), grp("area", "地区", self.AREA_ZY), grp("lang", "语言", self.LANGS), grp("year", "年份", self.YEARS_ZY), grp("by", "排序", self.SORTS, True)]
        f["dongman"] = [grp("class", "剧情", self.GENRE_DM), grp("area", "地区", self.AREA_DM), grp("lang", "语言", self.LANGS), grp("year", "年份", self.YEARS_ZY), grp("by", "排序", self.SORTS, True)]
        f["duanju"] = [grp("by", "排序", self.SORTS, True)]
        return f

    def _cards(self, html):
        out = []
        seen = set()
        for m in re.finditer(r'<a href="(/detail/[^"]+)" title="([^"]+)" class="module-poster-item module-item">', html):
            href, title = m.group(1), _html_unescape(m.group(2)).strip()
            seg = html[m.end():m.end() + 700]
            im = re.search(r'data-original="([^"]+)"', seg)
            nm = re.search(r'module-item-note">([^<]{1,20})<', seg)
            vid = re.search(r"/detail/([^/]+)\.html", href)
            vid = vid.group(1) if vid else href
            if vid in seen:
                continue
            seen.add(vid)
            out.append({"vod_id": vid, "vod_name": title, "vod_pic": self._u(im.group(1)) if im else "", "vod_remarks": nm.group(1).strip() if nm else ""})
        return out

    def _pagecount(self, html, pg, limit, n):
        pc = 0
        for m in re.finditer(r'href="([^"]+)"[^>]*>尾页</a>', html):
            segs = m.group(1).split(".html")[0].split("-")
            try:
                pc = int(segs[8])
            except Exception:
                pc = 0
            break
        if pc <= 0:
            if "下一页" not in html and "尾页" not in html:
                pc = pg
            else:
                pc = pg + 1 if n >= limit else pg
        if pc <= 0:
            pc = 1
        return pc

    def _show_url(self, tid, pg, ext):
        segs = [""] * 12
        segs[0] = tid
        segs[1] = _q(ext.get("area", "")) if ext.get("area") else ""
        segs[2] = ext.get("by", "") or ""
        segs[3] = _q(ext.get("class", "")) if ext.get("class") else ""
        segs[4] = _q(ext.get("lang", "")) if ext.get("lang") else ""
        segs[8] = str(pg)
        segs[11] = ext.get("year", "") or ""
        return self.site + "/show/" + "-".join(segs) + ".html"

    def init(self, extend=""):
        self._extend = {}
        if isinstance(extend, dict):
            self._extend = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                e = json.loads(extend)
                if isinstance(e, dict):
                    self._extend = e
            except Exception:
                pass
        host = self._extend.get("host") or self._extend.get("site")
        if host:
            host = str(host).strip()
            if "://" not in host:
                host = "https://" + host
            self.site = host.rstrip("/")
            self.header["Referer"] = self.site

    def homeContent(self, filter=None):
        if self._home is None:
            self._home = self._get(self.site + "/")
        cats = [{"type_id": t, "type_name": n} for t, n in self.CATS]
        return {"class": cats, "filters": self._filters(), "list": self._cards(self._home or "")[:36]}

    def homeVideoContent(self):
        if self._home is None:
            self._home = self._get(self.site + "/")
        return {"list": self._cards(self._home or "")[:36]}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        ext = {}
        if isinstance(extend, dict):
            ext = extend
        elif isinstance(self._extend, dict):
            ext = self._extend
        if isinstance(filter, dict):
            for k, v in filter.items():
                ext.setdefault(k, v)
        tid = str(tid)
        limit = self.LIMITS.get(tid, 40)
        url = self._show_url(tid, pg, ext)
        html = self._get(url)
        if not html:
            return {"list": [], "page": pg, "pagecount": 1, "limit": limit, "total": 0}
        lst = self._cards(html)
        pc = self._pagecount(html, pg, limit, len(lst))
        return {"list": lst, "page": pg, "pagecount": pc, "limit": limit, "total": pc * limit}

    def _detail_id(self, ids):
        vid = ids
        if isinstance(ids, (list, tuple)):
            vid = ids[0] if ids else ""
        vid = str(vid).strip()
        m = re.search(r"/detail/([^/]+)\.html", vid)
        if m:
            return m.group(1)
        return vid

    def detailContent(self, ids):
        vid = self._detail_id(ids)
        if not vid:
            return {"list": []}
        html = self._get(self.site + "/detail/" + vid + ".html")
        if not html:
            return {"list": []}
        title = ""
        tm = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
        if tm:
            title = _html_unescape(re.sub(r"<[^>]+>", "", tm.group(1))).strip()
        if not title:
            tm = re.search(r"<title>([^<]{2,80})</title>", html)
            title = _html_unescape(tm.group(1)).split("详情介绍")[0].strip() if tm else vid
        pic = ""
        pm = re.search(r'module-info-poster[\s\S]{0,600}?data-original="([^"]+)"', html)
        if pm:
            pic = self._u(pm.group(1))
        desc = ""
        dm = re.search(r'module-info-introduction-content">\s*<p>([\s\S]{0,3000}?)</p>', html)
        if dm:
            desc = _html_unescape(re.sub(r"<[^>]+>", "", dm.group(1))).strip()
        director = ""
        dm = re.search(r'导演：</span>\s*<div[^>]*>([\s\S]{0,800}?)</div>', html)
        if dm:
            director = " ".join(_html_unescape(x).strip() for x in re.findall(r'>([^<>/]{1,20})<', dm.group(1)) if x.strip())
        actor = ""
        am = re.search(r'主演：</span>\s*<div[^>]*>([\s\S]{0,20000}?)</div>', html)
        if am:
            actor = ",".join(_html_unescape(x).strip() for x in re.findall(r'<a[^>]*>([^<]{1,20})</a>', am.group(1)) if x.strip())
        year = ""
        area = ""
        ctype = ""
        tm2 = re.search(r'module-info-tag">([\s\S]{0,2000}?)</div>\s*<div class="module-mobile-play">', html)
        if tm2:
            seg = tm2.group(1)
            ym = re.search(r'title="(20\d\d|19\d\d)"', seg)
            if ym:
                year = ym.group(1)
            links = re.findall(r'<a[^>]*>([^<]{1,16})</a>', seg)
            if links:
                area = links[1] if len(links) > 1 else ""
                ctype = ",".join(links[2:]) if len(links) > 2 else ""
        tabs = re.findall(r'<div class="module-tab-item tab-item" data-dropdown-value="([^"]+)">', html)
        panels = re.split(r'<div class="module-list sort-list tab-list his-tab-list"', html)[1:]
        lines = []
        for i, panel in enumerate(panels):
            eps = []
            seen = set()
            for pm in re.finditer(r'<a[^>]+class="module-play-list-link"[^>]+href="([^"]+)"[^>]*title="([^"]*)"[^>]*>([\s\S]{0,200}?)</a>', panel):
                href, tattr, inner = pm.group(1), _html_unescape(pm.group(2)), pm.group(3)
                sm = re.search(r"<span>([^<]{1,30})</span>", inner)
                name = sm.group(1).strip() if sm else ""
                if not name:
                    name = tattr
                    if name.startswith("播放"):
                        name = name[2:]
                    if title and name.startswith(title):
                        name = name[len(title):]
                    name = name.strip()
                if not name:
                    name = "播放"
                if href in seen:
                    continue
                seen.add(href)
                eps.append("%s$%s" % (name, self._u(href)))
            if eps:
                lname = tabs[i] if i < len(tabs) else ("地址%d" % (i + 1))
                lines.append((lname, eps))
        if not lines:
            eps = []
            seen = set()
            for pm in re.finditer(r'<a[^>]+href="(/play/[^"]+)"[^>]*title="([^"]*)"', html):
                href, tattr = pm.group(1), _html_unescape(pm.group(2))
                name = tattr
                if name.startswith("播放"):
                    name = name[2:]
                if title and name.startswith(title):
                    name = name[len(title):]
                name = name.strip() or "播放"
                if href in seen:
                    continue
                seen.add(href)
                eps.append("%s$%s" % (name, self._u(href)))
            if eps:
                lines.append(("在线播放", eps))
        play_from = "$$$".join(n for n, _ in lines)
        play_url = "$$$".join("#".join(e) for _, e in lines)
        return {"list": [{"vod_id": vid, "vod_name": title, "vod_pic": pic, "vod_year": year, "vod_area": area, "type_name": ctype, "vod_director": director, "vod_actor": actor, "vod_content": desc, "vod_play_from": play_from, "vod_play_url": play_url}]}

    def _search_cards(self, html):
        out = []
        seen = set()
        for m in re.finditer(r'<div class="module-card-item module-item">([\s\S]{0,1500}?)</div>\s*<div class="module-card-item-footer">', html):
            seg = m.group(1)
            hm = re.search(r'<a href="(/detail/[^"]+)"', seg)
            tm = re.search(r'<a href="/detail/[^"]+"><strong>([^<]+)</strong></a>', seg)
            im = re.search(r'data-original="([^"]+)"', seg)
            cm = re.search(r'module-card-item-class">([^<]{1,12})<', seg)
            if not (hm and tm):
                continue
            vid = re.search(r"/detail/([^/]+)\.html", hm.group(1))
            vid = vid.group(1) if vid else hm.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            out.append({"vod_id": vid, "vod_name": _html_unescape(tm.group(1)).strip(), "vod_pic": self._u(im.group(1)) if im else "", "vod_remarks": cm.group(1).strip() if cm else ""})
        return out

    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        if pg <= 1:
            url = self.site + "/search/-------------.html?wd=" + _q(kw)
        else:
            url = self.site + "/search/" + _q(kw) + "----------" + str(pg) + "---.html"
        html = ""
        for _ in range(3):
            html = self._get(url)
            if not html:
                time.sleep(2)
                continue
            if "系统提示" in html and "module-card-item" not in html:
                self._reset_session()
                time.sleep(1)
                continue
            break
        if not html:
            return {"list": []}
        lst = self._search_cards(html)
        pc = 0
        for m in re.finditer(r'href="([^"]+)"[^>]*>尾页</a>', html):
            segs = m.group(1).split(".html")[0].split("-")
            try:
                pc = int(segs[10])
            except Exception:
                pc = 0
            break
        if pc <= 0:
            pc = pg + 1 if len(lst) >= 16 else pg
        if pc <= 0:
            pc = 1
        return {"list": lst, "page": pg, "pagecount": pc, "limit": 16, "total": pc * 16}

    def _brace_json(self, html, marker):
        i = html.find(marker)
        if i < 0:
            return ""
        j = html.find("{", i)
        if j < 0:
            return ""
        depth = 0
        k = j
        instr = None
        while k < len(html):
            c = html[k]
            if instr:
                if c == "\\":
                    k += 1
                elif c == instr:
                    instr = None
            else:
                if c in "\"'":
                    instr = c
                elif c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        return html[j:k + 1]
            k += 1
        return ""

    def _api_url(self, blob, referer):
        for _ in range(3):
            try:
                if self.s is not None:
                    h = dict(self.header)
                    h["Content-Type"] = "application/x-www-form-urlencoded"
                    h["Referer"] = referer
                    r = self.s.post(self.site + "/kkyplayer/api.php", data={"vid": blob}, headers=h, timeout=12)
                    if r.status_code == 200:
                        d = r.json().get("data") or {}
                        u = _resolve_url(str(d.get("url") or ""))
                        if u.startswith("http"):
                            return u
            except Exception:
                pass
            time.sleep(1)
        return ""

    def playerContent(self, flag, ids, vipFlags=None):
        url = ids
        if isinstance(ids, (list, tuple)):
            url = ids[0] if ids else ""
        url = str(url or "").strip()
        if not url:
            return {"parse": 0, "url": "", "header": dict(self.header)}
        if not url.startswith("http"):
            url = self._u(url)
        u = url.lower()
        if u.endswith((".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".avi")) or "m3u8" in u:
            return {"parse": 0, "url": url, "header": dict(self.header)}
        html = ""
        for _ in range(3):
            html = self._get(url, referer=self.site)
            if html and "人机验证" not in html:
                break
            time.sleep(1)
        if not html:
            return {"parse": 1, "url": url, "header": dict(self.header)}
        blob = ""
        try:
            js = self._brace_json(html, "var player_aaaa=")
            if js:
                data = json.loads(js)
                blob = str(data.get("url") or "")
                enc = str(data.get("encrypt"))
                if enc == "2" and blob:
                    try:
                        blob = base64.b64decode(blob).decode("utf-8", "ignore")
                    except Exception:
                        pass
                elif enc == "1" and blob:
                    try:
                        import urllib.parse as _up
                        blob = _up.unquote(blob)
                    except Exception:
                        pass
        except Exception:
            blob = ""
        if blob:
            final = self._api_url(blob, url)
            if final:
                return {"parse": 0, "url": final, "header": dict(self.header)}
        return {"parse": 1, "url": url, "header": dict(self.header)}

    def localProxy(self, param):
        u = param.get("url", "") if isinstance(param, dict) else ""
        if not u:
            return [403, "text/plain", b"", None]
        h = dict(self.header)
        if self.s is not None:
            try:
                r = self.s.get(u, headers=h, timeout=15)
                return [200, r.headers.get("Content-Type", "application/octet-stream"), r.content, None]
            except Exception:
                pass
        try:
            import urllib.request
            req = urllib.request.Request(u, headers=h)
            with urllib.request.urlopen(req, timeout=15) as resp:
                return [200, resp.headers.get("Content-Type", "application/octet-stream"), resp.read(), None]
        except Exception:
            return [403, "text/plain", b"", None]
