# -*- coding: utf-8 -*-
"""AI 补查：官网抓不到正文的重点赛事，让 LLM 给出官网与主办方，再由代码验活。

## 为什么需要它

种子源里有一批**重要但抓不到内容**的官网：

    ac-innovation.com（全国先进计算技术创新大赛）  首页只有 <title>，正文全靠 JS 渲染
    dasai.lanqiao.cn（蓝桥杯）                     SPA
    star.baidu.com（百度之星）                      SPA
    compiler.educg.net（系统能力大赛）              SPA
    ccf.org.cn（CCF）                              WAF 拦截

它们每年的赛事是真的，但 `http.get + HTML 转文本` 拿不到一行字（实测正文 5~20 字符），
AI 情报员对它们每天空跑。用户口径：**这种大比赛抓不到，就让 LLM 去查**。

## 怎么防止 LLM 胡说

分两步，LLM 只负责"回忆"，代码负责"验真"：

    1. LLM 给 official_url / organizer / still_active（明确要求：不确定留空、禁止编造）
    2. 代码真的去 GET 那个 URL：HTTP 200 + 页面里出现赛事名（原文或 <title>）才算数
       验不过的直接丢弃，绝不进表

## 为什么这条路不写 deadline

LLM 报的日期没有出处，写进"截止日期"列就是拿猜测当情报（项目红线）。
所以补查出来的行**一律不写截止日期**，阶段留"未公布"，并在"依据"列写明：
这是 AI 指路行，报名时间以官网为准。
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Dict, List, Optional

from . import http, llm
from .models import Competition
from .official import clean_text, is_low_value, is_off_topic, is_other_school_internal

log = logging.getLogger("ai_research")

_PROMPT = (
    "给你一项全国性大学生竞赛/技术大赛的名称，请只依据你确知的公开信息回答："
    "官网首页 URL、主办单位、是否仍在办。\n"
    "铁律：不确定就留空，**绝对不要编造 URL 和日期**。\n"
    '只输出 JSON：{"official_url":"","organizer":"","still_active":true,"note":""}'
)


def _name_tokens(name: str) -> List[str]:
    """从赛事名里取用于验真的关键词（去掉"第X届/全国大学生"这类通用词）。"""
    t = re.sub(r"第[一二三四五六七八九十百零\d]+届", "", name or "")
    t = re.sub(r"(全国|中国|国际|大学生|高校|技术|创新|大赛|竞赛|挑战赛)+", " ", t)
    toks = [x for x in re.split(r"[\s·、，,（）()【】《》]+", t) if len(x) >= 2]
    # 中文名整个也要能命中（"先进计算"这种 4 字词最有辨识度）
    core = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", name or "")
    if len(core) >= 4:
        toks.append(core)
    return toks


def _verify_url(url: str, name: str, timeout: int = 25):
    """验真：URL 活得下来，且页面里确实提到这项赛事。返回 (是否通过, 页面文本)。"""
    if not url.lower().startswith(("http://", "https://")):
        return False, ""
    try:
        status, raw, _h = http.get(url, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        log.info("[AI补查] %s 链接不可达（%s）: %s", name, type(e).__name__, url)
        return False, ""
    if status != 200:
        return False, ""
    html = raw.decode("utf-8", "ignore")
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    for tok in _name_tokens(name):
        if tok and tok in text:
            return True, text
    return False, text


def _org_verifiable(org: str, page_text: str) -> bool:
    """主办方是不是能在官网页面里找到——找不到就当 AI 猜的，不写进表。

    实测教训：LLM 给"全国先进计算技术创新大赛"编了一串主办单位
    （工信部产业发展促进中心、电子技术标准化研究院…），跟真实主办方（中国信通院）不符。
    宁可主办方留空，也不能让表里出现错的主办方。
    """
    o = (org or "").strip()
    if not o:
        return False
    for part in re.split(r"[、，,/；;]|等|及", o):
        part = part.strip()
        if len(part) >= 4 and part in page_text:
            return True
    return False


def _research_one(name: str, cfg: Dict[str, Any], fallback_url: str = "",
                  known_org: str = "") -> Optional[Competition]:
    messages = [
        {"role": "system", "content": _PROMPT},
        {"role": "user", "content": f"赛事名称：{name}"},
    ]
    base_tokens = int(cfg.get("llm_max_tokens_research", 8000))
    resp = None
    # deepseek-flash 是推理模型：同一个赛名，思维链短的几百字、长的上万字（实测 10k+），
    # 被截断时 content 为空 → 翻倍重试一次就够，别让它把整条链路拖红。
    for tokens in (base_tokens, base_tokens * 2):
        try:
            resp = llm.chat_json(messages, cfg, max_tokens=tokens)
            break
        except Exception as e:  # noqa: BLE001
            if "截断" in str(e) and tokens == base_tokens:
                log.info("[AI补查] %s 思维链过长，加倍 max_tokens 重试", name)
                continue
            raise
    if not isinstance(resp, dict):
        return None
    url = clean_text(resp.get("official_url"))
    org = clean_text(resp.get("organizer"))
    if not resp.get("still_active", True):
        log.info("[AI补查] %s —— AI 判断已停办，跳过", name)
        return None
    # 先用 LLM 给的官网；验不过再退回"种子里配置的那个官网"
    # （种子 URL 本身就是我们认可的官网，只是页面抓不到正文而已）
    used, page_text = "", ""
    if url:
        ok, text = _verify_url(url, name)
        if ok:
            used, page_text = url, text
    if not used and fallback_url:
        ok, text = _verify_url(fallback_url, name)
        if ok:
            log.info("[AI补查] %s —— LLM 给的链接不可用，改用种子官网 %s", name, fallback_url)
            used, page_text = fallback_url, text
    if not used:
        log.warning("[AI补查] %s —— 没有可验活的官网（LLM=%s / 种子=%s），丢弃", name, url or "-", fallback_url or "-")
        return None
    note = clean_text(resp.get("note"))
    # 主办方：config.watch_competitions 里人工写死的优先（可信）；
    # 否则只有能在官网页面上找到才保留，找不到就当 AI 猜的，宁缺毋滥。
    if known_org:
        org = known_org
    elif org and not _org_verifiable(org, page_text):
        note = (note + "；" if note else "") + f"AI 推测主办方为「{org}」，未在官网核实，未填入"
        org = ""
    log.info("[AI补查] %s → %s（已验活）", name, used)
    return Competition(
        key="aiwatch:" + hashlib.md5(name.encode("utf-8")).hexdigest()[:12],
        title=name,
        platform="AI补查",
        organizer=org,
        url=used,
        deadline="",
        deadline_kind="未公布",
        comp_type="综合",
        status="",          # 交给 concrete_stage 归成"未公布"，不猜
        enabled_date="",
        evidence_url=("AI补查：官网正文抓不到（JS 渲染/反爬），官网链接与主办方由 AI 给出、"
                      "链接已验活；报名时间与主办方以官网为准。"
                      + (note or "")).strip(),
        confidence="C",
    )


def _norm(s: str) -> str:
    return re.sub(r"[\s“”\"'《》【】「」（）()·．.,，、:：!！?？/\\|_—\-]+", "", s or "").lower()


def research(
    names: List[str],
    cfg: Dict[str, Any],
    existing: Optional[List[str]] = None,
    fallback_urls: Optional[Dict[str, str]] = None,
    known_orgs: Optional[Dict[str, str]] = None,
) -> List[Competition]:
    """对一批"抓不到正文的赛事名"做 AI 补查，返回验真通过的条目。

    `existing` 是已有条目的标题：补查出来的行如果和它们高度重合（如种子里已有
    "蓝桥杯"，这里补出"蓝桥杯全国软件和信息技术专业人才大赛"），就不再重复进表。
    """
    if not (cfg.get("llm_api_key") or "").strip():
        return []
    known = [_norm(t) for t in (existing or []) if t]
    todo: List[str] = []
    seen = set()
    for name in names:
        name = (name or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        # 这些行只作"指路"，跑题/低质/外校校内赛照样不收
        if is_low_value(name) or is_off_topic(name) or is_other_school_internal(name):
            continue
        nname = _norm(name)
        if any(nname and (nname in k or k in nname) for k in known if len(k) >= 4):
            log.info("[AI补查] %s —— 表里已有同名赛事，跳过", name)
            continue
        todo.append(name)

    # 单次运行上限：每个名字要一次 LLM 推理（思维链可能上万字），
    # 不设上限会把 15 分钟的 CI 超时吃光。
    cap = int(cfg.get("ai_research_max", 8))
    if cap > 0 and len(todo) > cap:
        log.info("[AI补查] %d 个待查，按上限只查前 %d 个", len(todo), cap)
        todo = todo[:cap]

    def _run(n: str) -> Optional[Competition]:
        try:
            return _research_one(n, cfg, (fallback_urls or {}).get(n, ""), (known_orgs or {}).get(n, ""))
        except Exception as e:  # noqa: BLE001
            log.warning("[AI补查] %s 失败: %s", n, e)
            return None

    out: List[Competition] = []
    if todo:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=4) as pool:
            for comp in pool.map(_run, todo):
                if comp is not None:
                    out.append(comp)
    if out:
        log.info("[AI补查] 共补出 %d 条指路行", len(out))
    return out
