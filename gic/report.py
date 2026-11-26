"""JSON and Markdown report writers."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .classify import SEVERITY_ORDER
from .model import RunResult

_SEVERITY_MARK = {"critical": "P0", "high": "P1", "medium": "P2", "low": "P3"}


def write_json(result: RunResult, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "summary": result.summary(),
        "items": [item.to_dict() for item in result.items],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_markdown(result: RunResult, path: Path, *, top: int = 0) -> None:
    """Write a human-readable digest grouped by severity then category."""
    path.parent.mkdir(parents=True, exist_ok=True)
    items = sorted(
        result.items,
        key=lambda i: (SEVERITY_ORDER.get(i.severity, 9), -i.score, -(i.published.timestamp() if i.published else 0)),
    )
    if top > 0:
        items = items[:top]

    lines: list[str] = [
        "# 全球情报采集器 · 采集报告",
        "",
        f"- 生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- 采集条目：{len(result.items)}（本报告展示 {len(items)} 条）",
        f"- 历史已见跳过：{result.seen_before}　批次内去重：{result.duplicates_in_batch}",
        "- 说明：规则关键词打分，非 AI 判断；仅供信息聚合，不构成投资建议。",
        "",
    ]

    summary = result.summary()
    lines.append("## 来源状态")
    lines.append("")
    lines.append("| 来源 | 状态 | 条目 | 备注 |")
    lines.append("| --- | --- | --- | --- |")
    for source_id, stat in result.source_stats.items():
        lines.append(
            f"| {source_id} | {stat.get('status', '-')} | {stat.get('count', 0)} | {stat.get('note', '')} |"
        )
    lines.append("")

    grouped: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for item in items:
        grouped[item.severity][item.category_label].append(item)

    for severity in ("critical", "high", "medium", "low"):
        if severity not in grouped:
            continue
        total = sum(len(v) for v in grouped[severity].values())
        lines.append(f"## {_SEVERITY_MARK[severity]} · {severity}（{total}）")
        lines.append("")
        for category, group in grouped[severity].items():
            lines.append(f"### {category}")
            lines.append("")
            for item in group:
                published = item.published.strftime("%m-%d %H:%M UTC") if item.published else "时间未知"
                lines.append(
                    f"- **{item.title}** — {item.source_name} · {published} · "
                    f"score={item.score}" + (f" · 命中: {', '.join(item.matched_keywords[:5])}" if item.matched_keywords else "")
                )
                lines.append(f"  {item.url}")
            lines.append("")

    lines.append("## 分级口径")
    lines.append("")
    lines.append(
        "score = 关键词命中权重（高4/中2/低1，各档最多计3个） + 来源权重（官方2/媒体1/聚合0） + 时效（6h内2/24h内1）。"
        "P0≥8，P1≥6，P2≥3，其余P3。"
    )
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(
        "> 免责声明：以上内容基于公开数据和规则聚合，仅供参考，不构成投资建议。"
        "市场有风险，投资需谨慎。任何投资决策应结合个人风险承受能力、资金状况和投资目标独立判断，"
        "必要时咨询持牌专业机构。过往表现不预示未来收益。"
    )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    _ = summary
