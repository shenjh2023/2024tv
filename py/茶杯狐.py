#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import re
import json
import ssl
import gzip
import zlib
import http.cookiejar
import urllib.request
import urllib.parse
from urllib.parse import quote, urlsplit

from base.spider import Spider as BaseSpider


def format_remarks(brand="蝴蝶影视", meta=""):
    clean_meta = str(meta or "").strip()
    clean_meta = re.sub(r"[\r\n\t]+", " ", clean_meta).strip()
    if clean_meta:
        return "%s | %s" % (brand, clean_meta)
    return brand


class Spider(BaseSpider):
    def __init__(self):
        super(Spider, self).__init__()
        self.siteName = "茶杯狐"
        self.siteUrl = "https://pcupfox.com"
        self.brandName = "蝴蝶影视"
        self.brandActor = "🦋 TG群: @tvshare23"
        self.brandDirector = "🦋 蝴蝶影视"
        self.lineName = "🦋 蝴蝶专线"
        self.posterRatio = 0.67
        self._ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
        self.options = {}
        self.orderValues = ["hit", "commend"]
        self.classes = [
            {"type_id": "1", "type_name": "电影"},
            {"type_id": "2", "type_name": "电视剧"},
            {"type_id": "3", "type_name": "综艺"},
            {"type_id": "4", "type_name": "动漫"},
            {"type_id": "5", "type_name": "动作片"},
            {"type_id": "6", "type_name": "爱情片"},
            {"type_id": "7", "type_name": "科幻片"},
            {"type_id": "8", "type_name": "恐怖片"},
            {"type_id": "9", "type_name": "战争片"},
            {"type_id": "10", "type_name": "喜剧片"},
            {"type_id": "11", "type_name": "纪录片"},
            {"type_id": "12", "type_name": "剧情片"},
            {"type_id": "13", "type_name": "大陆剧"},
            {"type_id": "14", "type_name": "港台剧"},
            {"type_id": "15", "type_name": "欧美剧"},
            {"type_id": "16", "type_name": "日韩剧"}
        ]
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cj),
            urllib.request.HTTPSHandler(context=self.ctx)
        )

    def init(self, extend=""):
        if isinstance(extend, dict):
            self.options = extend
        elif extend:
            text = str(extend).strip()
            if text.startswith("http"):
                self.options = {"host": text}
            else:
                try:
                    parsed = json.loads(text)
                    self.options = parsed if isinstance(parsed, dict) else {}
                except Exception:
                    self.options = {}
        host = str(self.options.get("host") or "").strip()
        if host.startswith("http"):
            self.siteUrl = host.rstrip("/")
        return True

    def getName(self):
        return self.siteName

    def isVideoFormat(self, url):
        path = urlsplit(str(url or "")).path.lower()
        return path.endswith((".m3u8", ".mpd", ".mp4", ".mkv", ".flv", ".mp3", ".m4a", ".aac"))

    def manualVideoCheck(self):
        return False

    def destroy(self):
        self.options = {}

    def _fetch(self, target_url, referer=""):
        if not target_url:
            return ""
        headers = {
            "User-Agent": self._ua,
            "Referer": referer if referer else (self.siteUrl + "/"),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive"
        }
        for attempt in range(2):
            try:
                req = urllib.request.Request(target_url, headers=headers)
                with self.opener.open(req, timeout=8) as resp:
                    raw = resp.read()
                    enc = ""
                    try:
                        enc = resp.headers.get("Content-Encoding", "") or ""
                    except Exception:
                        enc = ""
                    if raw.startswith(b"\x1f\x8b") or enc == "gzip":
                        raw = gzip.decompress(raw)
                    elif enc == "deflate":
                        try:
                            raw = zlib.decompress(raw)
                        except Exception:
                            raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                    try:
                        return raw.decode("utf-8")
                    except Exception:
                        return raw.decode("utf-8", errors="ignore")
            except Exception:
                if attempt == 0:
                    continue
                return ""
        return ""

    def _decode_entities(self, value):
        text = str(value or "")
        text = text.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
        text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " ")
        return text

    def _strip_tags(self, value):
        text = re.sub(r"<[^>]+>", "", str(value or ""))
        text = self._decode_entities(text)
        return re.sub(r"\s+", " ", text).strip()

    def _abs_poster(self, raw):
        url = self._decode_entities(str(raw or "").strip())
        if not url:
            return ""
        if url.startswith("http://"):
            url = "https://" + url[7:]
        if url.startswith("//"):
            url = "https:" + url
        if url.startswith("/"):
            url = self.siteUrl + url
        if not url.startswith("http"):
            url = "https://" + url
        return url

    def _pick_poster(self, chunk):
        m = re.search(r'data-src="([^"]+)"', chunk, re.I)
        if m and m.group(1):
            return self._abs_poster(m.group(1))
        m = re.search(r'data-original="([^"]+)"', chunk, re.I)
        if m and m.group(1):
            return self._abs_poster(m.group(1))
        m = re.search(r'src="([^"]+)"', chunk, re.I)
        if m and m.group(1) and "loading.png" not in m.group(1) and "load.png" not in m.group(1):
            return self._abs_poster(m.group(1))
        return ""

    def _parse_cards(self, html):
        out = []
        seen = {}
        if not html:
            return out
        pattern = re.compile(r'<a[^>]*href="/movie/index(\d+)\.html"[^>]*>([\s\S]*?)</a>', re.I)
        for m in pattern.finditer(html):
            vid = m.group(1)
            chunk = m.group(0)
            if not vid or vid in seen:
                continue
            if "lazyload" not in chunk:
                continue
            poster = self._pick_poster(chunk)
            if not poster:
                continue
            title = ""
            tm = re.search(r'title="([^"]+)"', chunk, re.I)
            if tm and tm.group(1):
                title = self._decode_entities(tm.group(1)).strip()
            else:
                am = re.search(r'alt="([^"]*)"', chunk, re.I)
                if am and am.group(1):
                    title = self._decode_entities(am.group(1)).strip()
            if not title:
                title = vid
            status = ""
            tail = html[m.end():m.end() + 1500]
            sm = re.search(r'<div class="module-item-text">([^<]*)</div>', tail, re.I)
            if sm and sm.group(1):
                status = sm.group(1).strip()
            else:
                vm = re.search(r'<a[^>]*class="video-serial"[^>]*>([^<]*)</a>', tail, re.I)
                if vm and vm.group(1):
                    status = vm.group(1).strip()
            seen[vid] = True
            out.append({
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": poster,
                "vod_remarks": format_remarks(self.brandName, status),
                "style": {"type": "rect", "ratio": self.posterRatio}
            })
        return out

    def _page_current(self, html):
        m = re.search(r'<span class="page-number page-current display">(\d+)</span>', html or "")
        if m:
            try:
                return int(m.group(1))
            except Exception:
                return 0
        return 0

    def _page_num(self, pg):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        return page

    def _empty(self, page):
        return {"list": [], "page": page, "pagecount": page if page >= 1 else 1, "limit": 20, "total": 0}

    def _list_result(self, html, page, max_page):
        pc = self._page_current(html)
        if pc != 0 and pc != page:
            return self._empty(page)
        cards = self._parse_cards(html)
        if not cards:
            return self._empty(page)
        pagecount = max_page if max_page >= page else page
        total = pagecount * len(cards)
        return {"list": cards, "page": page, "pagecount": pagecount, "limit": len(cards), "total": total}

    def homeContent(self, filter):
        result = {"class": [dict(item) for item in self.classes]}
        if filter:
            rows = [{
                "key": "order", "name": "排序", "init": "",
                "value": [
                    {"n": "时间排序", "v": ""},
                    {"n": "人气排序", "v": "hit"},
                    {"n": "评分排序", "v": "commend"}
                ]
            }]
            filters = {}
            for item in self.classes:
                filters[item["type_id"]] = [dict(rows[0])]
            result["filters"] = filters
        return result

    def homeVideoContent(self):
        html = self._fetch(self.siteUrl + "/")
        if not html:
            return {"list": []}
        cards = []
        start = html.find("正在热播")
        if start != -1:
            end = html.find('<div class="module">', start)
            seg = html[start:end] if end != -1 else html[start:]
            cards = self._parse_cards(seg)
        if not cards:
            cards = self._parse_cards(html)
        return {"list": cards}

    def categoryContent(self, tid, pg, filter, extend):
        tid = str(tid or "")
        page = self._page_num(pg)
        known = False
        for item in self.classes:
            if item["type_id"] == tid:
                known = True
                break
        if not known:
            return self._empty(page)
        extend = extend if isinstance(extend, dict) else {}
        order = str(extend.get("order") or "")
        if order not in self.orderValues:
            order = ""
        if order:
            url = "%s/search.php?page=%s&searchtype=5&order=%s&tid=%s" % (self.siteUrl, page, quote(order, safe=""), quote(tid, safe=""))
        elif page > 1:
            url = "%s/frim/index%s-%s.html" % (self.siteUrl, tid, page)
        else:
            url = "%s/frim/index%s.html" % (self.siteUrl, tid)
        html = self._fetch(url)
        if not html:
            return self._empty(page)
        pages = [int(x) for x in re.findall(r'/frim/index%s-(\d+)\.html' % re.escape(tid), html)]
        return self._list_result(html, page, max(pages) if pages else 0)

    def searchContent(self, key, quick, pg="1"):
        page = self._page_num(pg)
        keyword = str(key or "").strip()
        if not keyword:
            return self._empty(page)
        url = "%s/search.php?page=%s&searchword=%s&searchtype=" % (self.siteUrl, page, quote(keyword, safe=""))
        html = self._fetch(url)
        if not html:
            return self._empty(page)
        pages = [int(x) for x in re.findall(r'search\.php\?page=(\d+)', html)]
        return self._list_result(html, page, max(pages) if pages else 0)

    def _link_texts(self, seg):
        out = []
        for m in re.finditer(r'<a[^>]*>([^<]+)</a>', seg or "", re.I):
            text = m.group(1).strip()
            if text:
                out.append(text)
        return out

    def _brand_block(self):
        return [
            "🦋 %s官方交流群：@tvshare23" % self.siteName,
            "导演：🦋 蝴蝶影视",
            "当前主站：%s" % self.siteUrl,
            "━" * 28,
            "━" * 7
        ]

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        vid = str(raw or "")
        if not vid:
            return {"list": []}
        detail_url = "%s/movie/index%s.html" % (self.siteUrl, vid)
        html = self._fetch(detail_url)
        if not html:
            return {"list": []}
        own_links = []
        for m in re.finditer(r'/play/([0-9]+)-(\d+)-(\d+)\.html', html, re.I):
            if m.group(1) == vid:
                own_links.append((int(m.group(2)), int(m.group(3))))
        if not own_links:
            return {"list": []}
        title = vid
        hm = re.search(r'<h1[^>]*>([^<]+)</h1>', html, re.I)
        if hm and hm.group(1):
            title = hm.group(1).strip()
        cat_name = ""
        tm = re.search(r'<title>([\s\S]*?)</title>', html, re.I)
        if tm and tm.group(1):
            cm = re.search(r'_([^_]+)_茶杯狐', tm.group(1))
            if cm and cm.group(1):
                cat_name = cm.group(1).strip()
        desc = ""
        dm = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', html, re.I)
        if not dm:
            dm = re.search(r'<meta[^>]+content="([^"]*)"[^>]+name="description"', html, re.I)
        if dm and dm.group(1):
            desc = self._decode_entities(dm.group(1))
        year = ""
        ym = re.search(r'于(\d{4})年上映', desc)
        if ym and ym.group(1):
            year = ym.group(1)
        synopsis = ""
        si = desc.find("讲述的是")
        if si != -1:
            synopsis = desc[si + 4:].strip()
        elif desc:
            synopsis = re.sub(r'^[^：]*剧情介绍：', "", desc).strip()
        actors = []
        a_start = html.find("主演：")
        if a_start != -1:
            a_end = html.find("更新：", a_start)
            a_seg = html[a_start:a_end] if a_end != -1 else html[a_start:a_start + 4000]
            actors = [name for name in self._link_texts(a_seg) if name != "内详"]
        actors.append(self.brandActor)
        remark = ""
        rk = html.find("备注：")
        if rk != -1:
            rm = re.search(r'<div class="video-info-item">([^<]+)</div>', html[rk:rk + 500])
            if rm and rm.group(1):
                remark = rm.group(1).strip()
        poster = ""
        for pm in re.finditer(r'<img[^>]*class="lazyload"[^>]*>', html, re.I):
            picked = self._pick_poster(pm.group(0))
            if picked:
                poster = picked
                break
        lines_map = {}
        for line_idx, ep_idx in own_links:
            lines_map.setdefault(line_idx, set()).add(ep_idx)
        play_from = []
        play_url = []
        for line_idx in sorted(lines_map.keys()):
            if line_idx == 0:
                line_name = self.lineName
            else:
                line_name = "线路%s" % (line_idx + 1)
            eps = []
            for ep_idx in sorted(lines_map[line_idx]):
                ep_name = "第%02d集" % (ep_idx + 1)
                eps.append("%s$%s-%s-%s" % (ep_name, vid, line_idx, ep_idx))
            play_from.append(line_name)
            play_url.append("#".join(eps))
        related = []
        seen_rel = {}
        r_start = html.find("猜你喜欢")
        if r_start != -1:
            r_end = html.find('<div class="module">', r_start)
            r_seg = html[r_start:r_end] if r_end != -1 else html[r_start:r_start + 13000]
            for rm2 in re.finditer(r'/movie/index(\d+)\.html"[^>]*title="([^"]*)"', r_seg, re.I):
                rvid = rm2.group(1)
                rtitle = self._decode_entities(rm2.group(2)).strip()
                if not rvid or rvid == vid or rvid in seen_rel:
                    continue
                seen_rel[rvid] = True
                related.append((rvid, rtitle if rtitle else rvid))
        if related:
            rel_eps = []
            for rvid, rtitle in related:
                clean_title = rtitle.replace("$", "").replace("#", "").strip()
                rel_eps.append("%s$rel:%s" % (clean_title, rvid))
            play_from.append("相关推荐")
            play_url.append("#".join(rel_eps))
        content_lines = self._brand_block()
        if synopsis:
            content_lines.append(synopsis)
        else:
            content_lines.append("标题：%s" % title)
            if cat_name:
                content_lines.append("分类：%s" % cat_name)
            content_lines.append("片源：%s" % self.lineName)
            content_lines.append("编号：%s" % vid)
            if related:
                names = [rtitle for _, rtitle in related[:6]]
                content_lines.append("相关推荐：%s" % " / ".join(names))
        vod = {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": poster,
            "vod_bg": poster,
            "vod_background": poster,
            "vod_banner": poster,
            "vod_actor": "、".join(actors),
            "vod_director": self.brandDirector,
            "vod_remarks": format_remarks(self.brandName, remark),
            "vod_content": "\n".join(content_lines),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url)
        }
        if cat_name:
            vod["type_name"] = cat_name
            vod["vod_tag"] = cat_name
        if year:
            vod["vod_year"] = year
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        raw = str(id or "").strip()
        if raw.startswith("rel:"):
            vid = raw[4:]
            line_idx, ep_idx = 0, 0
        else:
            parts = raw.split("-")
            if len(parts) != 3 or not parts[0].isdigit():
                return {"parse": 0, "jx": 0, "url": ""}
            vid = parts[0]
            try:
                line_idx, ep_idx = int(parts[1]), int(parts[2])
            except Exception:
                return {"parse": 0, "jx": 0, "url": ""}
        play_url = "%s/play/%s-%s-%s.html" % (self.siteUrl, vid, line_idx, ep_idx)
        detail_url = "%s/movie/index%s.html" % (self.siteUrl, vid)
        headers = {
            "User-Agent": self._ua,
            "Referer": play_url
        }
        html = self._fetch(play_url, detail_url)
        m = re.search(r'var now="([^"]+)"', html or "")
        if not m or not m.group(1):
            return {"parse": 1, "playUrl": "", "url": play_url, "header": headers}
        url = m.group(1).strip()
        low = url.lower()
        if ".m3u8" in low or ".mp4" in low or ".flv" in low or ".mkv" in low:
            return {"parse": 0, "jx": 0, "url": url, "header": headers}
        if url.startswith("http") and ".html" not in low:
            sep = "&" if "?" in url else "?"
            return {"parse": 0, "jx": 0, "url": url + sep + "format=.m3u8", "header": headers}
        return {"parse": 1, "playUrl": "", "url": url, "header": headers}

    def action(self, action):
        return {"msg": "ok"}

    def liveContent(self):
        return ""

    def localProxy(self, params):
        return [404, "text/plain; charset=utf-8", "Proxy not configured"]
