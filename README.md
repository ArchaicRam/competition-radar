# 竞赛情报监控 · 大学生计算机竞赛聚合推送

面向高校计算机社团项目部：**每天自动扫描各平台"正在进行/即将开始"的计算机类竞赛**，
发现新比赛就推送到飞书群，并自动维护一份 CSV 台账。

覆盖：阿里云天池、DataFountain、牛客、科大讯飞 AI 开发者大赛、Kaggle、赛氪
（企业/政府主办的赛事为主，不是蓝桥杯那种大众榜）。

---

## 快速开始

```bash
# 1. 复制配置模板（config.json 含飞书 Webhook 密钥，不会入库）
copy config.example.json config.json
# Linux/macOS: cp config.example.json config.json

# 2. 编辑 config.json，把 feishu_webhook 换成你飞书群的机器人地址
#    （飞书群 -> 设置 -> 群机器人 -> 添加机器人 -> 自定义机器人 -> 复制 Webhook）

# 3. 先试跑（只打印，不推送、不改状态）
python run_daily.py --dry-run

# 4. 发一条测试消息到飞书群，确认机器人通了
python run_daily.py --test-notify

# 5. 正式跑一次（抓取 -> 增量对比 -> 推送 -> 落库 -> 导出 CSV）
python run_daily.py --export-csv
```

> 只依赖 Python 标准库，无需 pip install（`requirements.txt` 仅备参考）。

---

## 配置说明（config.json）

| 字段 | 说明 |
|---|---|
| `feishu_webhook` | 飞书群机器人 Webhook（必填，否则不会推送） |
| `feishu_secret` | 机器人创建时若勾选"签名校验"，填这里的密钥（不勾就留空） |
| `sources` | 启用的平台列表：`tianchi, datafountain, nowcoder, xfyun, kaggle, ctftime, saikr` |
| `digest_when_no_new` | `false` 且未开表格推送时，当天没有新比赛也发一条"今日无新" |
| `send_table_daily` | `true`（默认）：每天发一张**情报日报卡片**（摘要+今日新增+即将截止+数据来源） |
| `max_table_rows` | 保留兼容字段（新版卡片不再用大表格，明细都在 Excel 里） |
| `excel_file` | Excel 台账输出路径（默认 `data/competitions.xlsx`） |
| `excel_link` | 可选：Excel 的在线下载链接（如 GitHub raw 链接），配置后在卡片里显示可点链接 |
| `feishu_sheet_url` | 可选：**飞书在线表格** URL，配置后每天自动同步到该表，卡片里显示"查看在线表格"链接 |
| `lark_profile` | lark-cli 的应用 profile 名（默认 `jingsai`，即"赛探"应用） |
| `own_school` | 自己学校的名字（如 `"XX大学"`）。留空 = 所有"校内赛/校级分赛/考点预报名"一律剔除；填了则**本校**校赛保留 |
| `only_major` | `true`（默认）：只收"官方认证 / 部委（尤其工信部）支持 / 行业认可度高"的重点赛事；小协会、研究会、报社办的项目赛不进表 |
| `ai_research` | `true`：官网抓不到正文的重点赛事（SPA/反爬），让 LLM 回忆官网、再由代码验活，补一条"指路行" |
| `watch_competitions` | 点名要盯的重点赛事名列表，如 `["全国先进计算技术创新大赛"]`（配合 `ai_research`） |
| `ai_research_max` | 单轮最多补查几个（默认 8，防止 LLM 推理把 CI 超时吃光） |
| `saikr_pages` | 赛氪**每个类目**翻几页（默认 3，某页全是历史赛事会提前停） |
| `saikr_class_ids` | 赛氪类目白名单，默认 `1|2|4|5|6|34|1006`（数学建模/程序设计/机器人/电子自动化/计算机&信息技术/大数据/AI） |
| `official_keywords` | 可选：覆盖"教育部认定赛事"识别关键词（默认内置常见 A 类赛事名单） |
| `llm_api_key` | **OpenAI 兼容**的 LLM API Key（当前用 `tokenrhythm.studio` 网关，见下） |
| `llm_base_url` | 默认 `https://tokenrhythm.studio/v1`（**要带 `/v1`**；换成 DeepSeek 官方则填 `https://api.deepseek.com`，不要带 `/v1`）。换服务商时 **base_url 和 model 必须一起改**，只改 key 会 404 |
| `llm_model` | 默认 `deepseek-flash`（该网关另有 `deepseek-v4-pro-0813` / `glm-5.3` / `kimi-k3` 等）。推理模型会先输出思维链，`llm_max_tokens` 需留足 |
| `ai_discover` | `true`：启用"AI 情报员"，扫描 `seed_sources` 非接口型来源 |
| `ai_digest` | `true`：启用"AI 今日看点"，卡片里多一段当日解读 |
| `seed_sources` | AI 情报员的种子源列表 `[{"name":"站点名","url":"页面地址"}]`，可随意增删（官网公告/聚合站/揭榜挂帅页/高校就业网都行） |
| `max_items_per_push` | 单次推送最多列出的比赛数 |
| `deadline_alert_days` | 截止日期在 N 天内的比赛会加"⏰x天后截止"标记 |
| `data_file` | 增量状态文件（默认 `data/state.json`，需要入库以便跨天去重） |
| `kaggle_username` / `kaggle_key` | Kaggle 账号（见下文 Kaggle 说明），也可用环境变量 |

环境变量可覆盖部分配置（方便 GitHub Actions 免配置文件）：

- `FEISHU_WEBHOOK`、`FEISHU_SECRET`、`SOURCES`、`DATA_FILE`、`HTTP_TIMEOUT`
- `KAGGLE_USERNAME`、`KAGGLE_KEY`、`LLM_API_KEY`

---

## 命令行

```bash
python run_daily.py                  # 完整运行（每天发比赛总览卡片）
python run_daily.py --dry-run        # 只打印，不推送不改状态
python run_daily.py --test-notify    # 飞书测试消息
python run_daily.py --demo           # 发一张演示卡片（含高亮/官方赛事/即将截止示例）
python run_daily.py --reset          # 清空"已见"记录，下次全部视为新比赛
python run_daily.py --sources tianchi,datafountain   # 只抓指定平台
python run_daily.py --export-csv     # 导出台账 data/competitions.csv（Excel 可开）
```

## 每日推送长什么样

每天发一张**情报日报卡片** + 同步**飞书在线表格** + 生成**本地 Excel 台账**：

- 表头：`📡 赛探 · 情报日报（今日新增 N）`，有新比赛时表头变红
- 摘要：共 N 场进行中 ｜ 教育部认定赛事 X 场 ｜ 今日新增 M
- **今日新增**：红色加粗清单（带报名链接）
- **即将截止**：N 天内截止的比赛清单（⏰x天后）
- **数据来源**：天池 / DataFountain / 牛客 / 讯飞 / Kaggle 各自的来源地址
- **在线表格**：卡片底部"📊 查看在线表格"可点链接（配了 `feishu_sheet_url` 时）

### 飞书在线表格（推荐，群成员点开即看）

配置 `feishu_sheet_url` 后，每次运行自动把全部比赛同步到飞书电子表格：
- 列：类别 / **含金量** / 赛名 / 主办方 / 类型 / 开始日期 / 截止日期 / 阶段 / 奖金 / 来源 / 链接
- **含金量**：高=红、中=橙、低=绿（条件格式自动上色）；
  AI 发现条目由 AI 评级，其余按主办方/名称规则推算
- 官方赛事在前、同一主办方聚合、按截止日期排序
- **今日新增行红底红字**，次日同步时自动清除旧高亮
- 表头加粗、列宽已优化；组织内成员有链接即可查看

**前置**：需要 lark-cli（`npx @larksuite/cli@latest install`）和飞书应用 profile
（`lark-cli config init --app-id <ID> --app-secret-stdin --name <profile>`），
应用需开通 sheets/drive 权限。同步用 bot 身份，无需登录。
> 注：同步时会清空并重写表格内容（`+cells-clear` 属高风险写操作，
> 已获用户授权自动带 `--yes`，仅作用于本系统的总览表）。

### Excel 台账说明（data/competitions.xlsx）

- 列：**类别 / 赛名 / 主办方 / 类型 / 开始日期 / 截止日期 / 阶段 / 奖金 / 来源 / 链接**
- **今日新增行红底红字**，次日自动恢复普通样式
- **教育部认定赛事**比赛的"类别"单元格黄底标注，且**排在表格最前**
- 同一主办方的比赛**聚合在一起**（主办方名称做了归一化，如去掉"有限公司"后缀）
- 第二张 sheet"数据来源"记录各平台来源地址与更新说明
- 排序规则：教育部认定赛事优先 → 同一主办方聚合 → 截止日期升序

### AI 模块（可选，需配置 llm_api_key）

配置 DeepSeek API Key 后启用两个能力：

1. **AI 情报员（ai_discover）**：固定平台接口覆盖不到的来源——企业官网公告、
   黑客松页面、揭榜挂帅/众包平台、赛事聚合站、高校就业网——靠 AI 从页面文本里
   提炼比赛/需求征集（标题/主办方/类型/截止/奖励/链接/含金量），并入总表，
   "来源"列标注 **AI发现·站点名**（建议人工复核后再报名，AI 线索不承担权威性）。
   - **阶段核实**：阶段不确定的条目会再抓一次详情页让 AI 复核当前阶段，
     页面明确写"已结束"的直接剔除；阶段列只输出报名中/进行中/未开始等具体状态，
     绝不出现"待核实"。核实失败的条目保留并按兜底规则标注。
   - **含金量为"低"（纯商业营销、野鸡主办方、割韭菜类）直接过滤**，不入表；
     答题/知识竞赛类（如"XX知识竞赛"）由本地规则硬过滤，不依赖 AI 判断；
     "付费参赛"本身不作为低含金量依据（蓝桥杯等正规赛也收费）
   - 报名链接优先匹配页面内的真实公告页（锚点匹配），不再是聚合站首页
   - 种子源在 `seed_sources` 里随意增删，任何能打开的公告页都能当种子。
2. **AI 今日看点（ai_digest）**：每天把当日新增写成 ≤130 字的"今日看点"
   （最值得关注的、类型分布、给社团的建议），显示在卡片顶部。
3. **AI 补查（ai_research，需 llm_api_key）**：有些**很重要的官网抓不到正文**
   （纯 JS 渲染的 SPA、WAF 拦截），例如：
   全国先进计算技术创新大赛（ac-innovation.com，正文 8 个字符）、蓝桥杯（dasai.lanqiao.cn）、
   百度之星（star.baidu.com）、系统能力大赛（compiler.educg.net）、CCF（ccf.org.cn）。
   这些种子每天空跑。现在的做法是：
   - 抓不到正文的种子 + `watch_competitions` 里点名的赛事，交给 LLM 回忆官网与主办方；
   - **LLM 只负责"想起来"，代码负责验真**：真的 GET 一次那个 URL，HTTP 200 且页面里
     确实出现赛事名（原文或 `<title>`）才收，验不过直接丢；
   - 补出来的行标"来源 = AI补查"、"依据"列写明"官网正文抓不到、链接已验活、报名时间以官网为准"，
     **绝不写 LLM 报的日期**（那等于拿猜测当情报）。

> **只收重点赛事（only_major，默认开）**：总览表只放「高教学会目录内 / 部委（尤其工信部）支持 /
> 权威学会 / 头部企业 / 平台自营赛」，小协会、研究会、报社办的项目赛一律不进表
> ——它们大多是靠报名费活着，报了也没用。自己学校的校赛用 `own_school` 单独放行。

> 抓取依然全在本地/CI 执行；LLM 只负责"读页面+提炼"和"写看点"两件事。
> AI 发现的结果是线索，不是权威信息，报名前请以原链接页面为准。

## 网页版总览（GitHub Pages）

每天扫描完成后自动生成静态网站并发布到 **https://archaicram.github.io/competition-radar/**：

- 深色单页站，赛事按 **报名中 / 进行中 / 未开始** 分组，卡片带截止倒计时徽标
- 按 **类别 / 含金量 / 来源 / 今日新增** 一键筛选，支持名称/主办方搜索
- 顶部统计：总场数、今日新增、7 天内截止、官方赛事数
- 数据与飞书表格同源同口径（同一份 `data/state.json`），公开只读、无任何密钥

本地预览：`python scripts/build_site.py` 然后用浏览器打开 `site/index.html`（单文件，双击即可）。

## 权威竞赛目录与来源清单

**"教育部认可"的权威依据**是 [中国高等教育学会](https://www.cahe.edu.cn) 每年发布的
《全国普通高校大学生竞赛分析报告》竞赛目录（2025 版共 **84 项**主目录 + 34 项观察目录，
可在各高校教务处网站检索"全国普通高校大学生竞赛目录"获取最新版，
汇总页示例见 [锦州医科大学教务处整理](https://jwc.jzmu.edu.cn/info/1207/2099.htm)）。

其中计算机/信息类相关的官方赛事官网（已配置为 AI 情报员种子源，`config.json` 可增删）：

| 赛事 | 官网 | 说明 |
|---|---|---|
| 中国国际大学生创新大赛（原"互联网+"） | [cy.ncss.cn](https://cy.ncss.cn/) | 目录第 1 项，教育部等主办 |
| "挑战杯"课外学术科技作品/创业计划 | [tiaozhanbei.net](http://www.tiaozhanbei.net/) | 含"揭榜挂帅"擂台赛（需求征集类） |
| 中国大学生计算机设计大赛 | [jsjds.blcu.edu.cn](http://jsjds.blcu.edu.cn/) | 目录第 25 项 |
| 中国高校计算机大赛（C4） | [c4best.cn](http://www.c4best.cn/) | 天梯/大数据/移动应用/网络技术/AI 创意五赛道 |
| 蓝桥杯软件和信息技术人才大赛 | [dasai.lanqiao.cn](https://dasai.lanqiao.cn/) | 每年 10 月左右开报名 |
| 服务外包创新创业大赛 | [fwwb.org.cn](http://www.fwwb.org.cn/) | 企业命题（含"计算机委托"性质的需求发布） |
| 全国大学生信息安全竞赛 | [ciscn.cn](http://www.ciscn.cn/) | 网络安全方向 CTF |
| 计算机系统能力大赛（CCF） | [compiler.educg.net](https://compiler.educg.net/) | 编译/OS/数据库等系统方向 |
| 中国研究生创新实践系列大赛 | [cpipc.acge.org.cn](https://cpipc.acge.org.cn/) | 研电赛/研数模/AI 创新赛等（研究生） |
| CCF 中国计算机学会 | [ccf.org.cn](https://www.ccf.org.cn/) | CCF BDCI 大数据竞赛、CSP 认证等 |
| 百度之星 | [star.baidu.com](https://star.baidu.com/) | 老牌程序设计大赛 |
| 开源之夏 | [summer-ospp.ac.cn](https://summer-ospp.ac.cn/) | 中科院软件所，开源项目/社区编程活动 |

**"计算机委托"类（需求征集/揭榜挂帅/项目招募）**的主要入口：

- 挑战杯"揭榜挂帅"擂台赛（[2026.tiaozhanbei.net](https://2026.tiaozhanbei.net/)，企业发榜、学生揭榜）
- 中国创新挑战赛（科技部火炬中心，"揭榜比拼"解决企业技术需求，各地科技厅/科技大市场发布需求）
- 服务外包大赛企业命题（fwwb.org.cn 赛题均为真实企业需求）
- 开源之夏/GSoC 等开源社区的项目招募（导师制，"委托开发"性质）

### 网络安全专项来源

**CTF 赛事**走正式抓取器（`ctftime` 平台，CTFtime 官方 API，无需 LLM）：
全球日历一站覆盖，国内权威赛（强网杯、XCTF 联盟分站赛 SCTF/SUCTF/ACTF 等）
登记后自动进表，"含金量"默认为中、标题命中国内权威安全赛的为高。

**国内官方/部委级安全赛事**（已配为 AI 情报员种子源）：

| 赛事 | 官网 | 说明 |
|---|---|---|
| 长城杯·信息安全铁人三项赛 | [ccb.itsec.gov.cn](https://ccb.itsec.gov.cn/) | 国家网信/安全部门指导，线上初赛+分赛区+决赛 |
| 网鼎杯网络安全大赛 | [wangdingcup.com](https://wangdingcup.com/) | 号称"网络安全奥运会"，规模最大 |
| 全国大学生信息安全竞赛（CISCN） | [ciscn.cn](http://www.ciscn.cn/) | 教育部目录内高校安全赛事（学校组队报名） |
| XCTF 国际联赛 | [xctf.org.cn](http://www.xctf.org.cn/) | 亚洲最大网络攻防联赛，对标 DEF CON |
| 数据安全职业技能竞赛 | [js.afdata.org.cn](https://js.afdata.org.cn/) | 全国行业职业技能竞赛 |
| 数字中国创新大赛·数字安全赛道 | [szzg.gov.cn](https://www.szzg.gov.cn/) | 网络安全+数据安全双方向 |
| 工业信息安全技能大赛 | 工信部国家工业信息安全发展研究中心主办 | 工控/车联网安全（官网随届次变化，AI 情报员从资讯站捕获） |
| 看雪 KCTF | [kanxue.com](https://www.kanxue.com/) | 老牌攻防对抗赛 |

**安全资讯站**（赛讯/报名通知常在这里首发）：FreeBuf、安全客。

**"安全委托"类**（众测/SRC，真实企业漏洞赏金需求）：
补天漏洞响应平台（[butian.net](https://www.butian.net/)）、漏洞盒子（[vulbox.com](https://www.vulbox.com/)）；
国际平台 HackerOne / Bugcrowd 可按需自行加进 `seed_sources`。
这类是"企业委托安全测试"性质的持续需求，不是一次性比赛，报名前注意平台规则与合规要求。

> 这些来源走的是 AI 情报员通道（每天抓首页 → LLM 提炼），发现条目标"AI发现·站点名"，
> 报名前请以官网原文为准。想再加来源：往 `config.json` 的 `seed_sources` 里添一行即可。

## 数据质量自检

每次扫描会对数据做校验，异常行直接拦截并记日志（不会进表）：
- 标题为空、日期格式异常、占位日期（1999/1970 等）
- 开始时间晚于截止时间（数据错误）
- 牛客 OJ 赛显示到分钟（如 `08-17 13:00 - 17:00`），避免"同一天还显示未开始"的困惑

---

## 各平台支持情况

| 平台 | 数据来源 | 说明 |
|---|---|---|
| **天池** tianchi.aliyun.com | 官方接口 `GET /v3/proxy/competition/api/race/page` | 需先访问页面拿 cookie + CSRF 头；数据中心 IP 可能被 403 拦截，拦截时自动跳过不报错 |
| **DataFountain** datafountain.cn | 官方接口 `/api/competitions` | 稳定 |
| **科大讯飞** challenge.xfyun.cn | 官方接口 `/2020/ai-contest/api/contests/contests-list` | 稳定，含全部赛事 |
| **Kaggle** kaggle.com | 官方 API v1 `/api/v1/competitions/list` | **需要 Kaggle 账号**：kaggle.com -> Settings -> API -> Create New Token，把 username/key 填入配置；未配置则自动跳过 |
| **牛客** nowcoder.com | 全网 OJ 比赛日历官方接口 `/acm/calendar/contest` | 稳定；含牛客周赛/挑战赛 + AtCoder/Codeforces/LeetCode 等算法赛 |
| **CTFtime** ctftime.org | 官方 API `/api/v1/events` | 全球 CTF 赛事日历（含国内强网杯/XCTF 分站赛等登记赛事）；deadline 为比赛结束日，报名以官网为准 |
| **赛氪** saikr.com | 官方接口 `GET apiv4buffer.saikr.com/api/pc/contest/lists` | **按类目分别翻页**（7 个技术类，每类最多 3 页，某页全是历史赛事即停）。接口按报名截止倒序，所以单类第 1 页就是在办赛事；把 7 类塞进一次查询会被 60 条截断丢掉尾部类目（实测少 6 场） |

### 飞书机器人怎么建（不需要在开放平台发布任何版本）

> 我们用是飞书**群机器人（自定义机器人 Webhook）**，不是开放平台的企业自建应用，
> 所以**没有"发布版本"这回事**：不用建应用、不用申请权限、不用审核。

1. 打开你的飞书群 -> 右上角"设置" -> **群机器人** -> **添加机器人**
2. 选 **自定义机器人** -> 起个名字（如"竞赛情报"）-> 创建
3. 创建时有三项安全设置：
   - **自定义关键词**：可以不设；若设了，推送文本必须包含该关键词（建议设"竞赛情报"）
   - **签名校验**：可以不勾；若勾了，把"密钥"填进 `config.json` 的 `feishu_secret`（代码已支持加签）
   - **IP 白名单**：本机跑就填本机公网 IP；用 GitHub Actions 就别设（服务器 IP 会变）
4. 复制 Webhook 地址（形如 `https://open.feishu.cn/open-apis/bot/v2/hook/xxx`），粘进 `config.json`
5. `python run_daily.py --test-notify` 验证

---

## 定时任务（两种任选其一）

### 方式 A：GitHub Actions（推荐，不用一直开电脑）

> GitHub Actions **不是云服务器**：它是免费的计划任务，每天到点临时开一台虚拟机
> 跑完即销毁，不常驻、不收费、不用运维。云服务器（VPS）是常驻机器，要花钱买，
> 对本项目属于杀鸡用牛刀。

**一键配置**：在 PowerShell 中运行（会自动装 GitHub CLI、登录、建私有仓库、推送、配 Secrets）：

```powershell
powershell -ExecutionPolicy Bypass -File D:\find_competition\setup_github.ps1
```

脚本会自动从本地配置读取飞书 Webhook、DeepSeek Key、飞书应用 ID/Secret 等，
写入仓库 Secrets（`config.json` 等敏感文件不会入库）。
配置完成后到仓库 Actions 页手动触发一次 `daily-competition-scan` 验证，
之后每天 06:00 自动运行（含 AI 情报员与在线表格同步，你的电脑关机也能跑）。

1. 把本项目推到 GitHub 仓库（`data/` 目录会跟着走，它是增量去重的依据）
2. 仓库 Settings -> Secrets and variables -> Actions，添加：
   - `FEISHU_WEBHOOK` = 你的 Webhook
   - （可选）`KAGGLE_USERNAME` / `KAGGLE_KEY`
3. 完成。每天北京时间 06:00 自动扫描，新比赛推送到飞书群，
   并把 `data/state.json`、`data/competitions.csv` 自动提交回仓库。

> 也可以手动触发：Actions 页面 -> "daily-competition-scan" -> Run workflow。

### 方式 B：Windows 任务计划程序（本机跑）

**命令行一键创建（推荐）**：打开 PowerShell（不用管理员），粘贴执行：

```powershell
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"D:\find_competition\run_daily.ps1`""
$trigger = New-ScheduledTaskTrigger -Daily -At 06:00
Register-ScheduledTask -TaskName "竞赛情报-每日扫描" -Action $action -Trigger $trigger -Description "每天6:00扫描竞赛并推送飞书" -Force
```

验证：`Get-ScheduledTask -TaskName "竞赛情报-每日扫描"`；删除：`Unregister-ScheduledTask -TaskName "竞赛情报-每日扫描" -Confirm:$false`

**或用图形界面**：
1. `Win+R` 输入 `taskschd.msc` 打开任务计划程序
2. 创建任务 -> 触发器：每天 06:00 -> 操作：启动程序
   - 程序：`powershell.exe`
   - 参数：`-ExecutionPolicy Bypass -File "D:\find_competition\run_daily.ps1"`
3. 日志写在 `logs\daily.log`，方便排查

---

## 数据与增量逻辑

- `data/state.json`：所有见过的比赛（按 `平台:ID` 去重）。
  每次运行对比本次抓取结果，**只推送"新出现"的比赛**；
  截止/奖金/状态有变化的比赛会以"🔄 有更新"单独列出。
- `data/competitions.csv`：全部已知比赛台账，按截止日期排序，
  Excel/WPS 直接打开（UTF-8 BOM）。

---

## 扩展新平台

1. 在 `src/fetchers/` 下新建 `xxx.py`，继承 `BaseFetcher`，实现 `fetch()` 返回 `Competition` 列表
2. 在 `src/fetchers/__init__.py` 的注册表里加上 `"xxx": XxxFetcher`
3. 把 `xxx` 加进 `config.json` 的 `sources`

字段约定见 `src/models.py`；抓取失败抛异常即可，runner 会统一记录；
不想报错想跳过时抛 `FetcherSkip`。

---

## 已知限制

- 天池反爬较严：在云服务器/数据中心 IP 上可能 403（自动跳过、不算失败），家庭宽带一般正常
- Kaggle 需要账号配置；不配就自动跳过
- **赛氪接口随平台改版可能失效**；其内容以数学建模/英语/创新创业等综合竞赛为主，含金量参差，
  由 `only_major`（默认开）统一把关，只留权威学会/部委/大厂那部分
- **飞书"自定义机器人"（webhook）不能直接发送文件**（API 实测 `msg type file not support`）。
  已用**飞书在线表格 + 卡片链接**方案替代（群成员点链接查看/筛选/排序），
  本地 Excel 台账仍每日生成；若确实需要把文件发进群，需走自建应用上传文件接口
- 平台改版可能导致个别抓取器失效，`--dry-run` 可快速自检
- 首次运行会把当前所有进行中的比赛视为"新比赛"（数量较多属正常），之后只推增量
- 本工具聚焦"企业/官方平台发布的竞赛"，教育部认定赛事（蓝桥杯等）建议另外
  关注学校教务处通知（那些本来就是通过学校渠道发布的）

