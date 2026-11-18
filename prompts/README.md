# 提示词索引

交付物里的"prompts"就是这三个文件加一份 schema 定义。改任何一个，报告 manifest 里的版本号都会自动跟着变（内容是 SHA-1 哈希前 8 位）。

| 文件 | 阶段 | 送到哪里 | 版本（哈希） | 改它会影响什么 |
|---|---|---|---|---|
| `10_tool_agent.md` | 阶段 A 取数 | `agents.gather()` 的 system message | `3afe075e` | 模型是否愿意调工具、调几个、失败后怎么办 |
| `20_analyst_system.md` | 阶段 D 分析 | `agents.analyze()` 的 system message | `af02d650` | 文风、引用规则、防幻觉红线、段落结构 |
| `30_output_schema.md` | 阶段 D 分析 | 同一次调用的 user message 末尾 | 见下 | 输出字段结构；改了会影响报告渲染 |
| `40_repair.md` | 阶段 E 自愈 | 核验失败后的重写指令 | 见下 | 模型纠错时的行为 |

> `30_output_schema` 与 `40_repair` 目前仍内联在 `company_research/live/agents.py`
> （`SCHEMA_HINT` 常量与 `analyze(..., errors=...)` 里的文案）。
> **这是已知的待办**：把它们外置成文件，让 4 个 prompt 完全可独立评审。

## 设计原则

1. **一条规则一句话，编号可引用。** 核验报错时能直接说"违反第 3 条"。
2. **禁止 > 建议。** "NEVER write [ID1, ID2]" 比 "建议一个括号写一个 ID" 有效得多。
3. **给结构范例，不给真数字。** 范例用 `<FY_value>` 占位，避免模型照抄数字。
4. **明确"没有数据时该说什么"。** 模型在没数据时最容易被逼出幻觉，所以要给它一个体面的出口。
