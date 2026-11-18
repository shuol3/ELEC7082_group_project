"""编排层：Data -> Analysis -> Writer，外加确定性核验。

阶段 A：LLM 通过工具调用自己取数（真实 function calling）
阶段 B：把取到的数据 + 预计算指标 + 可用证据 ID 注入，要求严格 JSON 输出
阶段 C：代码校验（引用存在性、指标可重算、免责声明），再渲染报告
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from ..models import Evidence, Metric
from . import llm, report
from . import tools as tools_mod

ROOT = Path(__file__).resolve().parents[2]
PROMPT_DIR = Path(__file__).resolve().parents[2] / "prompts"

SCHEMA_HINT = """{
  "summary": "string, <=120 words, executive summary with citations",
  "confidence": "high|medium|low",
  "company_overview": "string, business and industry positioning with citations",
  "business_drivers": [{"text": "string with citation", "evidence": ["ID"]}],
  "price_comment": "string, interpretation of price/volume with citation",
  "financial_comment": "string, interpretation of the trend table with citations",
  "valuation": "string, valuation view with citation, or 'data unavailable'",
  "scenarios": {"bull": "string", "base": "string", "bear": "string"},
  "catalysts": [{"text": "string", "horizon": "0-6m|6-18m", "evidence": ["ID"]}],
  "risks": [{"text": "string", "type": "business|financial|regulatory|data", "evidence": ["ID"]}],
  "missing_data": ["string"]
}"""


def _read_prompt(name: str) -> str:
    path = PROMPT_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"找不到提示词文件 {path}（应在仓库根的 prompts/ 目录）")
    return path.read_text(encoding="utf-8")


def _prompt_version(name: str) -> str:
    """用内容哈希当版本号。改了 prompt，manifest 里的版本会跟着变，
    报告里"我用了 v1 提示词"这句话才是可验证的。"""
    path = PROMPT_DIR / name
    if not path.exists():
        return "missing"
    return hashlib.sha1(path.read_bytes()).hexdigest()[:8]


# ------------------------------------------------------------------ 指标计算


def _d(x):
    try:
        return Decimal(str(x))
    except Exception:
        return None


def _ratio(name, num, den, period, formula, eids, unit="ratio") -> Metric:
    eids = tuple(x for x in eids if x)          # 缺失科目的 evidence id 是 None，必须剔除
    n, dn = _d(num), _d(den)
    if n is None or dn is None or dn == 0:
        return Metric(name, None, unit, period, formula, eids, "missing")
    return Metric(name, n / dn, unit, period, formula, eids)


def compute_metrics(sec, price) -> list[Metric]:
    cur, prev = sec.periods[0], sec.periods[1]
    p, q = cur["period"], prev["period"]
    e = lambda slot, k: slot.get(f"{k}__eid")
    out: list[Metric] = []

    out.append(_ratio("revenue_growth", _d(cur["revenue"]) - _d(prev["revenue"]), prev["revenue"], p,
                      "(revenue_t - revenue_t-1) / revenue_t-1", [e(cur, "revenue"), e(prev, "revenue")]))
    out.append(_ratio("gross_margin", cur.get("gross_profit"), cur["revenue"], p,
                      "gross profit / revenue", [e(cur, "gross_profit"), e(cur, "revenue")]))
    out.append(_ratio("operating_margin", cur.get("operating_income"), cur["revenue"], p,
                      "operating income / revenue", [e(cur, "operating_income"), e(cur, "revenue")]))
    out.append(_ratio("net_margin", cur.get("net_income"), cur["revenue"], p,
                      "net income / revenue", [e(cur, "net_income"), e(cur, "revenue")]))
    out.append(_ratio("capex_intensity", cur.get("capex"), cur["revenue"], p,
                      "capital expenditure / revenue", [e(cur, "capex"), e(cur, "revenue")]))

    fcf = (_d(cur["operating_cash_flow"]) - _d(cur["capex"])) if (cur.get("operating_cash_flow") and cur.get("capex")) else None
    out.append(Metric("free_cash_flow", fcf, "USD", p, "operating cash flow - capex",
                      tuple(x for x in (e(cur, "operating_cash_flow"), e(cur, "capex")) if x),
                      "available" if fcf is not None else "missing"))
    out.append(_ratio("fcf_margin", fcf, cur["revenue"], p, "free cash flow / revenue",
                      [e(cur, "operating_cash_flow"), e(cur, "capex"), e(cur, "revenue")]))

    if sec.shares_outstanding and price and price.currency == getattr(sec, "currency", "USD"):
        mc = _d(price.price) * _d(sec.shares_outstanding)
        out.append(Metric("market_cap", mc, "USD", price.as_of_used, "price x shares outstanding",
                          tuple(x for x in (sec.shares_evidence_id, price.evidence[0].evidence_id) if x), "available"))
        out.append(_ratio("pe_ttm", mc, cur.get("net_income"), p, "market cap / net income",
                          [sec.shares_evidence_id, e(cur, "net_income"), price.evidence[0].evidence_id]))
    return out


# ------------------------------------------------------------------ 阶段 A


def gather(cfg, ticker: str, as_of: str, box: tools_mod.Toolbox) -> list[dict]:
    """真实 function calling：让模型自己决定调哪个工具。"""
    msgs = [
        {"role": "system", "content": _read_prompt("10_tool_agent.md")},
        {"role": "user", "content": f"Ticker: {ticker.upper()}. As-of date: {as_of}. Collect the data now."},
    ]
    trace: list[dict] = []
    for _ in range(4):
        msg = llm.chat(cfg, msgs, tools=tools_mod.SPECS)
        calls = msg.get("tool_calls") or []
        if not calls:
            break
        msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for tc in calls:
            fn = tc.get("function", {}).get("name", "")
            try:
                args = json.loads(tc.get("function", {}).get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            res = box.call(fn, args)
            trace.append({"tool": fn, "args": args, "ok": res["ok"],
                          "error": (res.get("error") or {}).get("code")})
            msgs.append({"role": "tool", "tool_call_id": tc.get("id", ""),
                         "content": json.dumps(res, default=str)[:6000]})
    return trace


# ------------------------------------------------------------------ 阶段 B


def _derived_block(sec, price) -> dict:
    """把模型该算但常常算不出来的派生值，先由代码算好塞进 DATA。

    这不是替模型思考，而是把"可复现的算术"从模型手里拿走——
    模型负责解释这些数字的含义，而不是决定它们是多少。
    """
    years = sec.periods
    margins = []
    for slot in years:
        m = _margins(slot)
        ocf, capex = slot.get("operating_cash_flow"), slot.get("capex")
        fcf = (ocf - capex) if isinstance(ocf, (int, float)) and isinstance(capex, (int, float)) else None
        margins.append({
            "period": slot["period"],
            "gross_margin": m.get("gross_profit"),
            "operating_margin": m.get("operating_income"),
            "net_margin": m.get("net_income"),
            "fcf": fcf,
            "fcf_margin": (fcf / slot["revenue"]) if fcf is not None and slot.get("revenue") else None,
            "capex_intensity": m.get("capex"),
        })

    yoy = []
    for cur, prev in zip(years[:-1], years[1:]):
        for k in MONEY_FIELDS:
            a, b = cur.get(k), prev.get(k)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b:
                yoy.append({"field": k, "from": prev["period"], "to": cur["period"],
                            "delta_usd": a - b, "delta_pct": (a - b) / b})
    bps = []
    for newer, older in zip(margins[:-1], margins[1:]):
        for k in ("gross_margin", "operating_margin", "net_margin", "fcf_margin", "capex_intensity"):
            a, b = newer.get(k), older.get(k)
            if a is not None and b is not None:
                bps.append({"field": k, "from": older["period"], "to": newer["period"],
                            "change_bps": (a - b) * 10000})
    return {"margins_by_year": margins, "yoy_changes": yoy, "margin_changes_bps": bps,
            "note": "Pre-computed for you. Quote these directly; do not re-derive by hand."}


def _data_block(ticker, as_of, box, metrics) -> dict:
    fused = box.fused()
    fused["ticker"] = ticker.upper()
    fused["metrics"] = [
        {"name": m.name, "value": (float(m.value) if m.value is not None else None),
         "unit": m.unit, "period": m.period, "formula": m.formula, "evidence_ids": list(m.evidence_ids)}
        for m in metrics
    ]
    fused["derived"] = _derived_block(box._sec, box._price)
    fused["provided_evidence_ids"] = [ev.evidence_id for ev in box.all_evidence()]
    fused["note"] = ("All monetary values are raw USD. Ratios are fractions (0.488 = 48.8%). "
                     "Cite only provided_evidence_ids. You MAY compute derived figures "
                     "(differences, growth rates, margins, bps changes) from these values — "
                     "the validator recomputes them and rejects anything it cannot reproduce.")
    return fused


def _clean_citations(obj):
    """把模型常见的重复引用 [X]. [X] 折叠成 [X]，只做显示清洁，不改语义。"""
    if isinstance(obj, str):
        s = re.sub(r"\[([A-Z0-9\-]+)\]\s*\.?\s*\[\1\]", r"[\1]", obj)
        return re.sub(r"\[([A-Z0-9\-]+)\]\s+\[\1\]", r"[\1]", s)
    if isinstance(obj, list):
        return [_clean_citations(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _clean_citations(v) for k, v in obj.items()}
    return obj


def analyze(cfg, ticker, as_of, box, metrics, previous: dict | None = None,
            errors: list[str] | None = None) -> dict:
    block = _data_block(ticker, as_of, box, metrics)
    user = (
        "DATA BLOCK (authoritative — every number you may use is here):\n"
        + json.dumps(block, indent=2, default=str)
        + "\n\nReturn JSON with exactly these keys:\n" + SCHEMA_HINT
    )
    msgs = [{"role": "system", "content": _read_prompt("20_analyst_system.md")},
            {"role": "user", "content": user}]
    if previous is not None:
        msgs += [
            {"role": "assistant", "content": json.dumps(previous, ensure_ascii=False)},
            {"role": "user", "content":
                "The validator REJECTED that answer with these errors:\n- "
                + "\n- ".join(errors or [])
                + "\n\nRewrite the full JSON. Fix every listed error. Remove or rephrase any figure "
                  "that is not in the DATA block. Do not introduce new numbers. Keep the parts that "
                  "passed unchanged."},
        ]
    try:
        msg = llm.chat(cfg, msgs, response_format={"type": "json_object"})
    except llm.LLMError as exc:
        if exc.code != "BAD_REQUEST":  # 部分供应商不认 response_format
            raise
        msg = llm.chat(cfg, msgs)
    return _clean_citations(llm.parse_json_content(msg.get("content", "")))


# ------------------------------------------------------------------ 阶段 C


BRACKET_RE = re.compile(r"[\[<]([^\]>]+)[\]>]")
ID_RE = re.compile(r"[A-Z]{1,6}(?:-[A-Z0-9]+)+")


def _cited_ids(text: str) -> list[str]:
    """抽取所有引用 ID。必须支持 [ID1, ID2] 合并写法与 <ID> 尖括号写法，
    否则模型换个括号就能绕过核验（实测 GLM 会写成 <NVDA-YF-...>）。"""
    out: list[str] = []
    for group in BRACKET_RE.findall(text):
        for token in group.split(","):
            token = token.strip()
            if ID_RE.fullmatch(token):
                out.append(token)
    return out


MONEY_FIELDS = ("revenue", "gross_profit", "operating_income", "net_income",
                "operating_cash_flow", "capex")
MARGIN_FIELDS = ("gross_profit", "operating_income", "net_income",
                 "operating_cash_flow", "capex")


def _margins(slot: dict) -> dict[str, float]:
    """某个财年的各项比率（分母都是营收）。"""
    r = slot.get("revenue")
    if not isinstance(r, (int, float)) or not r:
        return {}
    return {k: float(slot[k]) / float(r) for k in MARGIN_FIELDS
            if isinstance(slot.get(k), (int, float))}


def _bounds(sec, price, metrics):
    """允许出现的 金额 / 百分比 / 基点 三个集合。

    放行三类数字：
      1) 报表原始值（各科目各年度）
      2) 由原始值算出的派生值——同科目跨期的差额与增速、同年度的各项比率、比率的基点变动
      3) 代码预计算好的指标
    不放行：预测值。预测属于 assumption，不能当事实写进正文。

    早期版本只放行第 3 类，导致模型无法做任何算术（"营收增加 62.7 亿"都会被删）。
    """
    unit_scale = {"T": 1e12, "B": 1e9, "M": 1e6, "": 1.0}

    series: dict[str, list[float]] = {k: [] for k in MONEY_FIELDS}
    for slot in sec.periods:
        for k in MONEY_FIELDS:
            v = slot.get(k)
            if isinstance(v, (int, float)):
                series[k].append(float(v))

    money: set[float] = {v for vs in series.values() for v in vs}
    pct: set[float] = set()
    bps: set[float] = set()

    # 同科目跨期：差额与同比增速
    for vs in series.values():
        for a, b in zip(vs[:-1], vs[1:]):
            d = a - b
            money.add(abs(d))
            if b:
                g = d / b * 100
                pct.update({g, abs(g)})

    # 每个年度的各项比率（毛利率、净利率、FCF 率…）及其跨年基点变动
    per_year = [_margins(s) for s in sec.periods]
    for m in per_year:
        pct.update(m.values())
        pct.update({v * 100 for v in m.values()})
    for newer, older in zip(per_year[:-1], per_year[1:]):
        for k, v in newer.items():
            if k in older:
                bps.add(abs(v - older[k]) * 10000)

    # 代码预计算的指标
    money |= {float(m.value) for m in metrics if m.unit == "USD" and m.value is not None}
    pre = [float(m.value) for m in metrics
           if m.unit == "ratio" and m.value is not None and abs(float(m.value)) < 10]
    pct |= {v * 100 for v in pre}

    # 价格与市值
    money |= {float(v) for v in (price.price, price.high_52w, price.low_52w) if v}
    if price.change_30d is not None:
        pct.add(price.change_30d * 100)
        bps.add(abs(price.change_30d) * 10000)

    return money, pct, bps, unit_scale


def _num_ok(value: float, allowed, tol_abs: float, tol_rel: float) -> bool:
    return any(abs(value - a) <= max(abs(a) * tol_rel, tol_abs) for a in allowed)


def _sentence_supported(sentence: str, money, pct, bps, unit_scale) -> bool:
    for mo in re.finditer(r"\$\s?([\d,]+(?:\.\d+)?)\s?([TBM])?", sentence):
        base = float(mo.group(1).replace(",", ""))
        suffix = mo.group(2)
        cands = [base * unit_scale[suffix]] if suffix else [base * s for s in (1.0, 1e3, 1e6, 1e9, 1e12)]
        if not any(_num_ok(c, money, 1.0, 0.01) for c in cands):
            return False
    for mo in re.finditer(r"([-−]?[\d.]+)\s?%", sentence):
        try:
            p = float(mo.group(1).replace("−", "-"))
        except ValueError:
            continue
        if not _num_ok(p, pct, 0.2, 0.01):
            return False
    for mo in re.finditer(r"([-−]?[\d,.]+)\s?(bps|basis points)", sentence, re.I):
        try:
            b = float(mo.group(1).replace(",", "").replace("−", "-"))
        except ValueError:
            continue
        if not _num_ok(abs(b), bps, 1.0, 0.02):
            return False
    return True


def redact(analysis, sec, price, metrics):
    """最后一层防线：删掉含未核实数字的句子，而不是让它们进报告。

    宁可少说一句，也不能让编造的数字出现在交付物里。
    """
    money, pct, bps, unit_scale = _bounds(sec, price, metrics)
    removed = [0]

    def fix(text: str) -> str:
        if not isinstance(text, str):
            return text
        keep = []
        for s in re.split(r"(?<=[.!?])\s+", text):
            if _sentence_supported(s, money, pct, bps, unit_scale):
                keep.append(s)
            else:
                removed[0] += 1
        return " ".join(keep).strip() or "data unavailable"

    def walk(obj):
        if isinstance(obj, str):
            return fix(obj)
        if isinstance(obj, list):
            return [walk(x) for x in obj]
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                out[k] = walk(v) if k != "missing_data" else v
            return out
        return obj

    return walk(analysis), removed[0]


def validate_live(sec, price, metrics, analysis: dict, text: str) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    ids = {ev.evidence_id: ev.value for ev in sec.evidence + price.evidence}

    # V1 引用必须存在
    for tag in set(_cited_ids(text)):
        if tag not in ids:
            errors.append(f"V1 report cites unknown evidence [{tag}]")

    # V2 指标引用的证据必须存在
    for m in metrics:
        for eid in m.evidence_ids:
            if eid not in ids:
                errors.append(f"V2 metric {m.name} cites unknown evidence [{eid}]")

    # V3 用证据里的原始值重算，比对代码算出的指标
    cur, prev = sec.periods[0], sec.periods[1]
    val = lambda slot, k: ids.get(slot.get(f"{k}__eid") or "")
    recompute = {
        "revenue_growth": lambda: (val(cur, "revenue") - val(prev, "revenue")) / val(prev, "revenue"),
        "gross_margin": lambda: val(cur, "gross_profit") / val(cur, "revenue"),
        "operating_margin": lambda: val(cur, "operating_income") / val(cur, "revenue"),
        "net_margin": lambda: val(cur, "net_income") / val(cur, "revenue"),
        "capex_intensity": lambda: val(cur, "capex") / val(cur, "revenue"),
        "fcf_margin": lambda: (val(cur, "operating_cash_flow") - val(cur, "capex")) / val(cur, "revenue"),
    }
    for m in metrics:
        fn = recompute.get(m.name)
        if not fn or m.value is None:
            continue
        try:
            expect = fn()
        except (ZeroDivisionError, TypeError):
            continue
        if abs(float(m.value) - expect) > 1e-6:
            errors.append(f"V3 metric {m.name}: reported {float(m.value):.6f} != recomputed {expect:.6f}")

    # V4 免责声明
    if "not investment advice" not in text.lower():
        errors.append("V4 report missing 'not investment advice' disclaimer")

    # V5 叙述中的数字必须能在数据块里找到（软检查）
    data_nums: set[str] = set()
    for m in metrics:
        if m.value is None:
            continue
        v = float(m.value)
        data_nums |= {f"{v:.2f}", f"{v:.1f}"}
        if m.unit == "ratio" and abs(v) < 10:
            data_nums |= {f"{v * 100:.1f}", f"{v * 100:.2f}"}
        if m.unit == "USD":                      # 正文里通常写成 96.7B
            data_nums |= {f"{v / 1e9:.1f}", f"{v / 1e9:.2f}", f"{v / 1e6:.1f}"}
    for slot in sec.periods:
        for k, v in slot.items():
            if k.endswith("__eid") or k.endswith("__tag") or k.endswith("__accn") or not isinstance(v, (int, float)):
                continue
            data_nums |= {f"{v / 1e9:.1f}", f"{v / 1e9:.2f}"}
    for scalar in (price.price, price.high_52w, price.low_52w):
        if scalar:
            data_nums |= {f"{scalar:.1f}", f"{scalar:.2f}"}
    if price.change_30d is not None:
        data_nums |= {f"{price.change_30d * 100:.1f}"}
    # 派生值也要算进"允许出现"的集合，否则模型正确引用 yoy/bps 反而被误报
    derived = _derived_block(sec, price)
    for item in derived["yoy_changes"]:
        data_nums |= {f"{abs(item['delta_usd']) / 1e9:.1f}", f"{abs(item['delta_usd']) / 1e9:.2f}"}
        data_nums |= {f"{abs(item['delta_pct']) * 100:.1f}", f"{abs(item['delta_pct']) * 100:.2f}"}
    for item in derived["margin_changes_bps"]:
        data_nums |= {f"{abs(item['change_bps']):.0f}", f"{abs(item['change_bps']):.1f}"}
    for row in derived["margins_by_year"]:
        for k in ("gross_margin", "operating_margin", "net_margin", "fcf_margin", "capex_intensity"):
            v = row.get(k)
            if v is not None:
                data_nums |= {f"{abs(v) * 100:.1f}", f"{abs(v) * 100:.2f}"}
        if row.get("fcf"):
            data_nums |= {f"{abs(row['fcf']) / 1e9:.1f}", f"{abs(row['fcf']) / 1e9:.2f}"}
    for s in re.findall(r"\b\d+\.\d{1,2}\b", re.sub(r"(?<=\d),(?=\d{3})", "", str(analysis))):
        if s not in data_nums:
            warnings.append(f"V5 number {s} in narrative not found in data block (manual check)")

    # V6 金额 / 百分比 / 基点必须落在"原件值 ∪ 可重算派生值"范围内（抓编造数字）
    allowed_money, allowed_pct, allowed_bps, unit_scale = _bounds(sec, price, metrics)

    for mo in re.finditer(r"\$\s?([\d,]+(?:\.\d+)?)\s?([TBM])?", text):
        base = float(mo.group(1).replace(",", ""))
        suffix = mo.group(2)
        candidates = [base * unit_scale[suffix]] if suffix else [base * s for s in (1.0, 1e3, 1e6, 1e9, 1e12)]
        if not any(_num_ok(c, allowed_money, 1.0, 0.01) for c in candidates):
            errors.append(f"V6 unsupported dollar figure {mo.group(0)!r} — not derivable from the data")

    for mo in re.finditer(r"([-−]?[\d.]+)\s?%", text):
        try:
            p = float(mo.group(1).replace("−", "-"))
        except ValueError:
            continue
        if not _num_ok(p, allowed_pct, 0.2, 0.01):
            errors.append(f"V6 unsupported percentage {mo.group(0)!r} — not derivable from the data")

    for mo in re.finditer(r"([-−]?[\d,.]+)\s?(bps|basis points)", text, re.I):
        try:
            b = float(mo.group(1).replace(",", "").replace("−", "-"))
        except ValueError:
            continue
        if not _num_ok(abs(b), allowed_bps, 1.0, 0.02):
            errors.append(f"V6 unsupported figure {mo.group(0)!r} — not derivable from the data")

    # V8 方向一致性：说"扩大/改善"但实际是下降（或反之）。数值校验抓不到这类错误。
    # 只在该句讨论的财年与跨年对得上时才判断——否则同一句会被拿去比不同年份，
    # 产生自相矛盾的误报（实测：同一条毛利率同时被判"说涨了却跌"和"说跌了却涨"）。
    UP = ("expan", "improv", "rose", "rise", "widen", "higher", "gain")
    DOWN = ("contract", "declin", "fell", "fall", "narrow", "lower", "compress", "shrink")
    NAMES = {"gross_margin": "gross margin", "operating_margin": "operating margin",
             "net_margin": "net margin", "fcf_margin": "free cash flow margin",
             "capex_intensity": "capex intensity"}
    sentences = re.split(r"(?<=[.!?])\s+", text)
    newest_pair = derived["margin_changes_bps"][0]["to"] if derived["margin_changes_bps"] else None
    seen_v8: set[str] = set()
    for item in derived["margin_changes_bps"]:
        label = NAMES.get(item["field"])
        if not label or abs(item["change_bps"]) < 50:
            continue
        target_year = item["to"].replace("FY", "")
        for sentence in sentences:
            s = sentence.lower()
            if label not in s:
                continue
            years = set(re.findall(r"\b(20\d{2})\b", s))
            if years:
                if target_year not in years:      # 说的是别的年份，不管
                    continue
            elif item["to"] != newest_pair:       # 没写年份，只按最新一对判断
                continue
            said_up = any(w in s for w in UP)
            said_down = any(w in s for w in DOWN)
            if said_up and not said_down and item["change_bps"] < 0:
                seen_v8.add(f"V8 {label} actually FELL {abs(item['change_bps']):.0f} bps "
                            f"({item['from']}->{item['to']}) but the text says it improved")
            if said_down and not said_up and item["change_bps"] > 0:
                seen_v8.add(f"V8 {label} actually ROSE {abs(item['change_bps']):.0f} bps "
                            f"({item['from']}->{item['to']}) but the text says it declined")
    warnings.extend(sorted(seen_v8))

    return {"ok": not errors, "errors": errors, "warnings": warnings[:12]}


# ------------------------------------------------------------------ 离线兜底


def _mock_analysis(ticker: str, sec, price, metrics) -> dict:
    """网络或 API 挂掉时的确定性兜底，保证演示不中断。

    所有数字仍来自真实数据，只是叙述由模板生成而非模型生成。
    任何科目缺失都必须退化成 "data unavailable"，而不是崩掉（BABA 就没有 GrossProfit）。
    """
    cur, prev = sec.periods[0], sec.periods[1]
    by = {m.name: m for m in metrics}
    ccy = getattr(sec, "currency", "USD")

    def pct(name_: str) -> str:
        m = by.get(name_)
        return f"{float(m.value) * 100:.1f}%" if m and m.value is not None else "data unavailable"

    def money(v) -> str:
        return f"{v / 1e9:,.1f}B {ccy}" if isinstance(v, (int, float)) else "data unavailable"

    def eid(slot: dict, key: str) -> str:
        v = slot.get(f"{key}__eid")
        return f"[{v}]" if v else ""

    pe = by.get("pe_ttm")
    pe_s = f"P/E {float(pe.value):.1f}" if pe and pe.value is not None else "P/E data unavailable"
    price_id = price.evidence[0].evidence_id

    return {
        "summary": (
            f"{sec.name} reported {cur['period']} revenue of {money(cur.get('revenue'))}, "
            f"with revenue growth of {pct('revenue_growth')} year over year "
            f"{eid(cur, 'revenue')} {eid(prev, 'revenue')}. Gross margin was {pct('gross_margin')} and "
            f"operating margin {pct('operating_margin')} {eid(cur, 'gross_profit')} "
            f"{eid(cur, 'operating_income')}. The stock closed at {price.price:,.2f} "
            f"{price.currency} on {price.as_of_used} [{price_id}], with {pe_s}. "
            f"(Deterministic fallback narrative — model output unavailable.)"
        ),
        "confidence": "low",
        "company_overview": (
            f"{sec.name} files with the SEC under CIK {sec.cik}. The latest annual report in scope is "
            f"the {getattr(sec, 'form', '10-K')} filed {cur['filed']} covering {cur['period']} "
            f"{eid(cur, 'revenue')}. Industry positioning requires transcript and peer data that "
            f"this prototype does not yet collect, so it is marked data unavailable."
        ),
        "business_drivers": [{"text": f"Revenue base of {money(cur.get('revenue'))} in {cur['period']}.",
                              "evidence": [cur["revenue__eid"]] if cur.get("revenue__eid") else []}],
        "price_comment": (
            f"Close {price.price:,.2f} on {price.as_of_used} [{price_id}]; 52-week range "
            f"{price.low_52w:,.2f}-{price.high_52w:,.2f}." if price.high_52w else "data unavailable"
        ),
        "financial_comment": (
            f"Operating income of {money(cur.get('operating_income'))} on revenue of "
            f"{money(cur.get('revenue'))} implies an operating margin of {pct('operating_margin')} "
            f"{eid(cur, 'operating_income')} {eid(cur, 'revenue')}."
            if cur.get("operating_income") is not None else "data unavailable"
        ),
        "valuation": f"{pe_s} based on market capitalisation over {cur['period']} net income.",
        "scenarios": {
            "bull": "Margin expansion continues and free cash flow grows faster than revenue.",
            "base": f"Revenue growth near {pct('revenue_growth')} persists with stable margins.",
            "bear": "Growth decelerates and margin compression offsets revenue gains.",
        },
        "catalysts": [],
        "risks": [{"text": "Prototype lacks transcript and peer data, so competitive risk is unassessed.",
                   "type": "data", "evidence": []}],
        "missing_data": (["earnings call transcripts", "peer valuation multiples", "quarterly detail"]
                         + [f"{k} (not tagged by filer)" for k in ("gross_profit",)
                            if cur.get(k) is None]),
    }


# ------------------------------------------------------------------ 主入口


@dataclass
class RunResult:
    report_path: Path
    json_path: Path
    validation: dict
    manifest: dict
    pdf_path: Path | None = None


def run(ticker: str, as_of: str, out_dir: Path | str | None = None,
        cfg: llm.LLMConfig | None = None, mock: bool = False,
        make_pdf: bool = False) -> RunResult:
    t0 = time.time()
    mock = mock or os.environ.get("LLM_MOCK") == "1"
    cfg = None if mock else (cfg or llm.LLMConfig.from_env())
    run_id = f"{datetime.now().strftime('%Y%m%dT%H%M%S')}_{ticker.upper()}"
    out_dir = Path(out_dir) if out_dir else ROOT / "outputs" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    box = tools_mod.Toolbox(as_of=as_of)

    # 阶段 A：工具调用（真实 function calling；mock 模式下由代码直接调）
    trace = [] if mock else gather(cfg, ticker, as_of, box)
    if mock or box._price is None:
        box.call("get_price", {"ticker": ticker})
    if mock or box._sec is None:
        box.call("get_financials", {"ticker": ticker, "years": 3})
    if box._price is None or box._sec is None:
        raise RuntimeError("数据获取失败：" + json.dumps(box.log, ensure_ascii=False))

    metrics = compute_metrics(box._sec, box._price)

    # 阶段 B + C：结构化分析 -> 核验 -> 不通过就带着错误重写（最多 2 轮）
    manifest = {
        "run_id": run_id,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "ticker": ticker.upper(), "as_of": as_of,
        "llm": (cfg.describe() if cfg else {"model": "deterministic-fallback", "mock": True}),
        "prompts": {"analyst_system": _prompt_version("20_analyst_system.md"),
                    "tool_agent": _prompt_version("10_tool_agent.md")},
        "sources": {"market": "Yahoo Finance chart API", "fundamentals": "SEC EDGAR companyfacts (10-K)"},
        "price_date_used": box._price.as_of_used,
        "latest_filing": f"{box._sec.form} filed {box._sec.periods[0]['filed']}",
        "tool_calls": trace or box.log,
        "duration_s": round(time.time() - t0, 1),
    }
    analysis, validation, text = None, None, ""
    prev, errs = None, None
    attempts = 0
    for attempt in range(2):
        attempts = attempt + 1
        analysis = _mock_analysis(ticker, box._sec, box._price, metrics) if mock else \
            analyze(cfg, ticker, as_of, box, metrics, previous=prev, errors=errs)
        text = report.render(ticker, as_of, box._price, box._sec, metrics, analysis, manifest,
                             {"ok": True, "errors": [], "warnings": []})
        validation = validate_live(box._sec, box._price, metrics, analysis, text)
        if validation["ok"] or mock:
            break
        prev, errs = analysis, validation["errors"]
    manifest["repair_attempts"] = attempts - 1
    if cfg is not None:
        manifest["llm"] = cfg.describe()   # 补记真正应答的模型（可能因限流降级）

    # 修补一轮仍不过 -> 删掉含未核实数字的句子，绝不带着编造数字交付
    if not validation["ok"] and not mock:
        analysis, removed = redact(analysis, box._sec, box._price, metrics)
        text = report.render(ticker, as_of, box._price, box._sec, metrics, analysis, manifest,
                             {"ok": True, "errors": [], "warnings": []})
        validation = validate_live(box._sec, box._price, metrics, analysis, text)
        manifest["redacted_sentences"] = removed
        if validation["ok"] and removed:
            validation["warnings"].insert(
                0, f"redacted {removed} sentence(s) containing figures the data cannot support")
    # 交付要求：每家公司一份 ≤10 页 A4 报告。先导出一次数页数，超页就记成 V7 错误。
    text = report.render(ticker, as_of, box._price, box._sec, metrics, analysis, manifest, validation)
    pdf_path = None
    pdf_mod = None
    if make_pdf:
        from . import pdf as pdf_mod
        preview = out_dir / "_preview.pdf"
        try:
            pdf_mod.render_pdf(text, preview, f"{ticker.upper()} equity research")
            pages = pdf_mod.count_pages(preview)
            manifest["pdf_pages"] = pages
            if pages is None:
                validation["warnings"].append("V7 页数无法自动核对（未安装 pypdf）")
            elif pages > 10:
                validation["errors"].append(f"V7 report is {pages} page(s) — exceeds the 10-page A4 cap")
                validation["ok"] = False
        except RuntimeError as exc:
            # PDF 失败不推翻已有成果：Markdown 仍然写出来，并在核验里留痕
            validation["warnings"].append(f"V7 PDF 未生成：{str(exc)[:120]}")
            make_pdf = False
        finally:
            preview.unlink(missing_ok=True)
        text = report.render(ticker, as_of, box._price, box._sec, metrics, analysis, manifest, validation)

    report_path = out_dir / f"{ticker.upper()}_{as_of}_report.md"
    json_path = out_dir / f"{ticker.upper()}_{as_of}_research.json"
    report_path.write_text(text, encoding="utf-8")
    if make_pdf:
        pdf_path = out_dir / f"{ticker.upper()}_{as_of}_report.pdf"
        pdf_mod.render_pdf(text, pdf_path, f"{ticker.upper()} equity research")
    json_path.write_text(json.dumps({
        "analysis": analysis, "manifest": manifest, "validation": validation,
        "metrics": [{"name": m.name, "value": (float(m.value) if m.value is not None else None),
                     "unit": m.unit, "period": m.period, "evidence_ids": list(m.evidence_ids)}
                    for m in metrics],
    }, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return RunResult(report_path, json_path, validation, manifest, pdf_path)
