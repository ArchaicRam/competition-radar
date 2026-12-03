# -*- coding: utf-8 -*-
"""自测：消息模板 + 增量存储 + 官方赛事规则 + 卡片/Excel（不联网）。

两种跑法等价（CI 用第二种）：
  python tests/test_core.py   # 零依赖直接跑
  pytest tests/ -q            # 兼容 pytest 收集
"""
import json
import os
import shutil
import sys
import xml.dom.minidom as minidom
import zipfile
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.models import Competition
from src.message import build_message, build_no_new_message
from src.storage import Store
from src.csv_export import export_csv

_TMP_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_tmp_test")


def _tmpdir(name: str) -> str:
    """每个测试用独立子目录（不用系统临时目录，兼容沙箱环境）。"""
    path = os.path.join(_TMP_ROOT, name)
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path, exist_ok=True)
    return path


def _sample_new() -> list:
    # 截止日期用相对"今天"的未来时间，避免测试随日期漂移失败
    soon = (date.today() + timedelta(days=5)).isoformat()
    # 第二条也必须给"未来"的截止日期。以前这里写死 "2026-08-10"，
    # 而 Store 会清理"截止超过 90 天"的条目：2026-11-08 时 cutoff 恰好是
    # 2026-08-10（不满足 <，留着），到 11-09 cutoff 变成 08-11 就被清理，
    # 于是 store.diff 第二天又把它当成"新比赛"，断言在某个具体日期突然炸掉。
    later = (date.today() + timedelta(days=30)).isoformat()
    items = [
        Competition(
            key="tianchi:1", title="AI+跨境黑客松巅峰赛", platform="tianchi",
            organizer="阿里云", url="https://tianchi.aliyun.com/competition/entrance/1",
            deadline=soon, reward="¥100,000", comp_type="AI",
            status="报名中",
        ),
        Competition(
            key="kaggle:test", title="Kaggle Titanic", platform="kaggle",
            organizer="Kaggle", url="https://www.kaggle.com/c/titanic",
            deadline=later, reward="$10,000", comp_type="数据",
            status="报名中",
        ),
        Competition(
            key="nowcoder:NowCoder:1", title="牛客周赛 Round 155", platform="nowcoder",
            organizer="NowCoder", url="https://ac.nowcoder.com/acm/contest/138240",
            deadline="2099-01-01", comp_type="算法竞赛", status="未开始",
        ),
    ]
    # 守卫：样例数据的截止日期必须是"未来或远期"，否则会被 Store 的
    # PRUNE_AFTER_DAYS 清理，让测试在某个具体日期开始无故失败。
    today = date.today().isoformat()
    for c in items:
        assert c.deadline >= today, f"fixture 用了过期日期，会被 prune 掉: {c.key}={c.deadline}"
    return items


def test_message():
    new = _sample_new()
    updated = [
        Competition(
            key="df:999", title="某竞赛", platform="datafountain", organizer="某企业",
            deadline="2026-09-01", status="进行中",
        )
    ]
    msg = build_message(new, updated, max_items=20, deadline_alert_days=7)
    assert "AI+跨境黑客松" in msg
    assert "⏰" in msg  # 有即将截止标记
    assert "🔄" in msg  # 有更新列表
    assert build_message([], []) == ""
    assert build_no_new_message()


def test_store():
    tmp = _tmpdir("store")
    state = os.path.join(tmp, "state.json")
    store = Store(state)
    fetched = _sample_new()[:2]
    n, u = store.diff(fetched)
    assert len(n) == 2 and len(u) == 0, (n, u)
    store.update(fetched)
    # 第二次：只新增一条
    fetched2 = _sample_new()
    n2, u2 = store.diff(fetched2)
    assert len(n2) == 1 and n2[0].key == fetched2[2].key, (n2, u2)
    # 状态变化检测
    changed = Competition(**{**fetched2[0].to_dict(), "deadline": "2026-08-19"})
    n3, u3 = store.diff([changed, fetched2[1]])
    assert len(n3) == 0 and len(u3) == 1, (n3, u3)
    # url 变化也应视为更新
    moved = Competition(**{**fetched2[0].to_dict(), "url": "https://example.com/new"})
    n4, u4 = store.diff([moved])
    assert len(n4) == 0 and len(u4) == 1, (n4, u4)
    # last_total 元数据可用于骤降检测
    store.data["last_total"] = 2
    store.update([])
    assert Store(state).data["last_total"] == 2

    # CSV 导出
    csv_path = export_csv(store, os.path.join(tmp, "out.csv"))
    with open(csv_path, encoding="utf-8-sig") as f:
        content = f.read()
    assert "AI+跨境黑客松" in content


def test_official_rules():
    from src.official import is_official, prestige

    assert is_official("蓝桥杯全国软件和信息技术专业人才大赛", "") is True
    assert is_official("某某企业AI挑战赛", "某科技公司") is False
    # 学校竞赛目录补漏：新增识别的官方赛事
    for name in [
        "中国大学生工程实践与创新能力大赛", "全国大学生嵌入式芯片与系统设计竞赛",
        "中国高校智能机器人创意大赛", "中国机器人及人工智能大赛",
        "中国大学生程序设计竞赛", "大唐杯全国大学生移动通信5G技术大赛",
    ]:
        assert is_official(name, ""), name

    # 含金量评级（评分模型：业界+3 > 部委+2 > 名声+1）
    assert prestige("蓝桥杯", "", "") == "高"                      # 标题命中业界认可
    assert prestige("", "阿里云", "tianchi") == "高"               # 知名企业=业界认可
    assert prestige("", "某某科技有限公司", "datafountain") == "中"  # 无加分 → 默认中
    assert prestige("牛客周赛", "NowCoder", "nowcoder") == "低"     # 练习赛
    assert prestige("牛客暑期多校训练营", "NowCoder", "nowcoder") == "中"
    assert prestige("x", "x", "tianchi", rating="高") == "高"       # 规则无信号时 AI 评级兜底
    # "互联网+"同名赛事要区分：教育部主办 → 高；协会主办（技能应用赛）→ AI 评级为中
    assert prestige("2026年中国国际大学生创新大赛", "教育部、中央统战部、工业和信息化部等", "ai", rating="中") == "高"
    assert prestige("2026年第四届\"互联网+\"技能应用赛", "中国技术创业协会技术创新工作委员会", "ai", rating="中") == "中"
    assert prestige("\"互联网+\"大学生创新创业大赛", "教育部", "ai", rating="") == "高"  # 旧称也高
    # 用户规则：仅工信部认可（名声不大、业界不认可）→ 中
    assert prestige("某赛事", "工业和信息化部网络安全产业发展中心", "datafountain") == "中"
    # 工信部 + 业界认可 → 高
    assert prestige("某赛事", "工业和信息化部、中国计算机学会", "datafountain") == "高"
    # 名声大 + 业界认可 → 高
    assert prestige("创客中国", "工业和信息化部", "datafountain") == "高"
    # 练手赛 → 低
    assert prestige("用户新增预测练手赛", "科大讯飞股份有限公司", "xfyun") == "低"
    # 天池学习/新人/实战类 → 低；正规赛事（无主办方字段）→ 高
    assert prestige("天池新人实战赛", "", "tianchi") == "低"
    assert prestige("2026-具身极限挑战赛", "", "tianchi") == "高"
    assert prestige("Q力星期四", "", "tianchi") == "高"
    # 大学在讯飞平台挂的课题 → 中（不再因平台无脑高）
    assert prestige("野生东北虎个体识别挑战赛", "北京林业大学", "xfyun") == "中"
    assert prestige("智慧生活助理Skill开发挑战赛", "科大讯飞股份有限公司", "xfyun") == "高"


def test_schedules():
    from src.schedules import enrich_official

    today = datetime(2026, 8, 19)  # 模拟"当前"为 2026-08
    # 有真实截止日期 → 直接用，不推断
    note, keep = enrich_official("2026年高教社杯数学建模竞赛", "2026-09-10", {}, today)
    assert keep and note == ""
    # 数学建模报名窗口 6-9 月，8 月在窗口内 → 报名中（按往届）
    note, keep = enrich_official("2026年高教社杯数学建模竞赛", "", {}, today)
    assert keep and note == "报名中（按往届）"
    # 蓝桥杯窗口 10-3 月，8 月不在窗口且标题年份=今年 → 本届已过，移除
    note, keep = enrich_official("2026年蓝桥杯", "", {}, today)
    assert not keep
    # 下一届（2027年蓝桥杯）→ 保留并写"预计10月启动报名"
    note, keep = enrich_official("2027年蓝桥杯", "", {}, today)
    assert keep and "预计10月启动报名（按往届）" == note
    # 互联网+（窗口 3-5 月）8 月已过 → 移除
    note, keep = enrich_official("2026年中国国际大学生创新大赛", "", {}, today)
    assert not keep
    # 查不到往届规律 → 移除（不写"待核实"）
    note, keep = enrich_official("某某冷门官方赛事", "", {}, today)
    assert not keep


def test_sort_order():
    from src.official import prestige, sort_competitions

    new = _sample_new()
    sorted_comps = sort_competitions(new)
    # 官方A类排最前（本测试数据里没有官方赛，验证不报错即可）
    assert len(sorted_comps) == 3

    # 排序：官方赛事 > 含金量 > 主办方聚合（用户示例 ACBD）
    A = Competition(key="A", title="蓝桥杯全国软件和信息技术专业人才大赛", organizer="E", platform="tianchi")
    B = Competition(key="B", title="大学生创新创业训练计划年会展示", organizer="F", platform="tianchi")
    C = Competition(key="C", title="中国大学生计算机设计大赛", organizer="G", platform="tianchi")
    D = Competition(key="D", title="某某行业数据挑战赛", organizer="某市教育协会", platform="datafountain")
    assert prestige(A.title, A.organizer, A.platform) == "高"
    assert prestige(B.title, B.organizer, B.platform) == "中"
    assert prestige(C.title, C.organizer, C.platform) == "高"
    order = [c.key for c in sort_competitions([B, D, C, A])]
    assert order == ["A", "C", "B", "D"], order  # 官方(ABC)在前且按含金量 A,C > B，D 企业赛最后


def test_ctftime_convert():
    from src.fetchers.ctftime import CtfTimeFetcher

    f = CtfTimeFetcher({})
    # 用 CTFtime API 真实字段结构的样例（离线验证转换逻辑）
    ev = {
        "id": 3265,
        "title": "VolgaCTF 2026 Final",
        "start": "2026-09-17T05:00:00+00:00",
        "finish": "2026-09-17T15:00:00+00:00",
        "organizers": [{"id": 27094, "name": "VolgaCTF.org"}],
        "url": "https://volgactf.ru/en/volgactf-2026/final/",
        "ctftime_url": "https://ctftime.org/event/3265/",
        "format": "Attack-Defense",
        "onsite": True,
        "location": "Russia, Samara",
        "prizes": "TBA",
    }
    c = f._convert(ev)
    assert c is not None
    assert c.key == "ctftime:3265"
    assert c.platform == "ctftime"
    assert c.title == "VolgaCTF 2026 Final"
    assert c.deadline == "2026-09-17" and c.enabled_date == "2026-09-17"
    assert c.organizer == "VolgaCTF.org"
    assert c.url == "https://volgactf.ru/en/volgactf-2026/final/"  # 官网优先
    assert c.comp_type == "网络安全·攻防"
    assert c.reward == ""  # TBA 不展示

    # 缺 finish / 无标题 的坏数据要被拦
    assert f._convert({**ev, "finish": ""}) is None
    assert f._convert({**ev, "id": 9, "title": " "}) is None
    # prizes 文本保留并截断
    c2 = f._convert({**ev, "id": 7, "format": "Jeopardy",
                     "prizes": "现金奖励与纪念品，决赛资格与证书，" * 5})
    assert 0 < len(c2.reward) <= 60
    assert c2.comp_type == "网络安全"

    # 含金量：ctftime 平台默认中；国内权威安全赛标题命中规则为高
    from src.official import prestige
    assert prestige("某国际CTF", "某战队", "ctftime") == "中"
    assert prestige("第九届强网杯全国网络安全挑战赛", "", "ctftime") == "高"
    # 安全专项关键词识别
    from src.official import is_official
    for t in ["第四届网鼎杯网络安全大赛", "信息安全铁人三项赛（长城杯）",
              "第四届天网杯网络安全大赛", "第十届工业信息安全技能大赛"]:
        assert is_official(t, ""), t


def test_ai_race_convert():
    from src.fetchers.ai_race import AiRaceFetcher
    from datetime import datetime, timedelta

    f = AiRaceFetcher({})

    def d(off: int) -> str:
        return (datetime.now() + timedelta(days=off)).strftime("%Y-%m-%d")

    comp = {
        "id": "811261245834526780",
        "competitionName": "第二届全国人工智能应用创新大赛",
        "trackList": [
            {"trackName": "挂帅赛道", "stageList": [
                {"stageName": "校赛", "startDt": d(-40), "endDt": d(-30)},
                {"stageName": "区域赛", "startDt": d(-29), "endDt": d(-25)},
                {"stageName": "全国赛", "startDt": d(-24), "endDt": d(-20)},
            ]},
            {"trackName": "通用赛道", "stageList": [
                # 同一阶段因分赛区重复多条：应取最近截止、最早开始
                {"stageName": "校赛", "startDt": d(-5), "endDt": d(10)},
                {"stageName": "校赛", "startDt": d(-5), "endDt": d(10)},
                {"stageName": "区域赛", "startDt": d(11), "endDt": d(30)},
                {"stageName": "全国赛", "startDt": d(31), "endDt": d(50)},
            ]},
        ],
    }
    c = f._convert(comp)
    assert c is not None
    assert c.key == "ai_race:811261245834526780"
    assert c.platform == "ai_race"
    assert c.organizer == "中国技术经济学会"
    assert c.status == "进行中"      # 通用赛道校赛已开始
    assert c.deadline == d(10)       # 截止 = 今天之后最近的阶段结束
    assert c.enabled_date == d(-5)
    assert c.comp_type == "AI"
    assert c.url == "https://www.ai-race.com.cn/"

    # 全部阶段已结束 → 已结束，截止取最晚结束日
    c2 = f._convert({"id": "2", "competitionName": "首届大赛",
                     "trackList": [comp["trackList"][0]]})
    assert c2.status == "已结束" and c2.deadline == d(-20)

    # 尚未开赛 → 报名中，截止取第一阶段结束
    c3 = f._convert({"id": "3", "competitionName": "第三届大赛", "trackList": [
        {"trackName": "通用赛道", "stageList": [
            {"stageName": "校赛", "startDt": d(3), "endDt": d(20)},
        ]}]})
    assert c3.status == "报名中" and c3.deadline == d(20)

    # 坏数据：无标题 / 无 id / 无任何阶段日期 → 拦下
    assert f._convert({"id": "4", "competitionName": " ", "trackList": []}) is None
    assert f._convert({"id": "", "competitionName": "x", "trackList": []}) is None
    assert f._convert({"id": "5", "competitionName": "y",
                       "trackList": [{"stageList": [{"startDt": "", "endDt": ""}]}]}) is None


def test_saikr_convert():
    from src.fetchers.saikr import SaikrFetcher
    from datetime import datetime, timedelta

    f = SaikrFetcher({})

    def ts(off_days: int) -> int:
        return int((datetime.now() + timedelta(days=off_days)).timestamp())

    row = {
        "contest_id": 59656,
        "contest_name": "【一级学会盖章】2026高校大学生数据分析大赛",
        "contest_url": "vse/bett/data/5",
        "organiser": "中国国土经济学会产业创新专业委员会",
        "regist_start_time": ts(-10),
        "regist_end_time": ts(15),
        "contest_start_time": ts(-5),
        "contest_end_time": ts(30),
        "time_name": "正在报名",
        "contest_class_second": "big_data",
    }
    c = f._convert(row)
    assert c is not None
    assert c.key == "saikr:59656"
    assert c.platform == "saikr"
    assert c.title == "2026高校大学生数据分析大赛"  # 【推广】前缀剥掉
    assert c.organizer == "中国国土经济学会产业创新专业委员会"
    assert c.url == "https://www.saikr.com/vse/bett/data/5"
    assert c.deadline == (datetime.now() + timedelta(days=15)).strftime("%Y-%m-%d")
    assert c.status == "报名中"
    assert c.comp_type == "数据"
    # enabled_date 与 deadline 同轴（报名窗口），否则会被质量校验误杀
    assert c.enabled_date == (datetime.now() + timedelta(days=-10)).strftime("%Y-%m-%d")

    # 报名已截止但比赛未结束 → 截止取比赛结束，状态进行中，enabled 同轴取比赛开始
    c2 = f._convert({**row, "contest_id": 2, "regist_end_time": ts(-3),
                     "time_name": "比赛进行中"})
    assert c2.deadline == (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
    assert c2.status == "进行中"
    assert c2.enabled_date == (datetime.now() + timedelta(days=-5)).strftime("%Y-%m-%d")

    # 全部时间已过 → 已结束
    c3 = f._convert({**row, "contest_id": 3, "regist_end_time": ts(-9),
                     "contest_end_time": ts(-2), "time_name": "比赛结束"})
    assert c3.status == "已结束"

    # 无时间戳的坏数据 / 无标题 → 拦下
    assert f._convert({**row, "contest_id": 4, "regist_end_time": "",
                       "contest_end_time": None}) is None
    assert f._convert({**row, "contest_id": 5, "contest_name": "  "}) is None


def test_digest_card():
    new = _sample_new()
    from src.card import build_digest_card

    card = build_digest_card(new, {new[0].key}, bot_name="赛探", excel_link="", excel_path="data/competitions.xlsx")
    md = [e["text"]["content"] for e in card["elements"] if e.get("text", {}).get("tag") == "lark_md"]
    assert any("共 **3** 场" in m for m in md)
    assert any("今日新增" in m and "1" in m for m in md)  # 摘要含新增数
    assert card["header"]["template"] == "red"  # 有新增表头变红
    assert any("数据来源" in m for m in md)  # 来源说明
    assert len(json.dumps(card, ensure_ascii=False)) < 30000

    # 无新增时表头蓝色
    card2 = build_digest_card(new, set(), bot_name="赛探")
    assert card2["header"]["template"] == "blue"


def test_excel_export():
    tmp = _tmpdir("excel")
    new = _sample_new()
    from src.excel_export import export_excel

    xlsx = os.path.join(tmp, "out.xlsx")
    export_excel(new, {new[0].key}, path=xlsx)
    assert os.path.exists(xlsx)
    with zipfile.ZipFile(xlsx) as z:
        names = set(z.namelist())
        assert "[Content_Types].xml" in names
        assert "xl/workbook.xml" in names
        assert "xl/worksheets/sheet1.xml" in names
        assert "xl/worksheets/sheet2.xml" in names
        assert "xl/styles.xml" in names
        # 所有 XML 格式合法
        for n in names:
            if n.endswith(".xml") or n.endswith(".rels"):
                minidom.parseString(z.read(n))
        sheet1 = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "AI+跨境黑客松" in sheet1  # 数据写入
        assert 's="2"' in sheet1  # 新增行样式存在
        assert "蓝桥杯" not in sheet1


def test_sanitize():
    from src.runner import postprocess
    from src.official import concrete_stage

    good = Competition(
        key="x:1", title="某AI数据挑战赛", platform="datafountain",
        deadline=(date.today() + timedelta(days=10)).isoformat(),
    )
    undated = Competition(key="x:4", title="某云原生开发者活动", platform="AI发现·示例")
    pending = Competition(key="x:5", title="某黑客松活动", platform="AI发现·示例", status="待核实")
    dropped_c = Competition(key="x:2", title="全国大学生英语翻译大赛", platform="AI发现·示例")
    empty_c = Competition(key="x:3", title="", platform="tianchi")
    recruit = Competition(key="x:6", title="某大赛校园大使招募", platform="AI发现·示例")
    weak = Competition(key="x:7", title="全国大学生跨境电商专业能力大赛", platform="AI发现·示例")
    kept, dropped = postprocess([good, undated, pending, dropped_c, empty_c, recruit, weak],
                                {"only_major": False})
    assert [c.key for c in kept] == ["x:1", "x:4", "x:5"]
    by_key = {c.key: c for c in kept}
    # 阶段硬性要求：绝不出现"待核实"/空值
    assert by_key["x:1"].status == "报名中"   # 有有效截止
    # 无截止日期 → "未公布"，不再硬猜"进行中"。
    # 理由：截止未知 ≠ 已在运行，硬猜会让看板上堆满假的"进行中"；
    # 真实的截止口径由 deadline_kind 单独承载，阶段列不再重复撒谎。
    assert by_key["x:4"].status == "未公布"
    assert by_key["x:5"].status == "未公布"   # 待核实 + 无截止 → 仍未知
    reasons = {c.key: r for c, r in dropped}
    assert "与计算机主题无关" in reasons["x:2"]
    assert "与计算机主题无关" in reasons["x:6"]  # 招募公告不是比赛
    assert "与计算机主题无关" in reasons["x:7"]  # 技术性弱的商科类
    assert "标题为空" in reasons["x:3"]

    # concrete_stage 各分支
    assert concrete_stage("进行中", "") == "进行中"          # 具体状态原样保留
    assert concrete_stage("待核实", "2099-01-01") == "报名中"  # 待核实 + 未来截止
    # 截止日期不可解析 / 没有截止 → 一律"未公布"（不硬猜"进行中"，见 test_sanitize 注释）
    assert concrete_stage("待核实", "以官网通知为准") == "未公布"
    assert concrete_stage("", "") == "未公布"


def test_ai_stage_filter():
    from src.ai_discover import _to_competition

    soon = (date.today() + timedelta(days=10)).isoformat()
    base = {"title": "某开源活动", "organizer": "某研究所", "type": "开源活动"}

    # 提取阶段=已结束 → 直接剔除
    assert _to_competition({**base, "stage": "已结束"}, "https://x.example", "示例") is None
    # 提取阶段=报名中 → 保留并作为具体状态
    c = _to_competition({**base, "stage": "报名中", "deadline": soon}, "https://x.example", "示例")
    assert c is not None and c.status == "报名中"
    # 阶段看不出 → 状态留空（后续核实/兜底）
    c2 = _to_competition(dict(base), "https://x.example", "示例")
    assert c2 is not None and c2.status == ""
    # 乱值阶段不进入状态
    c3 = _to_competition({**base, "stage": "不知道"}, "https://x.example", "示例")
    assert c3 is not None and c3.status == ""


def test_other_school_internal_filter():
    """别人学校自己的校赛/校内选拔/考点预报名 → 不该进表（用户口径）。"""
    from src.official import is_other_school_internal as bad
    from src.runner import postprocess

    # 实测漏网样例（线上飞书表 / state.json 里的真实标题）：全部要拦
    assert bad("2027年美国大学生数学建模竞赛福州大学考点预报名（校内登记）", "", "", "saikr")
    assert bad("启元人工智能大赛·北京大学校级分赛", "", "", "saikr")
    assert bad("启元人工智能大赛·大连理工大学校级分赛", "", "", "saikr")
    assert bad("江苏大学第三届大学生统计建模大赛", "", "", "jwc·江苏大学")
    assert bad("2027年美国大学生数学建模竞赛（MCM/ICM）校内选拔赛", "", "", "jwc·湘潭大学")
    assert bad("“正大杯”第十七届全国大学生市场调查与分析大赛校内选拔赛", "", "", "jwc·西北工业大学")
    assert bad("2026年全国高等院校数智化企业经营沙盘大赛江苏大学校园赛", "", "", "jwc·江苏大学")

    # 国赛/省赛/开放镜像赛：绝不能误杀
    assert not bad("第三届全国先进计算技术创新大赛", "", "", "saikr")
    assert not bad("第十八届蓝桥杯全国大学生软件和信息技术大赛", "", "", "jwc·湘潭大学")
    assert not bad("2027年美国大学生数学建模竞赛", "", "", "saikr")
    assert not bad("2026年TI杯山东省大学生电子设计竞赛", "", "", "jwc·山东大学")
    # 牛客上的「XX大学程序设计竞赛（同步赛）」是全校/全网都能打的镜像赛
    assert not bad("2026年海南大学程序设计竞赛（同步赛）", "", "", "nowcoder")
    assert not bad("北京信息科技大学第十八届程序设计竞赛（校外同步赛）", "", "", "nowcoder")
    # 武大教务处转发国赛 = 国赛情报，不是武大自己的校赛
    assert not bad("武汉大学关于组织参加2026年高教社杯全国大学生数学建模竞赛", "", "", "jwc·武汉大学")

    # 配置 own_school 后：本校校赛保留，外校照拦
    assert not bad("江苏大学第三届大学生统计建模大赛", "", "江苏大学", "jwc·江苏大学")
    assert bad("江苏大学第三届大学生统计建模大赛", "", "湘潭大学", "jwc·湘潭大学")
    assert not bad("2027年美国大学生数学建模竞赛（MCM/ICM）校内选拔赛", "", "湘潭大学", "jwc·湘潭大学")

    # 出表前真的被丢掉（postprocess 接线）
    own = Competition(key="s:1", title="江苏大学第三届大学生统计建模大赛",
                      platform="jwc·江苏大学")
    other = Competition(key="s:2", title="启元人工智能大赛·北京大学校级分赛",
                        platform="saikr", deadline=(date.today() + timedelta(days=20)).isoformat())
    nat = Competition(key="s:3", title="全国大学生计算机设计大赛", platform="saikr",
                      deadline=(date.today() + timedelta(days=20)).isoformat())
    kept, dropped = postprocess([own, other, nat], {"own_school": ""})
    assert [c.key for c in kept] == ["s:3"]
    reasons = {c.key: r for c, r in dropped}
    assert "外校校内赛" in reasons["s:1"] and "外校校内赛" in reasons["s:2"]
    # 填了自己的学校 → 本校那条留下
    kept2, _ = postprocess([own, other, nat], {"own_school": "江苏大学"})
    assert {c.key for c in kept2} == {"s:1", "s:3"}


def test_only_major_filter():
    """小比赛（协会/研究会/报社办的项目赛）不进表；官方/部委/大厂赛保留。"""
    from src.official import is_major
    from src.runner import postprocess

    # 保留：目录内、部委/信通院、权威学会、头部企业、平台自营赛
    assert is_major("第十八届蓝桥杯全国大学生软件和信息技术大赛", "工业和信息化部人才交流中心", "jwc·湘潭大学")
    assert is_major("全国先进计算技术创新大赛", "中国信息通信研究院", "AI补查")
    assert is_major("鲲鹏创新大赛2026", "华为技术有限公司", "AI发现·鲲鹏创新大赛")
    assert is_major("2026年全国大学生嵌入式芯片与系统设计竞赛", "中国电子教育学会", "AI发现·嵌入式芯片与系统设计竞赛")
    assert is_major("2026 Qoder 高校创造力大赛", "", "tianchi")
    assert is_major("强网杯全国网络安全挑战赛", "", "ctftime")

    # 剔除：协会/研究会/报社/小公司办的项目赛、答题赛、个人办的 CTF
    assert not is_major("2026第七届大学生算法挑战赛", "中国机电一体化技术应用协会", "saikr")
    assert not is_major("第五届“数学周报”全国大学生数学建模大赛", "数学周报社", "saikr")
    assert not is_major("2026年高校大学生“工创杯”人工智能知识大赛", "中国商业技师协会", "saikr")
    assert not is_major("第四届大学生“中促杯”数据分析大赛", "华夏文化促进会文化产业工作委员会", "saikr")
    assert not is_major("Leo's 20th Birthday Bash", "SanguineChameleon", "ctftime")
    assert not is_major("小麦麦穗目标检测练手赛", "中国农业大学", "xfyun")   # 练手赛 → 低

    # 出表接线：默认开 only_major，关掉就放行
    minor = Competition(key="m:1", title="2026第七届大学生算法挑战赛",
                        organizer="中国机电一体化技术应用协会", platform="saikr",
                        deadline=(date.today() + timedelta(days=10)).isoformat())
    major = Competition(key="m:2", title="全国大学生计算机设计大赛", platform="saikr",
                        deadline=(date.today() + timedelta(days=10)).isoformat())
    kept, dropped = postprocess([minor, major], {})
    assert [c.key for c in kept] == ["m:2"]
    assert "非重点赛事" in {c.key: r for c, r in dropped}["m:1"]
    kept2, _ = postprocess([minor, major], {"only_major": False})
    assert {c.key for c in kept2} == {"m:1", "m:2"}


def test_academic_eval_filter():
    """学术会议的评测/打榜任务不是比赛（CCKS/CCL/Eval 打榜赛）。"""
    from src.official_registry import is_competition

    assert not is_competition("2026CCKS系列赛")
    assert not is_competition("2026CCL系列赛")
    assert not is_competition("CCL25-Eval 打榜赛系列赛")
    assert not is_competition("【打榜赛】CCL25-Eval 任务2：第三届汉语框架语义解析评测")
    # 不能误伤：CCF 系列、英文 Evaluation、正常赛事名
    assert is_competition("CCF大数据与计算智能大赛(BDCI)")
    assert is_competition("Evaluation of Clinical Models Challenge")
    assert is_competition("第十八届蓝桥杯全国大学生软件和信息技术大赛")


def test_collection_graduate_series_filters():
    """征集公告 / 研究生赛 / 平台系列活动 都不该进表。"""
    from src.official import is_competition, is_graduate_only, is_major
    from src.ai_discover import _link_acceptable

    # 征集类公告：是"征赛题/征项目"的通知，不是赛事本体
    assert not is_competition("第十八届中国大学生服务外包创新创业大赛赛题征集（含D赛道征集及招标）")
    assert not is_competition("第十一届“创客中国”…创新创业大赛（参赛项目征集）")
    # 正常赛事不受影响
    assert is_competition("第十九届“挑战杯”竞赛“揭榜挂帅”专项赛（擂台赛）")
    assert is_competition("第十八届蓝桥杯全国大学生软件和信息技术大赛")

    # 只招研究生的赛
    assert is_graduate_only("中国研究生网络安全创新大赛")
    assert is_graduate_only("中国研究生机器人创新设计大赛")
    assert not is_graduate_only("中国国际大学生创新大赛（2026）")
    assert not is_graduate_only("全国大学生数学建模竞赛（研究生组）")

    # 平台自营赛也要"像一场赛"：天池「Q力星期四」是系列活动
    assert not is_major("Q力星期四", "", "tianchi", "")
    assert is_major("2026 Qoder 高校创造力大赛", "", "tianchi", "")
    assert is_major("第二届国际工程智能大赛-工程智能图模CAD+赛道", "", "tianchi", "")

    # 报名链接：直播回放/聚合站首页不能当报名入口
    assert not _link_acceptable("https://www.52jingsai.com/", "https://www.52jingsai.com/")
    assert not _link_acceptable("https://wx.vzan.com/live/minivideo-487222", "https://www.cnsoftbei.com/")
    assert not _link_acceptable("http://www.fwwb.org.cn/video/play/7e4c", "http://www.fwwb.org.cn/")
    assert _link_acceptable("http://univ.ciciec.com/index.jsp", "http://univ.ciciec.com/")
    assert _link_acceptable("https://gd.moocollege.com/", "https://www.52jingsai.com/")


def test_build_site():
    import subprocess

    sys_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(_tmpdir("site"), "index.html")
    r = subprocess.run(
        [sys.executable, os.path.join(sys_path, "scripts", "build_site.py"),
         "--state", os.path.join(sys_path, "data", "state.json"), "--out", out],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    html = open(out, encoding="utf-8").read()
    assert "赛探" in html and "<script id=\"data\"" in html
    # 占位符全部替换、无待核实
    assert "__DATA__" not in html and "__SHEET_BTN__" not in html and "__UPDATED__" not in html
    import re
    m = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    data = json.loads(m.group(1).replace("<\\/", "</"))
    assert all(x["status"] in ("报名中", "进行中", "未开始") for x in data)
    assert all(x["rating"] in ("高", "中", "低") for x in data)
    assert len(html) < 500 * 1024  # 单文件别超过 Pages 轻松承载的范围


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    main()
