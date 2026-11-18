# 交接文档 —— 给接手的三位队友

> 状态时间：2026-11-18 · 截止 **11/29 23:59**（剩 11 天）
> 项目已选定公司：**NVDA + MSFT**

---

## 零、一分钟说明

这个仓库已经是一个**能跑通、能出报告、能自检**的流水线，不是脚手架。
输入一个美股代码，30 秒产出一份带证据链的 A4 研究报告。

**已经在 `examples/` 里的两份 PDF 就是它现在的产出**，请先打开看一眼，那是讨论的基准。

现在缺的不是技术，是两件**交付形态**的事：录像、以及报告正文素材。
（prompts 已于 11/18 全部外置到 `prompts/`，含一份模型实际收到消息的实录。）
谁负责哪块见第四节。

---

## 一、对照任务书：现在到哪了

| # | 要求 | 状态 | 备注 |
|---|---|---|---|
| 1 | 2–3 人组队（10/5 前） | 不可判 | 过程项，仓库看不出来 |
| 2 | 从名单选 2–3 家 | ✅ | NVDA + MSFT |
| 3 | 多步 LLM 代理 | ✅ | A 取数 → C 计算 → D 分析 → E 核验 |
| 4 | 工具/函数调用 | ✅ | 3 个工具，模型自主选择 |
| 5 | Yahoo 价格 + SEC 10-K/10-Q + 电话会 | 🟡 | 价格✅ 10-K✅ **10-Q❌ 电话会❌** |
| 6 | 近期 + 前瞻 | 🟡 | 近期扎实；前瞻仍是定性描述 |
| 7 | 源代码 + prompts | ✅ | 4 个 prompt 全部外置，另附 `00_prompt_transcript.md` 实录 |
| 8 | 每家公司 ≤10 页 A4 | ✅ | 各 5 页，已断言 |
| 9 | ≤10 分钟录像 | ❌ | **完全没开始** |
| 10 | 11/29 23:59 提交 | 在途 | |

**10 项里 4 项完成、3 项部分、2 项未开始、1 项不可判。**

---

## 二、已完成（可直接用，别再重写）

- **数据层**：SEC EDGAR companyfacts（10-K/20-F，自动处理标签换代）+ Yahoo 日线，磁盘缓存
- **工具层**：`get_price` / `get_financials` / `calculate_ratio`，统一返回信封，永不向模型抛异常
- **分析层**：JSON mode 结构化输出，字段固定
- **核验层**：V1–V8 八条，含退回重写与删句自愈
- **交付层**：Markdown + A4 PDF（页数断言）
- **7 个测试**：含"编造目标价必须被拦下"的反向用例
- **两份真实报告**：`examples/NVDA_*.pdf`、`examples/MSFT_*.pdf`

**历史上的坑已经填过，别再踩**（第六节）。

---

## 三、没做完的（按优先级）

| 优先级 | 任务 | 估时 | 为什么重要 |
|---|---|---|---|
| **P0** | 录像（脚本→录屏→剪辑） | 5h | 硬性交付物，0 进展 |
| ~~P0~~ | ~~prompts 外置~~ | 已完成 11/18 | 4 个文件 + 实录 |
| P1 | 10-K 正文摘录（风险因素/MD&A） | 6h | 唯一能实质提升 coverage 的 |
| P1 | 前瞻段落改造（用 capex/营收趋势推演，仍不给目标价） | 2h | 现在的前瞻最空 |
| P2 | 10-Q 季度数据 | 4h | 提升"近期"粒度 |
| P2 | 同行估值（NVDA vs MSFT 已可互比） | 4h | §6 目前只有单点 P/E |

**11 天 × 3 人 ≈ 45–60 人时，上面的 P0+P1 共 14h，有余量。不要贪多，先保 P0。**

---

## 四、分工建议

| 角色 | 负责 | 主要文件 | 交付 |
|---|---|---|---|
| **A 数据与工具** | 10-K 正文摘录、10-Q、同行估值 | `live/sources.py`、`live/tools.py` | 新增 1 个工具 + 报告 §3/§6 不再写 data unavailable |
| **B LLM 与分析** | 前瞻改造、文风、核验规则调优 | `prompts/`、`live/agents.py` | 前瞻有数据支撑、V8 误报率下降 |
| **C 报告与交付** | 录像、排版微调、提交包 | `live/report.py`、`live/pdf.py`、`run_batch.py` | ≤10 分钟成片 + 最终提交 zip |

**接口纪律（很重要）**

- `models.py` 是公共契约，**改之前先在群里说**，它一改会影响所有人。
- `validate_live` 是公共门禁，谁改代码谁跑测试，7 个必须全绿。
- 新功能加在 `live/` 子模块里，**不要动 `cli.py` 的参数语义**（录像脚本要按现成命令录）。

---

## 五、第一天怎么上手

```bash
pip install -r requirements.txt
cp .env.example .env               # 仓库里已带一个免费 key，可直接用
python check_api.py                # 三行 [OK] 才算配好
python -m company_research --ticker NVDA --as-of 2026-11-17 --mock-llm   # 先不花额度跑一遍
python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf        # 再跑真实版
```

打开 `outputs/NVDA/NVDA_2026-11-17_report.pdf`，对照 `examples/` 里那份，应该一致。

**测试**（没装 pytest 也能跑）：

```bash
python -m pytest                                   # 有 pytest
# 或者：
python -c "
import importlib,sys; sys.path.insert(0,'.')
ok=fail=0
for m in ['tests.test_live_core']:
    mod=importlib.import_module(m)
    for n in dir(mod):
        if n.startswith('test_'):
            try: getattr(mod,n)(); ok+=1
            except Exception as e: fail+=1; print('FAIL',n,e)
print(ok,'passed',fail,'failed')"
```

---

## 六、坑与红线（都是真踩过的）

### 0. 已经删掉的东西，不要"修复"回来

11/18 做了一次简化，删掉的是**两套并行路径里的旧那套**：

| 删掉的 | 原因 |
|---|---|
| `company_research/{analysis,metrics,pipeline,report,sources,validation}.py` | 只在 `--source fixture` 假数据模式下用，与 live 路径重复。两条路会让队友改错文件 |
| `company_research/fixtures/` | 假数据；真实数据 30 秒就能取到 |
| `tests/test_prototype.py`（3 个测试） | 测的是已删除的 fixture 路径 |
| `--source` 参数 | 只剩一条流水线，不需要选模式 |
| `outputs/*_report.html` | PDF 的中间产物，生成后自动删除 |

**离线能力没有丢**：`--mock-llm` 仍然用真实数据、只把叙述换成本地模板。
如果你发现别处的文档还写着 `--source fixture`，那是过期的，以 README 为准。

### 1. 不要用"第一个有数据的 XBRL 标签"

NVDA 的 `RevenueFromContractWithCustomer...` 只到 FY2022，近期改用 `Revenues`。
早期版本取第一个标签，**于是把四年前的财报当最新发出去，而且核验全绿**。
现在按"最新年份"选标签，并有 `STALE` 护栏（早于 550 天直接报错）。**改 `sources.py` 时别退回旧逻辑。**

### 2. 不要给目标价

模型第一版写了 "could reach $400"，被 V6 拦下。**这是设计，不是误伤。**
前瞻只能写条件（"如果毛利率维持、capex 继续扩张，则…"），不能写价位。

### 3. 页数是硬上限

≤10 页 A4。V7 会数页数，超了直接 FAIL。加内容时注意——

### 4. 删句机制会让报告变短

核验不过会删掉含未核实数字的句子（manifest 里记 `redacted_sentences`）。
这让准确性很高，但**会让前瞻部分变空**——正是第三节 P1 要解决的问题。

### 4.5 默认模型与降级链

默认 `glm-4.7-flash`（免费、会推理、单公司约 2–3 分钟）。高峰期它会返回 429，
`.env` 里 `LLM_FALLBACK_MODELS=glm-4-flash-250414,glm-z1-flash` 会自动接住，manifest 的 `llm.served_by` 会记录
实际应答的模型。**如果演示时嫌慢，把 `LLM_MODEL` 临时改回 `glm-4-flash`（30 秒出报告）。**

### 5. 密钥

本仓库**故意提交了 `.env`**，里面是免费额度账号的 key，团队成员直接 clone 就能跑，不用各自申请。
这是有意的选择：账号没有余额、只有免费额度，最坏情况是被刷完额度。
**若 key 泄漏到公开仓库并被人滥用**，去 open.bigmodel.cn 控制台重置，然后更新 `.env` 即可，代码不用动。
其他凭据（`*.key`、`*.pem`、`secrets.json`）仍然不入库。

### 6. 环境

- 本机没装 LibreOffice；PDF 依赖 **Chrome/Edge** 无头打印。
- 在受限沙箱（如 DSH）里 Chrome 起不来（要命名管道）。**正常终端没问题。**
- 如果没有浏览器：`--pdf` 会降级成 warning，Markdown 仍然生成。

---

## 七、要扩展时怎么改

### 换/加公司

`--tickers` 直接换。**但先确认它向 SEC 报 10-K 或 20-F**：

```bash
python -m company_research --ticker PLTR --as-of 2026-11-17 --mock-llm
```

报 `NO_DATA` 就是没有年度 XBRL（A 股、韩股、台股、只报 10-Q 的公司都属于这类）。
要覆盖亚洲公司必须新增数据适配器：在 `live/sources.py` 加一个类，产出同样的 `Evidence`，
再在 `tools.py` 里分流。**估 6–8h，11 天内不建议做。**

### 加一个工具

1. `live/tools.py` 的 `SPECS` 里加函数规格（name / description / parameters）
2. `Toolbox` 里加实现，返回统一信封 `{ok, data, evidence, error}`
3. 在 `prompts/10_tool_agent.md` 里告诉模型什么时候用它

### 改报告版式

`live/report.py` 管内容结构，`live/pdf.py` 的 `CSS` 管排版（A4、字号、表格边框）。
改完记得跑一次 `--pdf` 看页数有没有涨。

---

## 八、提交前检查清单

- [ ] `examples/` 里是**最新**的两份报告（重跑一次覆盖）
- [ ] 7 个测试全绿
- [ ] `git status` 里没有 `outputs/`、`cache/`（`.env` 是有意提交的）
- [ ] `git grep -i "sk-[A-Za-z0-9]"` 只命中 `.env` 这一处（其他库的 key 不应出现）
- [ ] `prompts/` 里 4 个文件齐全（含 README 索引）
- [ ] 录像 ≤10 分钟，能播放，有真实运行画面
- [ ] README 里的命令**照着敲一遍**能跑通（不要只写不试）
- [ ] 两份 PDF 页数 ≤10（当前各 5 页）

---

## 九、十秒速查

| 我想… | 命令 |
|---|---|
| 跑一家 | `python -m company_research --ticker NVDA --as-of 2026-11-17 --pdf` |
| 跑两家 | `python run_batch.py --tickers NVDA,MSFT --as-of 2026-11-17 --pdf` |
| 不花额度 | 加 `--mock-llm` |
| 查 key | `python check_api.py` |
| 看产出 | `outputs/<TICKER>/` |
| 看样例 | `examples/` |

---

## 十、一句话

> 数据是真的（SEC + Yahoo），数是我们自己算的，模型只负责解释；它想编数字，代码会拦。
> **剩下 11 天要补的是录像、正文素材和 prompts 收尾，不是重写。**
