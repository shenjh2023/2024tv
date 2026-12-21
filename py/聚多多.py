# -*- coding: utf-8 -*-
"""
聚多多（kanju.ai）默影视 / TVBox Python 源

来源：从同名 Flutter APP 的 assets/plugins/kanju.js 与 index.json 还原。
站点是 SPA，数据全部来自同域 /v1/* JSON 接口，每个请求都要带 HMAC 签名头：
    x-ai-movie-timestamp / x-ai-movie-nonce / x-ai-movie-signature
签名串（四行，不能少换行）： METHOD \\n path?query \\n timestamp \\n nonce
中文参数必须先百分号编码再签名，所以这里直接对“真正发出去的 path?query”签名。

线路两种形态（一部剧通常 30 条上下）：
  - 普通线：url 直接是 m3u8，可直接播；
  - 官方线：url 是 resolve://<票据>，要 POST /v1/playback/resolve-line
    换票，返回 {"line": {"url": "https://..."}}（HTTP 201）。
少数影片的官方线要求登录，换票会回 401 playback_user_session_required，
此时自动改用普通直链，不让用户卡在死线路上。

extend 支持：
  空字符串                -> https://kanju.ai
  "https://xxx.com"       -> 自定义域名
  {"host": "https://..."} -> 同上

挂载示例（gyys 本地包 sites）：
  {"name": "聚多多", "type": 3, "api": "./py/聚多多.py",
   "searchable": 1, "quickSearch": 0, "filterable": 0, "ext": ""}
"""

import base64
import hashlib
import hmac
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_HOST = "https://kanju.ai"

# 前端构建时内置的签名密钥
SECRET = "557d0e4ae929f438da6bd84412374e6086b8af09b3fed54bf22601d5bf8c54a0"

CLIENT_HEADERS = {
    "x-ai-movie-client-name": "dianyingtiantang-frontend",
    "x-ai-movie-client-version": "1.0.0",
    "x-ai-movie-protocol-version": "2026-07-05.library-v2.playback-v1",
}

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

CATEGORIES = [
    ("home", "推荐"),
    ("movie", "电影"),
    ("series", "电视剧"),
    ("variety", "综艺"),
    ("anime", "动漫"),
    ("short_drama", "短剧"),
    ("documentary", "纪录片"),
]


def _t(value, default=""):
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def _join(value):
    if not value:
        return ""
    if isinstance(value, (list, tuple)):
        return ",".join([_t(one) for one in value if _t(one)])
    return _t(value)


def _b64e(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "kj:" + base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")


def _b64d(text):
    raw = text[3:] if text.startswith("kj:") else text
    raw += "=" * (-len(raw) % 4)
    return json.loads(base64.urlsafe_b64decode(raw.encode("utf-8")).decode("utf-8"))


class Spider(object):
    def __init__(self):
        self.host = DEFAULT_HOST
        self._ssl_ctx = None
        self._opt_cache = {}

    # ------------------------------------------------------------------ 基础

    def init(self, extend=""):
        ext = _t(extend)
        if ext.startswith("http"):
            self.host = ext.rstrip("/")
        elif ext.startswith("{"):
            try:
                cfg = json.loads(ext)
                if isinstance(cfg, dict) and _t(cfg.get("host")):
                    self.host = _t(cfg.get("host")).rstrip("/")
            except Exception:
                pass
        return None

    def _ctx(self):
        if self._ssl_ctx is None:
            try:
                self._ssl_ctx = ssl.create_default_context()
            except Exception:
                self._ssl_ctx = ssl._create_unverified_context()
        return self._ssl_ctx

    def _sign_headers(self, method, path_query):
        ts = str(int(time.time() * 1000))
        nonce = os.urandom(16).hex()
        msg = "%s\n%s\n%s\n%s" % (method.upper(), path_query, ts, nonce)
        sig = hmac.new(SECRET.encode("utf-8"), msg.encode("utf-8"),
                       hashlib.sha256).hexdigest()
        headers = dict(CLIENT_HEADERS)
        headers.update({
            "x-ai-movie-timestamp": ts,
            "x-ai-movie-nonce": nonce,
            "x-ai-movie-signature": sig,
            "Accept": "application/json",
            "Origin": self.host,
            "Referer": self.host + "/",
            "User-Agent": UA,
        })
        return headers

    def _open(self, method, path, params=None, body=None, timeout=25):
        if params:
            query = urllib.parse.urlencode(
                {key: val for key, val in params.items() if val is not None})
            path_query = path + "?" + query
        else:
            path_query = path
        payload = None
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = self._sign_headers(method, path_query)
        if payload is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.host + path_query, data=payload,
                                     headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ctx()) as resp:
                return resp.getcode(), resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read().decode("utf-8", "replace")
            except Exception:
                return exc.code, ""
        except Exception:
            try:
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                    return resp.getcode(), resp.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as exc:
                return exc.code, ""
            except Exception:
                return 0, ""

    def _api(self, path, params=None, method="GET", body=None, timeout=25):
        code, text = self._open(method, path, params=params, body=body, timeout=timeout)
        if code == 0 or code >= 500:
            time.sleep(0.3)
            code, text = self._open(method, path, params=params, body=body, timeout=timeout)
        if code >= 400 or code == 0 or not text:
            return {}
        try:
            data = json.loads(text)
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    # ------------------------------------------------------------------ 数据映射

    def _video(self, card):
        if not isinstance(card, dict):
            return None
        if card.get("is_adult") or _t(card.get("content_kind")) == "adult":
            return None
        name = _t(card.get("title")) or _t(card.get("normalized_title"))
        vid = _t(card.get("id")) or _t(card.get("selected_variant_id"))
        if not name or not vid:
            return None
        return {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": _t(card.get("poster_url")) or _t(card.get("carousel_url")),
            "vod_remarks": _t(card.get("remarks")),
            "vod_year": _t(card.get("year")),
            "vod_area": _t(card.get("area")),
            "vod_actor": _join(card.get("actors")),
            "vod_director": _join(card.get("directors")),
            "vod_content": _t(card.get("description") or card.get("overview")),
        }

    def _video_list(self, cards):
        out = []
        for card in cards or []:
            item = self._video(card)
            if item:
                out.append(item)
        return out

    # ------------------------------------------------------------------ 首页 / 分类 / 搜索

    def homeContent(self, filter=False):
        return {
            "class": [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES],
        }

    def homeVideoContent(self):
        data = self._api("/v1/feed/home", {
            "scope": "public", "mode": "page", "sections": "4", "cards": "20",
        }, timeout=30)
        cards = []
        seen = set()
        for section in data.get("sections") or []:
            for card in section.get("cards") or []:
                vid = _t(card.get("id"))
                if vid and vid not in seen:
                    seen.add(vid)
                    cards.append(card)
        return {"list": self._video_list(cards)[:60]}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        page = int(pg) if str(pg).isdigit() else 1
        if not tid or tid == "home":
            items = self.homeVideoContent().get("list") or []
            return {"list": items, "page": page, "pagecount": 1,
                    "limit": len(items), "total": len(items)}
        data = self._api("/v1/browse/catalog", {
            "kind": tid, "page": str(page), "limit": "20",
        }, timeout=30)
        cards = data.get("cards") or []
        pagination = data.get("pagination") or {}
        items = self._video_list(cards)
        total = pagination.get("total") or len(items)
        has_more = bool(pagination.get("has_more"))
        return {
            "list": items,
            "page": page,
            "pagecount": page + 1 if has_more else page,
            "limit": len(items),
            "total": total,
        }

    def searchContent(self, key, quick=False, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        data = self._api("/v1/browse/catalog", {
            "q": _t(key), "page": str(page), "limit": "20",
        }, timeout=30)
        cards = data.get("cards") or []
        pagination = data.get("pagination") or {}
        items = self._video_list(cards)
        if page > 1:
            return {"list": items, "page": page,
                    "pagecount": page + 1 if pagination.get("has_more") else page,
                    "limit": len(items), "total": pagination.get("total") or len(items)}
        return {"list": items}

    # ------------------------------------------------------------------ 线路

    @staticmethod
    def _line_id(line):
        return _t(line.get("playback_source_id")) or _t(line.get("id"))

    @staticmethod
    def _line_label(line):
        return (_t(line.get("display_label")) or _t(line.get("label"))
                or _t(line.get("provider_name")) or "线路")

    @staticmethod
    def _line_score(line):
        """自动线路优先级：1080P > 高清/720 > 4K > 其它；直链额外加分。"""
        label = _t(line.get("display_label") or line.get("label")).upper()
        score = 0
        if "1080" in label:
            score += 60
        elif "高清" in label or "720" in label:
            score += 50
        elif "4K" in label or "2160" in label:
            score += 40
        if _t(line.get("url")).startswith("http"):
            score += 5
        try:
            score += min(int(line.get("preference_weight") or 0) // 100, 10)
        except Exception:
            pass
        return score

    def _line_options(self, token):
        now = time.time()
        cached = self._opt_cache.get(token)
        if cached and now - cached[0] < 300:
            return cached[1]
        data = self._api("/v1/playback/resolve/" + urllib.parse.quote(token), timeout=25)
        options = data.get("line_options") or []
        self._opt_cache[token] = (now, options)
        return options

    def _post_ticket(self, ticket):
        if not ticket:
            return ""
        code, text = self._open("POST", "/v1/playback/resolve-line",
                                params={"view": "compact"}, body={"ticket": ticket},
                                timeout=25)
        if code not in (200, 201) or not text:
            return ""
        try:
            payload = json.loads(text)
        except Exception:
            return ""
        line = payload.get("line") or {}
        url = _t(line.get("url"))
        return url if url.startswith("http") else ""

    @staticmethod
    def _probe(url):
        if not url:
            return False
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                if resp.getcode() >= 400:
                    return False
                head = resp.read(600)
        except Exception:
            return False
        if not head:
            return False
        upper = head.upper()
        if b"#EXTM3U" in upper or head[:3] == b"FLV" or b"ftyp" in head[:16]:
            return True
        return head.lstrip()[:1] not in (b"<", b"{")

    def _direct_of(self, line):
        """把一条线路变成可播直链：直链原样返回，票据走换票。"""
        url = _t(line.get("url"))
        if url.startswith("http"):
            return url
        if url.startswith("resolve://"):
            return self._post_ticket(url[len("resolve://"):])
        ticket = _t(line.get("resolve_ticket"))
        return self._post_ticket(ticket) if ticket else ""

    # ------------------------------------------------------------------ 详情

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        vid = _t(vid)
        if not vid:
            return {"list": []}
        detail = self._api("/v1/catalog/" + urllib.parse.quote(vid), timeout=30)
        if not detail:
            return {"list": []}

        episodes = [one for one in (detail.get("episodes") or [])
                    if _t(one.get("token"))]
        if not episodes:
            return {"list": []}

        raw_lines = self._line_options(_t(episodes[0].get("token")))
        lines = []
        seen = set()
        for line in raw_lines:
            url = _t(line.get("url"))
            if not (url.startswith("http") or url.startswith("resolve://")):
                continue
            label = self._line_label(line)
            if not label or label in seen:
                continue
            seen.add(label)
            lines.append(line)
        lines.sort(key=self._line_score, reverse=True)

        # 长剧线路太多会让播放列表巨大，按集数裁剪，保留画质最好的几条
        count = len(episodes)
        if count > 600:
            lines = lines[:4]
        elif count > 200:
            lines = lines[:6]
        elif count > 80:
            lines = lines[:8]

        names = []
        for idx, episode in enumerate(episodes):
            name = _t(episode.get("title")) or _t(episode.get("display_name"))
            if not name:
                number = episode.get("number")
                name = ("第%s集" % number) if number else ("第%d集" % (idx + 1))
            names.append(name)

        play_from = []
        play_url = []

        auto_entries = []
        for idx, episode in enumerate(episodes):
            auto_entries.append("%s$%s" % (names[idx], _b64e({"t": _t(episode.get("token"))})))
        play_from.append("自动")
        play_url.append("#".join(auto_entries))

        for line in lines:
            label = self._line_label(line)
            if label in play_from:
                label = "%s-%d" % (label, len(play_from))
            line_id = self._line_id(line)
            entries = []
            for idx, episode in enumerate(episodes):
                entries.append("%s$%s" % (names[idx], _b64e({
                    "t": _t(episode.get("token")), "l": line_id})))
            play_from.append(label)
            play_url.append("#".join(entries))

        item = {
            "vod_id": vid,
            "vod_name": _t(detail.get("title")),
            "vod_pic": _t(detail.get("poster_url")),
            "vod_remarks": _t(detail.get("episode_progress_text")) or _t(detail.get("remarks")),
            "vod_year": _t(detail.get("year")),
            "vod_area": _t(detail.get("area")),
            "vod_actor": _join(detail.get("actors")),
            "vod_director": _join(detail.get("directors")),
            "vod_content": _t(detail.get("description")),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [item]}

    # ------------------------------------------------------------------ 播放

    def playerContent(self, flag, id, vipFlags=None):
        header = {"User-Agent": UA}
        payload = {}
        try:
            payload = _b64d(_t(id))
        except Exception:
            return {"parse": 0, "url": "", "header": header}
        token = _t(payload.get("t"))
        if not token:
            return {"parse": 0, "url": "", "header": header}
        line_id = _t(payload.get("l"))
        options = self._line_options(token)

        if line_id:
            for line in options:
                if self._line_id(line) != line_id:
                    continue
                url = self._direct_of(line)
                if url and self._probe(url):
                    return {"parse": 0, "url": url, "header": header}
                break

        # 自动 / 指定线路失败时的兜底：1080P > 高清 > 4K，先直链后换票
        candidates = []
        for line in options:
            url = _t(line.get("url"))
            if url.startswith("http") or url.startswith("resolve://"):
                candidates.append(line)
        candidates.sort(key=self._line_score, reverse=True)
        for line in candidates[:4]:
            url = self._direct_of(line)
            if url and self._probe(url):
                return {"parse": 0, "url": url, "header": header}
        return {"parse": 0, "url": "", "header": header}