# ELEC7082 小组项目原型 —— 中文说明

> 面向队友 · 读完这一篇就能跑起来、看懂、接着改
> 最后更新：2026-11-06 · 状态：**可运行的垂直切片**，不是完整交付物

---

## 一、这个原型是什么

一句话：**输入一个美股代码，输出一份带证据链的研究报告。**

```
AAPL  →  SEC 真实年报（10-K/20-F）+ 真实收盘价
      →  LLM 自己决定调用哪些工具去取数（真实 function calling）
      →  模型只看得到取回来的数字，做结构化分析
      →  代码逐条核验：引用存在吗？比率能重算吗？数字编了吗？
      →  不通过就退回重写；再不过就删掉那句话
      →  Markdown 研究报告（每个数字挂着证据 ID）
```

跑一家公司约 **32 秒**，成本约 **0 元**（智谱 GLM-4-Flash 免费额度）。

**它已经解决的问题**：真实数据接入、工具调用、结构化输出、幻觉拦截、可复现（点对点时间正确）。
**它还没解决的问题**：多公司循环、A4 排版与页数控制、10-K 正文摘录、同行估值。见第九节。

---

## 二、为什么这样设计（对应课程要求）

课程要求（Lecture 1 第 6 页 + 附录 B）：

| 要求 | 本原型怎么落实 |
|---|---|
| 多步 LLM 代理 | Data → Analysis → Writer 三段，不是一次问答 |
| 工具/函数调用 | 3 个工具，模型自己选；工具执行在代码里，不在模型里 |
| Yahoo Finance 价格 + SEC 申报文件 | 两路真实数据源，都带 URL 与披露日期 |
| 分析近期与前瞻 | 财务趋势（历史）+ 情景/催化剂（前瞻）分开写 |
| 报告质量：准确性/覆盖度/引用 | V1–V6 六层自动核验，引用可回溯到 accession 号 |

课程反复强调的一条：**"让 LLM 用工具取真实数据，而不是编造数字"**。
本原型不是"提示词里叮嘱一下"，而是**用代码强制**：数字不在证据库里，报告就出不来。

---

## 三、30 秒跑起来

### 3.1 安装

```bash
cd prototype
pip install -r requirements.txt          # 只有一个依赖：requests
```

### 3.2 配一个免费的 LLM key（二选一）

**方案 A：智谱 GLM-4-Flash（推荐，免费、国内直连）**

1. 打开 https://open.bigmodel.cn 注册
2. 控制台 → API Keys → 新建，复制形如 `xxxxxxxx.yyyyyyyy` 的 key
3. 复制配置模板并填入：

```bash
cp .env.example .env       # Windows: copy .env.example .env
# 编辑 .env，把 LLM_API_KEY= 后面填上
```

**方案 B：没有 key 也能跑**（数据仍真实，只把叙述换成本地模板）

```bash
python -m company_research --ticker AAPL --as-of 2026-11-05 --source live --mock-llm
```

### 3.3 先自检，再跑

```bash
python check_api.py
```

输出三行 `[OK]` 就说明都通了：

```
[OK]   chat        -> 'OK'
[OK]   tool_calls  -> get_price({"ticker": "AAPL"})
[OK]   json_mode   -> {"a": 1}
```

### 3.4 跑真公司

```bash
python -m company_research --ticker AAPL --as-of 2026-11-05 --source live
```

产出：

```
outputs/20261106T113309_AAPL/
├── AAPL_2026-11-05_report.md      ← 报告
└── AAPL_2026-11-05_research.json  ← 结构化结果 + 运行清单 + 核验记录
```

不想跑也能看效果：`examples/AAPL_2026-11-05_report.md`（今天真实跑出来的）。

---

## 四、三种运行模式

```bash
# ① 离线（旧骨架，不联网、不用 key）—— 用来测报告模板与核验逻辑
python -m company_research --ticker DEMO --as-of 2024-12-31

# ② 真实（新链路）—— 日常用这个
python -m company_research --ticker AAPL --as-of 2026-11-05 --source live

# ③ 真实数据 + 模板叙述 —— 断网/额度用完时的兜底
python -m company_research --ticker AAPL --as-of 2026-11-05 --source live --mock-llm
```

**`--as-of` 是"数据截止日"，不是"今天"。**
只使用 `filed <= as_of` 的申报文件和 `日期 <= as_of` 的收盘价 —— 这样同一个 `as_of` 重跑，
结果一致，且不会偷看未来数据。写报告、答辩时都能对得上。

---

## 五、一次运行发生了什么

```
                    ┌─────────────────────────────────────────┐
   命令行参数        │ 阶段 A：工具调用（真实 function calling） │
   ticker, as_of ──▶│  模型看到 3 个工具规格，自己决定调谁      │
                    └───────────────┬─────────────────────────┘
                                    ▼
                    ┌─────────────────────────────────────────┐
                    │ 阶段 B：取数                              │
                    │  SEC companyfacts API → 年度财务 + 股本   │
                    │  Yahoo chart API → 收盘价/成交量/52周区间 │
                    │  全部转成 Evidence（含 URL、披露日、期间）│
                    └───────────────┬─────────────────────────┘
                                    ▼
                    ┌─────────────────────────────────────────┐
                    │ 阶段 C：代码算指标                        │
                    │  营收增速、毛利率、营业/净利率、FCF、     │
                    │  capex 强度、市值、P/E —— 全部 Decimal    │
                    └───────────────┬─────────────────────────┘
                                    ▼
                    ┌─────────────────────────────────────────┐
                    │ 阶段 D：结构化分析（JSON mode）           │
                    │  注入数据块 + 可用证据 ID，要求严格 schema │
                    └───────────────┬─────────────────────────┘
                                    ▼
                    ┌─────────────────────────────────────────┐
                    │ 阶段 E：核验 V1–V6                       │
                    │  不过 → 带错误清单退回重写（1 轮）        │
                    │  再不过 → 删除含未核实数字的句子          │
                    └───────────────┬─────────────────────────┘
                                    ▼
                              报告 + JSON + manifest
```

**关键设计**：阶段 C 的指标由代码算，模型**永远不参与计算**；
阶段 D 的模型只能引用阶段 B 产出的证据 ID，写了别的 ID 直接判失败。

---

## 六、目录与代码地图

```
prototype/
├── README.md                    英文说明（架构、测试、设计取舍）
├── README_zh.md                 本文件
├── requirements.txt             只有一个依赖：requests
├── .env.example                 配置模板（复制成 .env）
├── .gitignore                   已排除 .env / outputs / cache
├── check_api.py                 30 秒自检：key、工具调用、JSON 模式
├── run_batch.py                 一次跑多家公司（多公司里程碑的起点）
├── examples/                    跑出来的样例，给没配环境的人看
│
├── company_research/            主包
│   ├── models.py                ★ 公共契约：Evidence / Metric / Snapshot
│   ├── metrics.py               旧骨架：离线模式的指标
│   ├── validation.py            旧骨架：离线模式的核验
│   ├── report.py                旧骨架：离线模式的报告
│   ├── sources.py               旧骨架：fixture 数据源
│   ├── pipeline.py              旧骨架：离线流水线
│   ├── cli.py                   ★ 命令行入口（分派 fixture / live）
│   ├── fixtures/                离线测试用的假数据
│   └── live/                    ★ 新链路，今天写的都在这里
│       ├── sources.py           ★ 唯一联网层：SEC EDGAR + Yahoo
│       ├── tools.py             ★ 3 个工具 + 统一返回信封
│       ├── llm.py               ★ OpenAI 兼容客户端（可换 5 家）
│       ├── agents.py            ★ 编排 + V1–V6 核验 + 重写/删句
│       ├── report.py            ★ 11 段报告渲染
│       └── prompts/
│           ├── system_analyst.md  分析阶段 system prompt（有规则编号）
│           └── tool_agent.md      取数阶段 system prompt
│
└── tests/
    ├── test_prototype.py        离线端到端
    └── test_live_core.py        指标数学 + 四种核验拦截
```

**要改东西，先看这张表找位置：**

| 你想做的事 | 改哪个文件 |
|---|---|
| 加一个数据源（如东财、akshare） | `live/sources.py`，返回 `Evidence` |
| 加一个工具给模型用 | `live/tools.py` 的 `SPECS` + `Toolbox.call` |
| 改分析逻辑/文风 | `live/prompts/system_analyst.md` |
| 改报告版式 | `live/report.py` |
| 加一条核验规则 | `live/agents.py` 的 `validate_live` |
| 换模型供应商 | 只改 `.env`，不动代码 |
| 改公共数据结构 | `models.py`（会影响所有人，先商量） |

---

## 七、核心机制：六层核验（项目最值钱的部分）

模型会编数字，这是常识。本原型的立场是：**不靠提示词祈祷，靠代码拦截。**

| 编号 | 检查什么 | 实际抓到过 |
|---|---|---|
| **V1** | 引用的证据 ID 是否存在 | 伪造 ID；**跨公司引用泄漏**（MSFT 报告里出现 AAPL 的 ID） |
| **V2** | 指标挂的证据 ID 是否存在 | 缺失科目导致的空引用 |
| **V3** | 用证据里的**原始值重算**比率，误差 >1e-6 就失败 | 被篡改的指标 |
| **V4** | 免责声明是否存在 | — |
| **V5** | 正文里的数字能否在数据块里找到 | 营业利润率 33.0% 被写成 33.1% |
| **V6** | **美元金额与百分比是否落在数据范围内** | 编造目标价 `$400`、`$320-$360` |

**核验不过怎么办（两层自愈）**

1. **退回重写**：把错误清单连同原 JSON 发给模型，要求只修错的地方（1 轮）；
2. **还不过就删句**：把含未核实数字的句子整句删掉，删除句数写进 `warnings` 和 manifest。

所以报告的 §11 有时会看到 `WARN redacted N sentence(s)` —— 那不是 bug，
是"宁可少说一句，也不让编造的数字进交付物"。

### 证据 ID 规则

```
{TICKER}-{来源}-{期间}-{字段}
AAPL-SEC-FY2026-REV      2026 财年收入（来自 10-K）
AAPL-SEC-FY2026-GP       毛利
AAPL-SEC-FY2026-OPINC    营业利润
AAPL-SEC-FY2026-NI       净利润
AAPL-SEC-FY2026-OCF      经营现金流
AAPL-SEC-FY2026-CAPEX    资本开支
AAPL-SEC-SHARES          流通股本
AAPL-YF-20261105-CLOSE   2026-11-05 收盘价
```

**为什么不用 `E001` 这种序号**：序号是数组位置，中间插一条数据，后面全部错位，
而且 `[E001]` 标在成交量上也照样通过校验。语义化 ID 换数据不变、肉眼可读、跨公司不冲突。

---

## 八、怎么调用它（三种方式）

### 8.1 命令行（最常用）

```bash
python -m company_research --ticker AAPL --as-of 2026-11-05 --source live
```

参数：

| 参数 | 说明 |
|---|---|
| `--ticker` | 股票代码，美股 |
| `--as-of` | 数据截止日，`YYYY-MM-DD` |
| `--source` | `fixture`（离线假数据）或 `live`（真实） |
| `--output-dir` | 输出目录，默认 `outputs/<run_id>/` |
| `--mock-llm` | 跳过 LLM，用确定性模板叙述（数据仍真实） |

退出码：`0` 核验通过；`1` 核验失败（报告仍会写出来，§11 会列出错误）；`2` 数据源或 key 出问题。

### 8.2 在 Python 里调用

```python
from company_research.live import run, llm

llm.load_dotenv(".env")                     # 读 key
result = run("AAPL", "2026-11-05")          # 或 run(..., mock=True)

print(result.validation["ok"])
print(result.report_path)
print(result.manifest["duration_s"])
```

### 8.3 批量跑多家（`run_batch.py`）

```bash
python run_batch.py --tickers AAPL,MSFT,NVDA --as-of 2026-11-05
```

它会逐家跑、打印一张汇总表（核验状态、耗时、修复轮次、删除句数），
**这是"多公司"里程碑的起点**，后面接名单就是换个参数。

---

## 九、当前边界（别踩）

### 9.1 支持 / 不支持

| 状态 | 公司 |
|---|---|
| ✅ 已实测通过 | AAPL、MSFT、NVDA、TSLA |
| ⚠️ 数据可用但未重测 | JPM、LLY、AMD、BABA（20-F）、PDD（20-F） |
| ❌ 不支持 | **XOM**（只披露 10-Q，没有年度 XBRL）、**TSM**（非美元口径）、港股代码（SEC 无记录） |

**这意味着**：如果教师名单里出现非美股或非年度申报的公司，数据层要加班。
名单到手后第一件事：**逐家用 `--source live` 试一遍**，别等到最后一周。

### 9.2 功能缺口

| 缺口 | 影响 | 估时 |
|---|---|---|
| 单公司 → 多公司（含对比） | 交付要求 2–3 家 | 3h |
| Markdown → A4 PDF + 页数断言 | 交付要求每份 ≤10 页 | 8h |
| 10-K 正文摘录（风险因素/MD&A） | §3 现在只能写 "data unavailable" | 6h |
| 电话会记录 | 同上 | 4h |
| 同行估值对比 | §6 现在只有单个 P/E | 4h |
| LLM 响应缓存（字节级重跑一致） | "可复现"目前只靠 as_of 过滤 | 3h |
| 文风 | GLM-4-Flash 偏空泛，靠 prompts 迭代 | 持续 |

合计约 **28 小时**。这也是建议**只做 2 家**的量化理由。

---

## 十、后续改进方向（按优先级）

**P0 — 不做就交不了差**
1. **多公司流水线**：`run_batch.py` 已经打好底，加"每家公司一份报告 + 汇总页"。
2. **A4 排版与页数断言**：Markdown → HTML(CSS `@page A4`) → PDF，
   在 `validate_live` 加一条"页数 ≤ 10"的硬检查。**页数是硬上限，超了就是违规。**
3. **名单验证脚本**：名单一到，10 家公司 5 分钟内跑完，输出"哪几家能取到数据"。

**P1 — 决定分数上限**
4. **10-K 正文**：SEC 全文检索接口（`efts.sec.gov`）取 1–2 段风险因素/MD&A，
   接进 `get_filing_excerpt` 工具。这一段能救活报告 §3 和 §8（现在这两节最空）。
5. **同行估值**：同行业 3 家公司的 P/E、EV/EBITDA 对照表。
6. **prompts 迭代**：现阶段文风偏空泛，重点是把"每段必须有一个水平值 + 一个变化 + 一个可证伪的推断"落到实处。

**P2 — 加分项**
7. 电话会记录（若找不到免费源，如实写 `data unavailable` 并说明）。
8. LLM 响应缓存，做到同参数字节级重跑。
9. 报告图表（营收/利润率 3 年柱状图），注意标注时间范围、单位、来源。

---

## 十一、三人怎么分工

| 角色 | 负责 | 文件 |
|---|---|---|
| **A 数据与工具** | 多公司、名单验证、10-K 正文、缓存、失败降级 | `live/sources.py`、`live/tools.py`、`run_batch.py` |
| **B LLM 与分析** | prompts、结构化输出、核验规则扩展、幻觉防御 | `live/prompts/`、`live/agents.py` |
| **C 报告与交付** | A4 排版、页数控制、图表、录像、提交包 | `live/report.py`、排版脚本 |

`validate_live` 是**公共门禁**：谁改代码谁跑 `python -m pytest`，8 个测试必须全绿。

---

## 十二、常见问题

**Q：`AUTH: 缺少环境变量 LLM_API_KEY`**
没配 `.env`。复制 `.env.example` 为 `.env` 并填 key；或加 `--mock-llm` 先看效果。

**Q：`TOOL_CALLS 没有调用工具`（check_api 的第二项是 WARN）**
换的模型不支持 function calling。换 GLM-4-Flash / Gemini / DeepSeek，别用纯文本模型。

**Q：某家公司报 `NO_DATA`**
说明它没有年度 XBRL 数据（例如只报 10-Q 的能源/工业公司，或非美股）。
这是数据边界，不是代码 bug。换一家或按第九节扩展数据层。

**Q：报告里出现 `data unavailable`**
这是**正确行为**。原型被设计成宁可承认缺失，也不拿模型记忆编。
答辩时这可以当加分项讲。

**Q：`validation: FAIL` 但报告已经生成了**
失败的报告会照样写出来，§11 会列出每条错误。`exit code 1` 便于脚本判断。

**Q：能换 OpenAI / Claude 吗**
能，只改 `.env` 的 `LLM_BASE_URL` 和 `LLM_MODEL`（OpenAI 兼容端点即可），代码不动。

**Q：`outputs/` 写不进去**
某些受限环境会有权限问题，加 `--output-dir 别的目录` 即可。

---

## 十三、提交到 GitHub 前检查

- [ ] `.env` 没有进仓库：`git status` 里看不到它，`.gitignore` 已包含
- [ ] 没有硬编码 key：`git grep -i "sk-\|api_key=\|Bearer "`
- [ ] `outputs/`、`cache/`、`__pycache__/` 没进仓库（`.gitignore` 已包含）
- [ ] 8 个测试全绿：`python -m pytest`
- [ ] `examples/` 里有至少一份样例报告，方便别人不配环境也能看

---

## 十四、一句话总结给队友

> 数据是真的（SEC + Yahoo），数是我们自己算的，模型只负责解释。
> 它想编数字，代码会拦；拦不住就删那句话。
> **现在缺的是多公司、排版和正文素材，不是可行性。**
