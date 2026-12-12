#!/usr/bin/env python3
"""把一个本地学习主题渲染成可离线浏览的 HTML 快照。"""
import argparse
from collections import Counter
from html import escape
from pathlib import Path
import sys
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
from learning_store import (DIMENSIONS, EVIDENCE, KINDS, STATUS, Problem, attempt_label, summary, folder_lock,
                            is_prediction, read_state, result_label, root_path, topic_dir, write_file)

FILTERS = ("all", "active", "mastered", "deferred", "radiation")


def h(value):
    return escape(str(value), quote=True)


def kv(label, value):
    return f'<div class="kv"><dt>{h(label)}</dt><dd>{h(value)}</dd></div>' if value else ""


def blank(message):
    return f'<p class="empty">{h(message)}</p>'


def sources(items):
    out = []
    for source in items:
        title, url = h(source["title"]), source["url"]
        try:
            parsed = urlsplit(url)
            valid = parsed.scheme in ("http", "https") and parsed.hostname and not any(c.isspace() for c in url)
        except ValueError:
            valid = False
        if valid:
            title = f'<a href="{h(url)}" rel="noopener noreferrer" target="_blank">{title} ↗</a>'
        note = " · " + h(source["note"]) if source["note"] else ""
        out.append(f"<li>{title}{note}</li>")
    return '<ul class="sources">' + "".join(out) + "</ul>" if out else blank("暂无来源记录")


def node_card(node, names, progress):
    status = node["status"]
    row = progress.get(node["id"])
    update = kv("练习进展", row["label"]) if row and status == "active" else ""
    detail = kv("前置", "、".join(names[key] for key in node["depends_on"]) or "可以直接试")
    detail += kv("何时再学", node["defer_until"]) + kv("删掉会怎样", node["if_removed"])
    return f"""<article class="node" data-status="{h(status)}">
      <span class="tag {h(status)}">{h(STATUS[status])}</span><h4>{h(node['name'])}</h4>
      <dl>{update}{kv("在哪一步用", node["use"] or "待定")}{kv("学到哪就够", node["enough"] or "待定")}</dl>
      <details><summary>前置与依据</summary><dl>{detail}</dl>{sources(node['sources'])}</details></article>"""


def panorama(mapping, status_counts, progress):
    nodes = mapping["nodes"]
    names = {n["id"]: n["name"] for n in nodes}
    radios, labels = [], []
    default = "active" if status_counts["active"] else "all"
    for key in FILTERS:
        label = STATUS.get(key, "全部")
        count = len(nodes) if key == "all" else status_counts[key]
        checked = " checked" if key == default else ""
        radios.append(f'<input type="radio" class="filter-radio" name="node-filter" id="filter-{key}"{checked}>')
        labels.append(f'<label class="filter-pill" for="filter-{key}">{label} <b>{count}</b></label>')
    groups = []
    for key, label in DIMENSIONS.items():
        group = [n for n in nodes if n["dimension"] == key]
        if mapping.get("mode") == "quick" and not group:
            continue
        cards = "".join(node_card(n, names, progress) for n in group) or blank("这一维暂未列出节点。")
        groups.append(f'<section class="group" data-dimension="{key}"><header><h3>{label}</h3>'
                      f'<p>{h(mapping["dimensions"][key])}</p></header><div class="grid">{cards}</div></section>')
    note = mapping["review_note"]
    review = ""
    if note:
        review = f"""<details class="review"><summary>路线复核 <small>{'独立审阅' if note['method'] == 'subagent_review' else '删项与反例自查'}</small></summary>
        <dl>{kv('补入', note['added'])}{kv('删去或延后', note['removed'])}{kv('待核实', note['uncertain'])}</dl>
        <p>各项依据见节点内的「前置与依据」。</p></details>"""
    intro = "" if mapping.get("mode") == "quick" else f'<p class="intro">{h(mapping["summary"])}</p>'
    return ("".join(radios) + '<div class="filters" role="group" aria-label="按节点状态筛选">'
            + "".join(labels) + '</div>' + intro + '<div class="groups">' + "".join(groups) + '</div>'
            + '<p class="empty no-match">这个状态下还没有节点。</p>' + review)


def timeline(steps):
    cards = []
    for step in reversed(steps):
        principle = (f'<div class="insight"><b>懂了一点</b> {h(step["principle"])}</div>'
                     if step["principle"] else "")
        note = f'<blockquote>{h(step["learner_note"])}</blockquote>' if step["learner_note"] else ""
        cards.append(f"""<article class="entry"><div class="meta"><span>第 {step['stage']} 阶段</span>
          <time datetime="{h(step['timestamp'])}">{h(step['timestamp'][:10])}</time>
          <span class="origin">{h(result_label(step))}</span></div>
          <h3>{h(step['action'])}</h3><p>{h(step['visible_result'])}</p>{principle}{note}</article>""")
    return '<div class="timeline">' + "".join(cards) + '</div>'


def practice_wall(steps, stage_number):
    if not steps:
        return blank("第一次亲手做出的变化会记在这里。")
    current = [step for step in steps if step["stage"] == stage_number]
    past = [step for step in steps if step["stage"] < stage_number]
    wall = timeline(current) if current else blank("本阶段还没有新的实操记录。")
    if past:
        wall += (f'<details class="past"><summary>查看更早阶段实操（共 {len(past)} 次）</summary>'
                 f'{timeline(past)}</details>')
    return wall


def paths(stage):
    cards = []
    for option in stage.get("next_options", []):
        cards.append(f"""<article class="option {option['kind']}"><span class="type">{KINDS[option['kind']]}</span>
          <h3>{h(option['title'])}</h3><dl>{kv('从哪里接着走', option['relation'])}{kv('多学会什么', option['gain'])}</dl>
          <div class="try"><b>5 分钟轻轻试</b><p>{h(option['first_try'])}</p></div></article>""")
    return '<div class="grid options">' + "".join(cards) + "</div>" if cards else blank("本阶段达标后，在这里选一个想继续试的方向。")


def past_stages(state):
    cards = []
    for stage in reversed(state["history"]):
        if stage["number"] == state["stage"]["number"]:
            continue
        takeaways = "".join(f"<li>{h(t)}</li>" for t in stage["takeaways"])
        reviews = [r for r in state["steps"] if r["stage"] == stage["number"] and r.get("review")]
        extra = kv("最近复练", result_label(reviews[-1]) + " · " + reviews[-1]["visible_result"]) if reviews else ""
        cards.append(f"""<details class="past"><summary>第 {stage['number']} 阶段 · {h(stage['title'])}</summary>
        <dl>{kv('当时想做到', stage['goal'])}{kv('达标证据', stage['evidence_summary'])}{extra}</dl>
        <h4>带走的收获</h4><ul>{takeaways}</ul></details>""")
    return "".join(cards) or blank("开启下一阶段后，可以在这里翻看走过的路。")


# Self-contained two-colour block-print landscape. Decorative paths contain no learner data.
LANDSCAPE = """<svg class="landscape" aria-hidden="true" viewBox="0 0 360 228" fill="none">
<defs><clipPath id="scene"><rect x="4" y="4" width="352" height="220" rx="110"/></clipPath>
<pattern id="hatch" patternUnits="userSpaceOnUse" width="7" height="7" patternTransform="rotate(25)">
<path d="M1 0v7" stroke="#2e6758" stroke-width="1" opacity=".42"/></pattern></defs>
<g clip-path="url(#scene)"><path fill="#f5e9ca" d="M0 0h360v228H0z"/>
<circle cx="238" cy="63" r="29" fill="#de9a46"/>
<g stroke="#b1bc99" stroke-width="1.2"><path d="M29 78q50-31 93-12t77-1M-8 94q73-31 123-19t64 2M40 46q43-19 92-4M290 85q36-14 76-7"/></g>
<path fill="#acbca1" d="M-8 153Q45 73 109 99t114 12q78-62 155 0v130H0z"/>
<path fill="#739981" d="M-8 145q79-39 154 5t142-9q42-36 83-14v115H0z"/>
<path fill="#416f5d" d="M-8 188q63-53 155-18t220-40v103H0z"/>
<path fill="#f6dda8" d="M143 230q31-27 71-39t19-24q-31-13 38-36-51 25-26 30 49 12-13 36-42 15-50 33z"/>
<path fill="url(#hatch)" d="M-8 155q51-62 112-51L16 203zm278 53 100-62v85h-96z"/>
<g stroke="#244c3f" fill="#244c3f" stroke-width="2" stroke-linecap="round">
<path d="M90 226q28-48 11-103m-1 65q-15-18-33-22m37 4q18-12 25-27" fill="none"/>
<path d="M102 150q-23-4-26-24 21 0 26 24zm1-8q-10-17-2-31 12 12 2 31zm1 23q-1-18 16-29 3 19-16 29zm-14 21q-25 0-32-18 20-4 32 18zm14-9q17-20 34-17-4 16-34 17z"/></g>
</g><rect x="4" y="4" width="352" height="220" rx="110" stroke="#c5c4a6"/></svg>"""

ICON = """<svg viewBox="0 0 32 32" width="28" height="28" fill="none" aria-hidden="true">
<rect x="1" y="1" width="30" height="30" rx="9" fill="#1d5c4d"/>
<path d="M9 23q4-8 14-14M15 17q-6 0-6-7 6 0 6 7zm1-2q-1-8 8-8 0 7-8 8z" stroke="#f4e6b9" stroke-width="1.8"/></svg>"""

CSS = """
:root{color-scheme:light;--ink:#203d34;--green:#1d5c4d;--paper:#faf8f4;--line:#dedfd5;--muted:#566b60;--amber:#d97706}
*{box-sizing:border-box}body{background:var(--paper);color:var(--ink);margin:0;font:16px/1.65 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft Yahei",sans-serif;overflow-wrap:anywhere}
main,.top,footer{max-width:1184px;margin:auto;padding:0 clamp(16px,4vw,56px)}
a{color:var(--green);text-underline-offset:3px}.top{display:flex;align-items:center;justify-content:space-between;gap:14px;min-height:76px}
.brand,.meta,.filters,.metrics,.hero-meta,.section-title{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.brand{font:600 21px/1.2 Georgia,serif;gap:9px;color:var(--green)}
h1,h2,h3,h4,p,dl,dd,blockquote{margin:0}h1,h2,h3,h4{line-height:1.33;text-wrap:pretty}
h1,h2{font-family:Georgia,"Songti SC","STSong",serif}h1{font-size:clamp(2rem,4.3vw,3.5rem);letter-spacing:-.045em;margin:14px 0}h2{font-size:clamp(1.6rem,3vw,2.15rem);letter-spacing:-.04em}
h3{font-size:1.15rem}h4{font-size:1.07rem}.hero{position:relative;display:grid;grid-template-columns:minmax(0,1.65fr) minmax(180px,1fr);align-items:center;gap:22px;background:#edf1e7;border:1px solid #d6ded0;border-radius:22px;padding:clamp(22px,4.6vw,54px)}
.hero-meta{font-size:.8rem;color:var(--green);font-weight:650}.stage-tag,.tag,.origin{display:inline-block;border-radius:999px;padding:3px 10px;font-size:.76rem;font-weight:650}
.stage-tag{background:var(--green);color:white}.hero p{color:#42574b}.landscape{width:100%;max-width:350px;justify-self:end}.metrics{font-size:.8rem;color:var(--muted);margin-top:18px;gap:9px}
progress{accent-color:var(--green);border:none;height:6px;width:110px;border-radius:9px;overflow:hidden;background:#d3dccc}progress::-webkit-progress-bar{background:#d3dccc}progress::-webkit-progress-value{background:var(--green);border-radius:9px}
.harvest,.first{display:flex;align-items:baseline;gap:14px;border-radius:12px;padding:15px 20px}.harvest{margin-top:12px;background:#fff1d6;color:#624317;border-left:4px solid var(--amber)}.harvest b,.first b{white-space:nowrap;font-size:.86rem}.first{background:#eaf1ed;margin-top:14px}
.panel{margin:44px 0}.section-title{justify-content:space-between;border-bottom:1px solid var(--line);padding-bottom:13px}.section-title small,summary small{font-size:.8rem;font-weight:500;color:var(--muted)}.intro{color:var(--muted);margin:16px 0;max-width:78ch}
.filters{gap:7px;margin:18px 0 24px}.filter-pill{font:inherit;font-size:.83rem;color:var(--green);border:1px solid #cbd7cc;background:#fff;border-radius:999px;padding:7px 13px;cursor:pointer}.filters b{font-size:.75rem;margin-left:3px}.no-match{display:none}
:focus-visible{outline:3px solid #b9680d;outline-offset:3px}.group{margin-top:20px}.group>header{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;margin-bottom:9px}.group>header p,.meta,.review p,.empty{color:var(--muted);font-size:.87rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:12px}.node,.entry,.option,.past,.review{background:white;border:1px solid var(--line);border-radius:15px;padding:18px 20px;min-width:0}
.node{display:grid;grid-template-columns:1fr auto;align-content:start;align-items:baseline;gap:7px 10px}.node h4{grid-area:1/1}.node .tag{grid-area:1/2}.node dl,.node details{grid-column:1/-1}
.active{background:#e5eef8;color:#27527a}.mastered{background:#dfefe5;color:#245e43}.deferred{background:#f0ece6;color:#665849}.radiation{background:#f2eaf7;color:#765286}
.kv{display:grid;grid-template-columns:6.6em 1fr;gap:8px;margin-top:6px;font-size:.9rem}.kv dt{color:var(--muted)}dd,.node h4{min-width:0}.node details{border-top:1px solid #e9ebe4;margin-top:6px;padding-top:8px}
summary{cursor:pointer;color:var(--green);font-size:.88rem;font-weight:600}details[open]>summary{margin-bottom:9px}.sources{margin:8px 0 0;padding-left:20px;font-size:.85rem}.review,.past{margin-top:14px;background:#f1f3eb}.review small{margin-left:6px}
.timeline{position:relative;margin:20px 0 0 7px;border-left:2px solid #ccd9cd;padding-left:22px}.entry{margin-bottom:12px;position:relative}.entry:before{content:"";position:absolute;left:-29px;top:27px;background:var(--green);border:3px solid var(--paper);width:8px;height:8px;border-radius:50%}
.meta{gap:8px;font-size:.76rem}.entry h3,.option h3{margin:10px 0 6px}.origin{background:#eef2eb}.insight{border-top:1px solid #e8ebe4;margin-top:11px;padding-top:10px;font-size:.9rem;color:var(--green)}.insight b{margin-right:8px}
blockquote{color:var(--muted);font-size:.88rem;padding-left:12px;margin-top:9px;border-left:2px solid #c9d6c7}
.options{margin-top:16px}.option{background:#edf3ed;border-top:3px solid #7c9e86}.option.upstream_downstream{background:#fcf3e5;border-top-color:#ce9855}.option.curiosity{background:#f4eff6;border-top-color:#aa8ab2}.type{font-size:.78rem;font-weight:700}.option dl .kv{display:block}.option dt,.try b{font-size:.78rem;font-weight:650}.option dd{margin-bottom:8px}.try{border-top:1px solid #0002;margin-top:13px;padding-top:11px;font-size:.9rem}.empty{padding:12px 0}
.groups{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}.group{margin:0;min-width:0}.group:first-child{grid-column:1/-1}.group>header{display:block}.group>header p{margin-top:3px}
.takeaways{margin:.3rem 0 1rem;padding-left:1.3em;color:var(--green)}.takeaways li::marker{color:#b07829}
footer{border-top:1px solid var(--line);padding-top:16px;padding-bottom:26px;font-size:.8rem;color:var(--muted)}.filter-radio{position:absolute;width:1px;height:1px;margin:0;overflow:hidden;clip-path:inset(50%)}
@media(max-width:680px){.top{min-height:62px;flex-wrap:wrap;padding-top:12px;padding-bottom:12px}.hero{grid-template-columns:1fr;gap:0}.landscape{display:none}.panel{margin:30px 0}.harvest,.first{display:block}.harvest b,.first b{display:block;margin-bottom:4px}.group>header{gap:4px 12px}.node,.entry,.option{padding:15px}.kv{grid-template-columns:5.8em 1fr}.grid{grid-template-columns:1fr}}
@media(max-width:680px){.groups{grid-template-columns:minmax(0,1fr)}}
.filter-pill,summary{scroll-margin-block:110px}.filters{margin:14px 0 16px}.criteria,.first small{display:block;margin-top:8px;color:#476454;font-size:.88rem}.first{background:#deeddf;border-left:4px solid var(--green)}.first b{color:var(--green)}.group:only-child{grid-column:1/-1}
@media(max-width:680px){.hero{padding:18px}.hero h1{font-size:1.7rem;margin:9px 0}.hero .metrics{margin-top:10px}.first,.harvest{padding:12px 15px}.filters{gap:6px}.filter-pill{padding:6px 10px}.first small{margin-top:6px}}
"""
# Emit static selectors for the native radio group.
for key in FILTERS:
    CSS += f"""
#filter-{key}:checked ~ .filters label[for="filter-{key}"] {{ background:var(--green); border-color:var(--green); color:white; }}
#filter-{key}:focus-visible ~ .filters label[for="filter-{key}"] {{ outline:3px solid #b9680d; outline-offset:3px; }}
"""
    if key != "all":
        CSS += f"""
#filter-{key}:checked ~ .groups .node:not([data-status="{key}"]),
#filter-{key}:checked ~ .groups .group:not(:has(.node[data-status="{key}"])) {{ display:none; }}
#filter-{key}:checked ~ .groups:not(:has(.node[data-status="{key}"])) + .no-match {{ display:block; }}
"""


def action_card(stage, mapping, latest):
    if stage["status"] == "completed":
        return ""
    first = mapping["first_step"]
    chosen = stage.get("selected_option")
    title = "现在可以试"
    signal = ""
    if latest and latest["outcome"] == "pending":
        title = "等待反馈"
        action = latest.get("next_try") or "收到回应后再来对照结果，无需重复提交。"
    elif latest and latest.get("load_signal") in ("tired", "short_time"):
        title, action = "先休息", "进度已保存，下次从这里接着练。"
    elif latest and latest["outcome"] == "smooth" and is_prediction(latest):
        title, action = "待实测", latest.get("next_try") or "按相同步骤操作一次，把实际看到的结果和预期对照。"
    elif latest and latest.get("next_try"):
        title, action = "接着试", latest["next_try"]
    elif latest and latest["outcome"] in ("gap", "partial", "assisted_ok", "smooth"):
        node = next((n for n in mapping["nodes"] if n["id"] == latest["node_id"]), None)
        if latest["outcome"] == "smooth" and latest["origin"] == "independent":
            title, action = "对照目标", "看看刚才的结果是否已经够用。"
        elif latest["outcome"] == "gap":
            title, action = "只看卡住的地方", "回到刚才的例子，指出从哪一步开始拿不准。"
        elif latest["origin"] in ("external", "experience") and latest["outcome"] == "smooth":
            title, action = "对照目标", "这次观察到的变化符合你的预期吗？"
        elif latest["origin"] == "demo":
            title, action = "轮到你试", first.get("learner_choice") or stage["goal"]
        else:
            title, action = "接着试", "回看刚才的例子，用自己的话说说你是根据哪个细节做出判断的。"
        signal = (node and node.get("enough")) or "、".join(stage["success_criteria"])
    elif latest:
        title, action = "先调整练习", latest["pace_advice"]["message"]
    elif first:
        action = " · ".join(filter(None, [first["material"], first["learner_choice"]]))
        signal = first["signal"]
    elif chosen:
        action = chosen["first_try"]
    else:
        return ""
    hint = f'<small>观察什么　{h(signal)}</small>' if signal else ""
    return f'<div class="first"><b>{title}</b><span>{h(action)}{hint}</span></div>'


def render(state):
    stage = state["stage"]
    view = summary(state)
    done, total = view["completed_main"], view["total_main"]
    rows = {r["id"]: r for r in view["main_progress"]}
    status_counts = Counter(node["status"] for node in state["map"]["nodes"])
    progress_text = f"本轮主线 {done} / {total} 个节点"
    total_mastered = status_counts["mastered"]
    if total_mastered:
        progress_text = f"已掌握 {total_mastered} 个 · {progress_text}"
    steps = state["steps"]
    latest = view["recent_steps"][-1] if view["recent_steps"] else None
    mode = stage.get("evidence_mode", "independent")
    if mode not in ("independent", "hands_on"):
        progress_text = f"{EVIDENCE[mode]} · 累计掌握 {total_mastered} 个节点"
    elif total and stage["status"] == "open":
        progress_text = f"本轮已独立做成 {done} / {total} 项 · 阶段进行中"
    map_title = "练习路线" if state["map"].get("mode") == "quick" else "五维领域全景图"
    harvest = ""
    if latest:
        outcome = latest["outcome"]
        if outcome == "pending":
            label = "最近行动 · 待反馈"
        elif is_prediction(latest) and outcome == "smooth":
            label = "已写出的预期"
        elif outcome == "gap":
            label = "最近一次尝试 · 遇到卡点"
        elif outcome in ("tool_issue", "unclear_prompt", "out_of_scope"):
            label = "最近一次尝试 · 需调整任务"
        else:
            label = "最近看见的变化"
        if latest.get("review"):
            label = "达标后复练 · " + attempt_label(latest)
        harvest = f'<aside class="harvest"><b>{label}</b><span>{h(latest["visible_result"])}</span></aside>'
    goal_status = "已达标" if stage["status"] == "completed" else "进行中"
    starter = action_card(stage, state["map"], latest)
    if not latest and total and done == total and stage["status"] == "open":
        starter = f'<div class="first"><b>对照目标</b><span>{h(view["next_action"])}</span></div>'
    if stage["status"] == "completed" and stage.get("evidence_summary"):
        when = "当时做到了" if latest and latest.get("review") else "这次做到了"
        starter = f'<div class="first"><b>{when}</b><span>{h(stage["evidence_summary"])}</span></div>'
    support = ""
    for gap in view["review_gaps"]:
        label = "优先巩固" if stage["status"] == "completed" and gap["stage"] == stage["number"] else "复练提醒"
        support += (f'<div class="first"><b>{label}</b><span>第 {gap["stage"]} 阶段 · {h(gap["name"])}'
                    f' · {h(gap["next_try"])}</span></div>')
    if view["interest"] or view["preference"]:
        support += (f'<details class="review"><summary>兴趣与练习偏好</summary><dl>'
                    f'{kv("最近想深入", view["interest"])}{kv("偏好的练法", view["preference"])}</dl></details>')
    criteria = "、".join(stage["success_criteria"])
    criteria_html = f'<p class="criteria">够用标准　{h(criteria)}</p>' if criteria else ""
    meter = (f'<progress value="{done}" max="{max(total, 1)}" aria-label="当前阶段独立做成的项目"></progress>'
             if mode in ("independent", "hands_on") else "")
    evidence = ""
    if stage.get("evidence_summary"):
        evidence += '<ul class="takeaways" aria-label="本阶段收获">' + "".join(
            f"<li>{h(item)}</li>" for item in stage["takeaways"]) + "</ul>"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{h(state['title'])} · Learn for Fun</title><style>{CSS}</style></head><body>
<header class="top"><div class="brand">{ICON} Learn for Fun</div></header>
<main><section class="hero"><div><div class="hero-meta"><span class="stage-tag">第 {stage['number']} 阶段</span>
<span>{goal_status} · {h(stage['title'])}</span></div><h1>{h(state['title'])}</h1><p>{h(stage['goal'])}</p>
{criteria_html}<div class="metrics">{meter}
<span>{progress_text}</span></div></div>{LANDSCAPE}</section>{starter}{support}{harvest}
<section class="panel" id="map"><div class="section-title"><h2>{map_title}</h2><small>{len(state['map']['nodes'])} 个节点</small></div>
{panorama(state['map'], status_counts, rows)}</section>
<section class="panel" id="practice"><div class="section-title"><h2>实践与原理沉淀墙</h2><small>{len(steps)} 次实操</small></div>{practice_wall(steps, stage['number'])}</section>
<section class="panel" id="next"><div class="section-title"><h2>一步一辐射</h2><small>下一步探索</small></div>{evidence}{paths(stage)}</section>
<section class="panel" id="history"><div class="section-title"><h2>历史阶段回顾</h2></div>{past_stages(state)}</section></main>
<footer>Learn for Fun · 学习手记　/　更新于 {h(state['updated_at'][:10])}</footer></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--root")
    parser.add_argument("--output", help="HTML 输出路径")
    args = parser.parse_args()
    folder = topic_dir(root_path(args.root), args.slug)
    if not folder.is_dir():
        raise Problem(f"主题不存在：{args.slug}")
    output = Path(args.output).expanduser().absolute() if args.output else folder / "dashboard.html"
    if output.suffix.lower() not in (".html", ".htm"):
        raise Problem("看板输出需要 .html 或 .htm 文件名")
    with folder_lock(folder):
        content = render(read_state(folder))
        output.parent.mkdir(parents=True, exist_ok=True)
        write_file(output, content, mode=0o644)
    print(output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, UnicodeError, Problem) as exc:
        sys.exit("学习看板错误：" + str(exc))
