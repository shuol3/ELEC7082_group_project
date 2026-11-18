# ELEC7082 小组项目 —— 中文说明

> 读完这一篇就能跑起来、看懂、接着改。项目背景与分工见 [HANDOFF.md](HANDOFF.md)。

---

## 一、这是什么

**输入一个美股代码，输出一份带证据链的 A4 研究报告。** 约 30 秒，成本 0 元（GLM-4-Flash 免费额度）。

```
NVDA ──▶ 模型自己决定调哪些工具 ──▶ SEC 年报 + Yahoo 行情
     ──▶ 代码算比率（模型不参与计算）
     ──▶ 模型输出结构化分析（每个数字带证据 ID）
     ──▶ 七层核验：引用存在吗？比率能重算吗？数字编了吗？页数超了吗？
     ──▶ Markdown + A4 PDF
```

当前状态：**NVDA 与 MSFT 两份报告已生成**，各 5 页 A4，全部核验通过。
样例见 `examples/`（不用配环境也能打开）。

## 二、为什么不是"让 GPT 写篇报告"

| 风险 | 处理方式 |
|---|---|
| 模型编造数字 | 每个数字必须能追溯到带 URL、期间、申报日的证据记录 |
| 模型乱引用 | V1/V2 查 ID 是否存在；V3 用原始证据重算比率，误差 >1e-6 就拒绝 |
| 模型编目标价 | V6 拒绝任何超出数据范围的 `$` / `%` 数字 |
| 把几年前财年当最新 | 时效护栏：最新年度比 `as_of` 早 550 天以上直接报错 |
| 报告超页数 | A4 导出时断言 ≤10 页（V7） |

核验不过会退回模型重写一轮；仍不过就**删掉含未核实数字的句子**并记数。
这条流水线不会输出无法追溯的数字。

## 三、30 秒跑起来

```bash
pip install -r requirements.txt

# 1) key 已经在 .env 里（仓库自带，免费额度账号），clone 下来即可用
#    想换自己的：编辑 .env 的 LLM_API_KEY

# 2) 自检：key、工具调用、JSON 模式三项
python check_api.py

# 3) 跑一家
python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf
```

> **关于 API key**：本项目**故意把 `.env` 一起提交**。原因是这个账号没有余额、只有免费额度，
> 团队共用最省事——clone 下来不用配置就能跑。
> 如果 key 被滥用，去 open.bigmodel.cn 控制台重置并更新 `.env` 即可，代码不用改。
> 其他凭据（`*.key`、`*.pem`、`secrets.json`）仍然不入库。

产出在 `outputs/NVDA/`：`_report.md`、`_report.pdf`、`_research.json`。

**默认模型是 `glm-4.7-flash`**（免费）。它在高峰期会返回 429，所以 `.env` 里配了降级链
`LLM_FALLBACK_MODELS=glm-4-flash`：主模型重试耗尽后自动换下一个，manifest 里会记 `served_by`。
代价是慢一些（单家公司约 2–3 分钟，`glm-4-flash` 约 30 秒）。

**没有 key 也能跑**（数据仍真实，只把叙述换成本地模板）：

```bash
python -m company_research --ticker NVDA --as-of 2026-11-17 --mock-llm
```

批量：

```bash
python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17 --pdf
```

`--as-of` 是**数据截止日**：只用 `filed <= as_of` 的申报和该日期之前的收盘价，
所以同一个 `as_of` 重跑结果一致，也不会偷看未来数据。

## 四、一次运行发生了什么

```
阶段 A  工具调用     模型看到 3 个工具规格，自己决定调 get_price / get_financials
阶段 B  取数         SEC companyfacts（10-K/20-F）+ Yahoo chart API → 全部转成 Evidence
阶段 C  算指标       营收增速、毛利率、营业/净利率、FCF、capex 强度、市值、P/E（Decimal，可复现）
阶段 D  结构化分析   注入数据块 + 可用证据 ID，JSON mode 输出固定 schema
阶段 E  核验 V1–V8   不过 → 带错误清单退回重写（1 轮）→ 仍不过 → 删句
阶段 F  渲染         Markdown → A4 PDF，页数断言（V7）
```

**关键**：阶段 C 的比率永远是代码算的，模型只负责解释；阶段 D 的模型只能引用阶段 B 产出的 ID。

## 五、七层核验

| 编号 | 检查 | 抓过什么 |
|---|---|---|
| V1 | 引用的证据 ID 是否存在 | 伪造 ID；跨公司引用泄漏 |
| V2 | 指标挂的证据是否存在 | 缺失科目导致的空引用 |
| V3 | 用证据原始值重算比率 | 被篡改的指标 |
| V4 | 免责声明是否存在 | — |
| V5 | 正文数字能否在数据块或派生值里找到 | 33.0% 被写成 33.1% |
| V6 | 金额/百分比/基点是否可由数据重算 | 编造目标价 `$400`；错误 bps |
| V7 | PDF 页数 ≤10 | — |
| V8 | **方向一致性**：说"改善"但实际下降 | "margin expanded" 而毛利率实跌 392bps |

> **允许派生数字**：模型可以自己算差额、增速、利润率和 bps 变动，只要校验器能重算出来。
> 这是为了让报告有分析、而不是复述表格；预测值和目标价仍然禁止。

## 六、目录与"我该改哪个文件"

```
prompts/                    ★ 交付物里的 prompts，四个文件
  ├── 10_tool_agent.md      取数阶段的 system prompt
  ├── 20_analyst_system.md  分析阶段的 system prompt（红线都在这）
  └── README.md             索引、版本哈希、设计原则
company_research/
  ├── models.py             Evidence / Metric 公共契约
  ├── cli.py                命令行入口
  └── live/
      ├── sources.py        唯一联网层：SEC EDGAR + Yahoo
      ├── tools.py          3 个工具 + 统一返回信封
      ├── llm.py            OpenAI 兼容客户端（换供应商只改 .env）
      ├── agents.py         编排 + V1–V8 + 重写/删句
      ├── report.py         11 段报告渲染
      └── pdf.py            A4 排版 + 页数断言
tests/                      7 个测试
examples/                   NVDA / MSFT 的真实产物（PDF + MD）
check_api.py                30 秒能力自检
run_batch.py                批量跑
```

| 你想做的事 | 改哪里 |
|---|---|
| 加数据源（东财、akshare） | `live/sources.py`，返回 `Evidence` |
| 加工具给模型用 | `live/tools.py` 的 `SPECS` + `Toolbox.call` |
| 改文风 / 加规则 | `prompts/20_analyst_system.md` |
| 改报告版式 / 页面 | `live/report.py`、`live/pdf.py` 的 CSS |
| 加一条核验 | `live/agents.py` 的 `validate_live` |
| 换模型 | 只改 `.env`（`LLM_BASE_URL` / `LLM_MODEL`） |
| 跑更多公司 | `run_batch.py` 换 `--tickers` |

## 七、边界（别踩）

| 状态 | 公司 |
|---|---|
| ✅ 已验证 | NVDA、MSFT（各 5 页 A4） |
| ✅ 数据可用 | AAPL、CSCO、PLTR |
| ❌ 不支持 | A 股、韩股、台股、东证代码 —— 它们不向 SEC 申报年度 XBRL |

**不支持的原因不是 bug，是数据源边界。** 要覆盖亚洲公司必须新增数据适配器（东财/akshare），
详见 HANDOFF.md 的"如果要换公司"一节。

## 八、常见问题

**`AUTH: 缺少环境变量 LLM_API_KEY`** → 没配 `.env`；或先用 `--mock-llm` 看效果。

**`NO_DATA`** → 该公司没有年度 XBRL（只报 10-Q，或非美股）。换一家。

**`STALE`** → 最新年度比 `as_of` 早 550 天以上，通常是公司停止用该标签申报。**这是保护，不是故障。**

**`V7 PDF 未生成`** → 没装 Chrome/Edge，或沙箱不允许启动浏览器。Markdown 仍然会生成。

**报告里出现 `data unavailable`** → 正确行为。宁可承认缺失，也不拿模型记忆编。这在答辩时是加分项。

**测试怎么跑** → 有 pytest 就 `python -m pytest`；没有就直接调用测试函数（见 HANDOFF.md）。
