#!/usr/bin/env python3
"""Learn for Fun 本地档案。所有读取命令均可用于只读档案。"""
import argparse
from collections import deque
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import unicodedata

DIMENSIONS = {"core": "核心路径", "prerequisites": "上游前置", "adjacent": "相邻跨界",
              "pitfalls": "新手易踩的坑", "radiation": "未来辐射区"}
STATUS = {"active": "本轮主线", "deferred": "暂缓延后", "mastered": "已掌握", "radiation": "未来辐射"}
ORIGINS = {"independent": "独立尝试", "assisted": "提示下尝试", "experience": "个人体验",
           "external": "外部反馈", "demo": "教练示范"}
KINDS = {"deepen": "精进深化", "upstream_downstream": "上下游衔接", "curiosity": "新好奇拓展"}
OUTCOMES = {"smooth": "顺畅", "assisted_ok": "经提示做成", "partial": "部分完成", "gap": "遇到卡点",
            "tool_issue": "工具问题", "unclear_prompt": "题意待澄清", "out_of_scope": "超出本轮范围",
            "pending": "待反馈"}
EVIDENCE = {"independent": "独立应用", "hands_on": "亲手实测", "guided": "跟做", "experience": "个人体验", "feedback": "获得外部反馈"}
ADVICE = {
    "await_observation": "已记录预期，实际操作结果待确认。用相同例子试一次即可。",
    "reduce_load": "先减负，只留一个轻动作，也可以今天收工。",
    "fix_task_not_downgrade": "先修工具、改题意或收回越界任务，保留原能力判断。",
    "step_down": "同一节点连续卡住，只拆小反复受阻的那一步。",
    "ready_to_advance_or_speed_up": "这次独立做顺了，可以跳过重复练习或增加一个变化。",
    "consolidate_or_try_independent": "保持步长，贴着作品讲透一处，必要时再独立试。",
    "acknowledge_action_wait_feedback": "认可已经做出的动作，外部效果待观察。",
    "observe": "先看眼前的变化，线索不足时保持当前步长。",
}


class Problem(ValueError):
    """可直接向使用者说明的输入或状态问题。"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def encode(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def obj(value, label):
    if not isinstance(value, dict):
        raise Problem(f"{label} 应为 JSON 对象")
    return value


def string(data, key, required=True):
    value = data.get(key, "")
    if not isinstance(value, str) or (required and not value.strip()):
        raise Problem(f"{key} 需要{'非空' if required else ''}文本")
    return value.strip()


def array(data, key, required=False):
    value = data.get(key, [])
    if not isinstance(value, list) or (required and not value):
        raise Problem(f"{key} 需要{'非空' if required else ''}列表")
    return value


def strings(data, key, required=False):
    values = array(data, key, required)
    if any(not isinstance(v, str) or not v.strip() for v in values):
        raise Problem(f"{key} 中每项都需要非空文本")
    return [v.strip() for v in values]


def choice(data, key, allowed):
    value = string(data, key)
    if value not in allowed:
        raise Problem(f"{key} 无效，可选值为 {' / '.join(allowed)}")
    return value


def root_path(root=None):
    # A working directory changes between sessions. Never silently redirect a write.
    home = Path(os.environ.get("LEARN_FOR_FUN_HOME") or "~/.learn-for-fun").expanduser()
    if not home.is_absolute():
        raise Problem("LEARN_FOR_FUN_HOME 需要固定的绝对路径，不能随工作目录变化")
    home = home.resolve()
    if root is not None and Path(root).expanduser().resolve() != home:
        raise Problem(f"档案入口固定为 {home}。请去掉 --root 后重试。旧档用 import-topic --from-root 复制；"
                      "独立测试请在全部命令中统一设置 LEARN_FOR_FUN_HOME 绝对路径")
    return home


def safe_slug(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w-]+", value) or len(value.encode()) > 180:
        raise Problem("slug 只接受简短的文字、数字、下划线与连字符")
    return value


def title_slug(title):
    base = unicodedata.normalize("NFKC", title).casefold()
    base = re.sub(r"[^\w]+", "-", base).strip("-_")[:42]
    return base or "topic-" + hashlib.sha256(title.encode()).hexdigest()[:8]


def topic_dir(root, slug):
    topics = root / "topics"
    folder = topics / safe_slug(slug)
    if topics.is_symlink() or folder.is_symlink():
        raise Problem("主题目录不能是符号链接")
    return folder


def read_state(folder):
    path = folder / "state.json"
    if not path.is_file():
        raise Problem(f"主题不存在：{folder.name}")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise Problem(f"档案无法解析：{path}") from exc
    if obj(state, "档案").get("schema_version") != 1:
        raise Problem(f"不支持的档案版本：{path}")
    # Interpret legacy entries in memory only. Reading an archive never rewrites it.
    if not isinstance(state.get("steps"), list) or not isinstance(state.get("stage"), dict) or not isinstance(state.get("map"), dict):
        raise Problem(f"档案缺少阶段、路线或记录：{path}")
    for step in state["steps"]:
        if is_prediction(step) and step["outcome"] == "smooth":
            step["evidence_kind"] = "prediction"
            if step["pace_advice"]["code"] == "ready_to_advance_or_speed_up":
                step["pace_advice"].update(code="await_observation", message=ADVICE["await_observation"])
    return state


@contextmanager
def folder_lock(folder):
    # All writers use the same directory inode on POSIX, including concurrent init.
    if os.name == "nt":
        import msvcrt
        with (folder / ".lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fd = os.open(folder, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)


def stage_file(path, content):
    handle = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with handle:
            handle.write(content)
        return Path(handle.name)
    except BaseException:
        Path(handle.name).unlink(missing_ok=True)
        raise


def write_file(path, content, *, mode=None):
    temp = stage_file(path, content)
    try:
        if mode is not None:
            temp.chmod(mode)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def new_stage(number, title, goal, criteria):
    return dict(number=number, title=title, goal=goal, success_criteria=criteria, status="open",
                started_at=now(), main_ids=[], selected_option=None)


def initial(data, slug):
    title, goal = string(data, "title"), string(data, "goal")
    state = dict(schema_version=1, slug=slug, title=title, created_at=now(), updated_at=now(),
                outcome_wish=string(data, "outcome_wish"), craft_wish=string(data, "craft_wish", False),
                learner_background=string(data, "learner_background", False),
                stage=new_stage(1, title, goal, strings(data, "success_criteria")),
                map=empty_map(), steps=[], history=[])
    configure_stage(state, data)
    return state


def configure_stage(state, data):
    stage = state["stage"]
    stage["evidence_mode"] = choice(data, "evidence_mode", EVIDENCE) if "evidence_mode" in data else "independent"
    if "first_try" not in data:
        return
    action = string(data, "first_try")
    if not stage["success_criteria"]:
        raise Problem("轻量练习需要提供 success_criteria，说明看见什么就够")
    key = f"quick-{stage['number']}"
    used = {n["id"] for n in state["map"]["nodes"]}
    while key in used:
        key += "-1"
    signal = "、".join(stage["success_criteria"])
    state["map"]["nodes"].append(node_record(dict(id=key, name=stage["title"], dimension="core",
                                                 status="active", use=action, enough=signal)))
    state["map"].update(summary=stage["goal"], mode="quick",
                        first_step=dict(material="", learner_choice=action, signal=signal))
    stage["main_ids"] = [key]


def empty_map():
    return dict(summary="", dimensions=dict.fromkeys(DIMENSIONS, ""), nodes=[], review_note={}, first_step={})


def node_record(raw):
    data = obj(raw, "节点")
    node = {key: string(data, key) for key in ("id", "name")}
    node["dimension"] = choice(data, "dimension", DIMENSIONS)
    if "requires_observation" in data:
        if not isinstance(data["requires_observation"], bool):
            raise Problem("requires_observation 必须是布尔值")
        node["requires_observation"] = data["requires_observation"]
    node["status"] = choice(data, "status", STATUS)
    for key in ("use", "enough", "defer_until", "if_removed"):
        node[key] = string(data, key, node["status"] == "active" and key in ("use", "enough"))
    node["depends_on"] = strings(data, "depends_on")
    node["sources"] = []
    for item in array(data, "sources"):
        source = obj(item, "来源")
        node["sources"].append({k: string(source, k, k == "title") for k in ("title", "url", "note")})
    return node


def check_edges(nodes):
    ids = {n["id"] for n in nodes}
    if len(ids) != len(nodes):
        raise Problem("节点 ID 重复")
    children = {key: [] for key in ids}
    degree = {}
    for node in nodes:
        degree[node["id"]] = len(node["depends_on"])
        for dep in node["depends_on"]:
            if dep not in ids:
                raise Problem(f"前置节点不存在：{dep}")
            children[dep].append(node["id"])
    queue = deque(key for key, count in degree.items() if not count)
    seen = 0
    while queue:
        seen += 1
        for child in children[queue.popleft()]:
            degree[child] -= 1
            if not degree[child]:
                queue.append(child)
    if seen != len(nodes):
        raise Problem("节点依赖形成循环，请检查前置关系")


def track_plan(state, old, nodes, first):
    """A change of route retires suggestions. Only changes of standard retire evidence."""
    stage = state["stage"]
    previous = {n["id"]: n for n in state["map"]["nodes"]}
    main = {n["id"]: n for n in nodes if n["id"] in stage["main_ids"]}
    changed = any(old.get(k) != stage.get(k) for k in ("goal", "evidence_mode", "success_criteria"))
    affected = set()
    if changed:
        affected.update(step["node_id"] for step in state["steps"] if step["stage"] == stage["number"])
    # The first detailed map refines a quick node under the same stage contract.
    for key, node in main.items():
        prior = previous.get(key)
        if prior and ((state["map"].get("mode") != "quick" and prior["enough"] != node["enough"])
                      or needs_observation(old, prior) != needs_observation(stage, node)):
            affected.add(key)
    if not (changed or affected or old["main_ids"] != stage["main_ids"]
            or first != state["map"]["first_step"]):
        return
    end = len(state["steps"])
    stage["route_after"] = end
    cutoffs = stage.setdefault("evidence_after", {})
    # Retired nodes cannot silently regain credit if their IDs are reused later.
    for key in affected | (set(old["main_ids"]) - set(main)):
        cutoffs[key] = end
        stage.get("rechecked", {}).pop(key, None)
    if any(step["stage"] == stage["number"] for step in state["steps"]):
        stage.setdefault("revisions", []).append(dict(after_step=end, goal=old["goal"],
            success_criteria=old["success_criteria"], main_ids=old["main_ids"],
            evidence_mode=old.get("evidence_mode", "independent"), affected=sorted(affected),
            standards={k: previous[k]["enough"] for k in affected if k in previous}))


def set_map(state, data):
    old_stage = dict(state["stage"])
    # A learner may clarify the original wish while the same stage is still open.
    if "goal" in data:
        state["stage"]["goal"] = string(data, "goal")
    if "success_criteria" in data:
        state["stage"]["success_criteria"] = strings(data, "success_criteria")
    update_wishes(state, data)
    if "evidence_mode" in data:
        state["stage"]["evidence_mode"] = choice(data, "evidence_mode", EVIDENCE)
    dims = obj(data.get("dimensions"), "dimensions")
    dimensions = {k: string(dims, k, False) for k in DIMENSIONS}
    if set(dims) != set(DIMENSIONS):
        raise Problem("dimensions 需要五维分类：" + " / ".join(DIMENSIONS))
    review = obj(data.get("review_note"), "review_note")
    note = {"method": choice(review, "method", ("subagent_review", "self_check"))}
    for key in ("added", "removed", "uncertain"):
        note[key] = "；".join(strings(review, key)) if isinstance(review.get(key), list) else string(review, key, False)
    first = obj(data.get("first_step"), "first_step")
    first = {k: string(first, k) for k in ("material", "learner_choice", "signal")}
    nodes = [node_record(n) for n in array(data, "nodes", True)]
    by_id = {n["id"]: n for n in nodes}
    # Keep acquired skills (and their prerequisites) addressable when the next map is smaller.
    previous = {n["id"]: n for n in state["map"]["nodes"]}
    for node in nodes:
        old = previous.get(node["id"], {})
        if old.get("requires_observation") and "requires_observation" not in node:
            node["requires_observation"] = True
        if node["status"] == "mastered" and previous.get(node["id"], {}).get("status") != "mastered":
            raise Problem("新掌握节点请先记录本人实践，再用 complete-stage 核验证据")
    keep = deque(n["id"] for n in previous.values() if n["status"] == "mastered")
    visited = set()
    while keep:
        key = keep.popleft()
        if key in visited:
            continue
        visited.add(key)
        old = previous[key]
        if key not in by_id:
            retained = deepcopy(old)
            if retained["status"] == "active":
                retained["status"] = "deferred"
            by_id[key] = retained
            nodes.append(retained)
        if old["status"] == "mastered":
            if old["enough"] != by_id[key]["enough"] or needs_observation({}, old) != needs_observation({}, by_id[key]):
                raise Problem(f"{key} 已按旧标准掌握。提高要求请用新节点，保留原能力作为前置")
            by_id[key]["status"] = "mastered"
        keep.extend(dep for dep in by_id[key]["depends_on"] if dep in previous)
    check_edges(nodes)
    old_main = state["stage"]["main_ids"]
    state["stage"]["main_ids"] = [n["id"] for n in nodes if n["status"] == "active" or
                                  (n["status"] == "mastered" and n["id"] in old_main)]
    track_plan(state, old_stage, nodes, first)
    state["map"] = dict(summary=string(data, "summary"), dimensions=dimensions, nodes=nodes,
                        first_step=first, review_note=note)


def is_prediction(step):
    # Old logs sometimes recorded a successful prediction as independent/smooth.
    # Explicit negative observations also take precedence over a mistaken tag.
    if step.get("evidence_kind") == "prediction":
        return True
    result = step["visible_result"]
    pending = (r"(?:尚未|还未|还没(?:有)?|未曾|并未|没有|暂未|未)"
               r"(?:在手机上|在电脑上|实际|亲手|亲自|真正|进行|实机|上手|手机|过){0,4}"
               r"(?:点击|点过|实测|实操|操作|运行|动手|试过|试用|上机验证)")
    return bool(re.search(pending + r"|(?:实测|实操|点击|上机|实际操作|实际结果|实际运行|手机验证)(?:仍然?|还|尚)?(?:待做|待办|待确认|待验证|待观察|未做|留到|留待)|仅为预期|只写了预期|还没点[过开，。]|还没点$", result))


def needs_observation(stage, node):
    return stage.get("evidence_mode") == "hands_on" or node.get("requires_observation", False)


def pace(steps, step):
    node = step["node_id"]
    recent = []
    if node:
        for record in reversed(steps):
            if record["node_id"] == node and record["stage"] == step["stage"]:
                recent.append(record)
                if len(recent) == 3:
                    break
    outcome = step["outcome"]
    if step["load_signal"] in ("tired", "short_time"):
        code = "reduce_load"
    elif outcome in ("tool_issue", "unclear_prompt", "out_of_scope"):
        code = "fix_task_not_downgrade"
    elif len(recent) >= 2 and all(s["outcome"] == "gap" for s in recent[:2]):
        code = "step_down"
    elif outcome == "smooth" and is_prediction(step):
        code = "await_observation"
    elif outcome == "smooth" and step["origin"] == "independent":
        code = "ready_to_advance_or_speed_up"
    elif outcome in ("assisted_ok", "partial"):
        code = "consolidate_or_try_independent"
    elif outcome == "pending":
        code = "acknowledge_action_wait_feedback"
    else:
        code = "observe"
    return dict(code=code, message=ADVICE[code], node_id=node,
                recent_outcomes=[s["outcome"] for s in reversed(recent)])


def log_step(state, data):
    stage = state["stage"]
    target = str(data.get("stage", stage["number"]))
    mapping = state["map"]
    if target != str(stage["number"]):
        stage = next((s for s in state["history"] if str(s["number"]) == target), None)
        if not stage:
            raise Problem("找不到要复练的阶段，请核对阶段号")
        mapping = stage["map"]
    nodes = {n["id"]: n for n in mapping["nodes"]}
    node = string(data, "node_id", False)
    if not node and len(stage["main_ids"]) == 1:
        node = stage["main_ids"][0]
    if node and node not in nodes:
        raise Problem(f"实操关联的节点不存在：{node}")
    step = {k: string(data, k) for k in ("action", "visible_result")}
    step.update(node_id=node, node_name=nodes[node]["name"] if node else "",
                stage=stage["number"], timestamp=now(), origin=choice(data, "origin", ORIGINS),
                review=stage["status"] == "completed", next_try=string(data, "next_try", False),
                outcome=choice(data, "outcome", OUTCOMES), principle=string(data, "principle", False),
                learner_note=string(data, "learner_note", False),
                load_signal=choice({"load_signal": data.get("load_signal", "normal")}, "load_signal",
                                   ("normal", "tired", "short_time", "eager")))
    kind = choice(data, "evidence_kind", ("answer", "prediction", "observed")) if "evidence_kind" in data else "answer"
    if kind == "observed" and (is_prediction(step) or re.match(r"^(?:预计|预期(?:是|会|应|为|[：:])|猜测|应该会|如果|假如)", step["visible_result"].strip())):
        raise Problem("结果仍注明尚未操作，请用 prediction 记录预期，看到实际结果后再记 observed")
    if kind == "observed" and step["origin"] in ("external", "demo"):
        raise Problem("外部反馈或教练演示不能记为本人实测")
    unverified = (kind == "answer" and step["origin"] == "independent"
                  and needs_observation(stage, nodes.get(node, {})))
    if step["outcome"] == "smooth" and (is_prediction(step) or unverified):
        kind = "prediction"
    step["evidence_kind"] = kind
    state["steps"].append(step)
    start = stage.get("route_after", 0)
    step["pace_advice"] = pace(state["steps"][start:], step)
    return step["pace_advice"]


def update_wishes(state, data):
    for key in ("outcome_wish", "craft_wish"):
        if key in data:
            state[key] = string(data, key, key == "outcome_wish")


PROFILE = {"learner_background": "已有基础", "interest": "最近想深入", "preference": "偏好的练法"}
IGNORED = ("tool_issue", "unclear_prompt", "out_of_scope")


def update_profile(state, data):
    changes = {}
    for key in PROFILE:
        if key in data:
            value = string(data, key, False)
            if state.get(key, "") != value:
                changes[key] = dict(before=state.get(key, ""), after=value)
                state[key] = value
    if changes:
        state.setdefault("profile_history", []).append(dict(stage=state["stage"]["number"],
            after_step=len(state["steps"]), timestamp=now(), changes=changes))


def latest_attempts(state, stage, *, include_old=False):
    latest = {}
    feedback = {}
    for index, step in enumerate(state["steps"], 1):
        if step["stage"] != stage["number"] or step.get("review") or step["origin"] == "demo":
            continue
        key = step["node_id"]
        if (not include_old and index <= stage.get("evidence_after", {}).get(key, 0)
                and index != stage.get("rechecked", {}).get(key, {}).get("step")):
            continue
        if step["outcome"] in IGNORED:
            continue
        bucket = feedback if step["origin"] == "external" else latest
        bucket[step["node_id"]] = (index, step)

    return latest, feedback


def qualifies(step, need, stage, nodes):
    if is_prediction(step):
        return False
    if needs_observation(stage, nodes.get(step["node_id"], {})) and need != "feedback":
        if step.get("evidence_kind") != "observed":
            return False
    result = re.sub(r"[\W_]+", "", step["visible_result"]).lower()
    if not result or re.fullmatch(r"(?:嗯+|好[的了]?|懂了?|明白了?|知道了|了解了?|继续|下一步|ok)+", result):
        return False
    pair = (step["origin"], step["outcome"])
    if need == "feedback":
        return pair == ("external", "smooth")
    if pair == ("independent", "smooth"):
        return True
    if need == "experience" and pair == ("experience", "smooth"):
        return True
    return need in ("guided", "experience") and pair == ("assisted", "assisted_ok")


def recheck(state, data):
    """Re-evaluate an existing work sample without inventing a new attempt."""
    stage = state["stage"]
    key, reason = string(data, "node_id"), string(data, "reason")
    number = str(data.get("step", ""))
    latest, feedback = latest_attempts(state, stage, include_old=True)
    mode = stage.get("evidence_mode", "independent")
    record = (feedback if mode == "feedback" else latest).get(key)
    if not record or key not in stage["main_ids"] or str(record[0]) != number:
        raise Problem("请指定本轮主线在原标准下的最近有效记录序号")
    index, step = record
    nodes = {n["id"]: n for n in state["map"]["nodes"]}
    if (index > stage.get("evidence_after", {}).get(key, 0) or not qualifies(step, mode, stage, nodes)
            or stage.get("rechecked", {}).get(key, {}).get("step") == index):
        raise Problem("该记录无需复核或不符合当前证据条件")
    entry = dict(step=index, reason=reason, timestamp=now(), node_id=key)
    stage.setdefault("rechecked", {})[key] = entry
    stage.setdefault("recheck_history", []).append(entry)


def evidence_for(state, stage, mastered):
    """Reference actual attempts by their 1-based position in the append-only log."""
    mode = stage.get("evidence_mode", "independent")
    latest, feedback = latest_attempts(state, stage)
    nodes = {n["id"]: n for n in state["map"]["nodes"]}
    refs = set()
    for key in mastered:
        if key not in latest and stage.get("evidence_after", {}).get(key):
            raise Problem(f"{key} 标准或路线已变，请按新标准复核旧作品或补充证据")
        if key not in stage["main_ids"]:
            raise Problem(f"{key} 不在本轮主线中，请核对节点")
        if key in latest and latest[key][1]["outcome"] == "smooth" and (is_prediction(latest[key][1]) or
                              (needs_observation(stage, nodes[key]) and latest[key][1].get("evidence_kind") != "observed")):
            raise Problem(f"{key} 尚缺本人实测证据。预期不能代替实测，已有实际观察请用 log-step --evidence-kind observed 记录")
        if key not in latest or not qualifies(latest[key][1], "independent", stage, nodes):
            raise Problem(f"{key} 缺少本阶段本人独立完成的证据。已有解释或作品可用 log-step 关联该节点，无需重复出题")
        refs.add(latest[key][0])
    # A predicted result must not disappear when only the written part is submitted.
    for key in stage["main_ids"]:
        if key in mastered or not needs_observation(stage, nodes[key]):
            continue
        if key not in latest or not qualifies(latest[key][1], mode if mode in ("guided", "experience") else "independent", stage, nodes):
            raise Problem(f"{key} 尚缺本人实测证据，请保留进行中")
        refs.add(latest[key][0])
    if mode in ("independent", "hands_on") and stage["main_ids"] and not mastered:
        raise Problem("独立应用达标需要指定有证据的主线节点 mastered_nodes")
    if mode not in ("independent", "hands_on") or not refs:
        records = feedback if mode == "feedback" else latest
        candidates = [i for key, (i, step) in records.items()
                      if (not stage["main_ids"] or key in stage["main_ids"]) and qualifies(step, mode, stage, nodes)]
        if not candidates:
            raise Problem(f"本阶段缺少「{EVIDENCE[mode]}」的有效证据，请核对已有记录或保留进行中")
        refs.add(max(candidates))
    return sorted(refs)


def complete(state, data):
    options = []
    for raw in array(data, "next_options", True):
        option = obj(raw, "辐射选项")
        item = {k: string(option, k) for k in ("id", "title", "relation", "gain", "first_try")}
        item["kind"] = choice(option, "kind", KINDS)
        options.append(item)
    if len(options) > 3 or len({o["id"] for o in options}) != len(options):
        raise Problem("辐射选项需要 1～3 项，且 ID 唯一")
    mastered = strings(data, "mastered_nodes")
    nodes = {n["id"]: n for n in state["map"]["nodes"]}
    for key in mastered:
        if key not in nodes:
            raise Problem(f"掌握的节点不存在：{key}")
    stage = state["stage"]
    if len(set(mastered)) != len(mastered):
        raise Problem("掌握节点重复")
    refs = evidence_for(state, stage, mastered)
    summary_text = string(data, "evidence_summary")
    # Secondary guard for claims of execution in older, answer-only archives.
    claims_run = r"(?:已(?:经)?在(?:手机|电脑|浏览器|设备)(?:上|端|中)?(?:实际|亲自|亲手)?完成|(?:实际|亲自|亲手|已经|已)(?:实测|点击|点过|运行|操作|试用|勾选)|(?:手机|电脑|设备|页面|浏览器)(?:上|端)?(?:已|完成)?实测通过)"
    if re.search(claims_run, summary_text):
        if not any(state["steps"][i - 1].get("evidence_kind") == "observed" for i in refs):
            raise Problem("达标描述包含实测结论，但没有对应的 observed 证据。只描述已完成的部分，或记录真实操作结果")
    for key in mastered:
        nodes[key]["status"] = "mastered"
    stage.update(evidence_steps=refs, status="completed", ended_at=now(), evidence_summary=summary_text,
                 mastered_nodes=mastered, takeaways=strings(data, "takeaways", True), next_options=options)
    state["history"].append(dict(**deepcopy(stage), map=deepcopy(state["map"]),
                                 outcome_wish=state["outcome_wish"], craft_wish=state["craft_wish"],
                                 learner_background=state["learner_background"], interest=state.get("interest", ""),
                                 preference=state.get("preference", "")))


def expand(state, data):
    current = state["stage"]
    if current["status"] != "completed":
        raise Problem("当前阶段尚未达标，请先记录达标证据")
    option_id = string(data, "option_id", False)
    selected = next((o for o in current["next_options"] if o["id"] == option_id), None)
    if option_id and not selected:
        raise Problem(f"辐射选项不存在：{option_id}")
    goal = string(data, "goal", False) or (selected and selected["gain"])
    if not goal:
        raise Problem("开启新阶段需要 option_id 或 goal")
    title = string(data, "title", False) or (selected["title"] if selected else goal)
    update_wishes(state, data)
    stage = new_stage(current["number"] + 1, title, goal, strings(data, "success_criteria"))
    stage["selected_option"] = selected
    state["stage"] = stage
    previous = state["map"]["nodes"]
    state["map"] = empty_map()
    for node in previous:
        if node["status"] == "active":
            node["status"] = "deferred"
    state["map"]["nodes"] = previous
    configure_stage(state, data)


def main_progress(state):
    stage = state["stage"]
    nodes = {n["id"]: n for n in state["map"]["nodes"]}
    attempts, feedback = latest_attempts(state, stage)
    earlier, earlier_feedback = latest_attempts(state, stage, include_old=True)
    rows = []
    mode = stage.get("evidence_mode", "independent")
    for key in stage["main_ids"]:
        node = nodes[key]
        record = (feedback if mode == "feedback" else attempts).get(key)
        index, step = record or (None, None)
        prior = (earlier_feedback if mode == "feedback" else earlier).get(key) if not record else None
        qualified = bool(step and qualifies(step, mode, stage, nodes))
        mastered = node["status"] == "mastered"
        if mastered:
            label = "已掌握"
        elif qualified:
            label = "已独立做成" if step["origin"] == "independent" else attempt_label(step)
        elif step:
            label = "待核对" if step["outcome"] == "smooth" and not is_prediction(step) else attempt_label(step)
        else:
            label = "待核对旧成果" if prior else "待尝试"
        rows.append(dict(id=key, name=node["name"], label=label, step=index,
                         result=step["visible_result"] if step else "",
                         old_step=prior[0] if prior else None, old_result=prior[1]["visible_result"] if prior else "",
                         done=mastered or (qualified and step["origin"] == "independent")))
    return rows


def review_gaps(state):
    """Keep the last unresolved review per skill without editing a completed snapshot."""
    pending = {}
    stages = {s["number"]: s for s in state["history"]}
    for i, step in enumerate(state["steps"], 1):
        if not step.get("review") or step["origin"] == "demo" or step["outcome"] in IGNORED:
            continue
        key = (step["stage"], step["node_id"])
        stage = stages.get(key[0])
        if not stage:
            continue
        need = "independent" if key[1] in stage["mastered_nodes"] else stage.get("evidence_mode", "independent")
        if step["origin"] == "external" and need != "feedback":
            continue
        if key in pending:
            nodes = {n["id"]: n for n in stage["map"]["nodes"]}
            if qualifies(step, need, stage, nodes):
                pending.pop(key)
                continue
        if step["outcome"] in ("gap", "partial") or (step["outcome"] == "assisted_ok" and key in pending):
            pending[key] = dict(stage=key[0], node_id=key[1], name=step.get("node_name") or step["action"],
                step=i, result=step["visible_result"], next_try=step.get("next_try") or "只复练上次卡住的一步")
    return sorted(pending.values(), key=lambda x: -x["step"])


def route_steps(state):
    stage = state["stage"]
    return [s for s in state["steps"][stage.get("route_after", 0):]
            if s["stage"] == stage["number"] and (s.get("review") or not s["node_id"]
            or not stage["main_ids"] or s["node_id"] in stage["main_ids"])]


def next_action(s):
    if s["status"] == "completed":
        return next((g["next_try"] for g in s["review_gaps"] if g["stage"] == s["stage"]), "")
    if s["recent_steps"]:
        return s["recent_steps"][-1].get("next_try", "")
    if s["main_progress"] and all(row["done"] for row in s["main_progress"]):
        return "对照阶段目标检查已有成果，够用就收口。"
    return s["first_step"].get("learner_choice") or (s["selected_option"] or {}).get("first_try", "")


def summary(state):
    stage = state["stage"]
    nodes = state["map"]["nodes"]
    rows = main_progress(state)
    done, total = sum(row["done"] for row in rows), len(rows)
    compact = dict(slug=state["slug"], title=state["title"], stage=stage["number"], status=stage["status"],
                   goal=stage["goal"], success_criteria=stage["success_criteria"], updated_at=state["updated_at"],
                   completed_main=done, total_main=total, outcome_wish=state["outcome_wish"],
                   craft_wish=state["craft_wish"], learner_background=state["learner_background"])
    for key in ("mastered", "active", "deferred", "radiation"):
        compact[key] = [n["name"] for n in nodes if n["status"] == key]
    compact["observation_ids"] = [n["id"] for n in nodes if n["id"] in stage["main_ids"] and needs_observation(stage, n)]
    compact.update(recent_steps=route_steps(state)[-3:], main_progress=rows, review_gaps=review_gaps(state),
                   interest=state.get("interest", ""), preference=state.get("preference", ""),
                   mode=state["map"].get("mode", "full"), main_ids=stage["main_ids"],
                   evidence_mode=stage.get("evidence_mode", "independent"), evidence_steps=stage.get("evidence_steps", []),
                   last_review=next((s for s in reversed(state["steps"]) if s.get("review")), None),
                   first_step=state["map"]["first_step"],
                   next_options=stage.get("next_options", []), selected_option=stage["selected_option"],
                   evidence_summary=stage.get("evidence_summary", ""))
    compact["next_action"] = next_action(compact)
    compact["recheck_ids"] = [row["id"] for row in rows if row["old_step"] and stage["status"] == "open"]
    return compact


def joined(items):
    return "、".join(items) or "暂无"


def result_label(step):
    prefix = "达标后复练 · " if step.get("review") else ""
    return prefix + attempt_label(step)


def attempt_label(step):
    origin, outcome = step["origin"], step["outcome"]
    if is_prediction(step) and outcome == "smooth":
        return "已写出预期 · 待实测"
    if step.get("evidence_kind") == "observed" and (origin, outcome) == ("independent", "smooth"):
        return "本人独立实测"
    if (origin, outcome) == ("independent", "smooth"):
        return "独立完成"
    if (origin, outcome) == ("assisted", "assisted_ok"):
        return "提示下完成"
    if (origin, outcome) == ("external", "pending"):
        return "等待外部反馈"
    return f"{ORIGINS[origin]} · {OUTCOMES[outcome]}"


def learning_notes(s):
    notes = []
    if s["interest"] or s["preference"]:
        notes.append(" · ".join(PROFILE[k] + "｜" + s[k] for k in ("interest", "preference") if s[k]))
    if s["status"] == "open" and s["main_progress"]:
        done = [r["name"] for r in s["main_progress"] if r["done"]]
        pending = [r["name"] + "（" + r["label"] + "）" for r in s["main_progress"] if not r["done"]]
        if done:
            notes.append("本轮已独立做成｜" + joined(done))
        if pending:
            notes.append("仍在练｜" + joined(pending))
    if s["review_gaps"]:
        notes.append("复练待巩固｜" + joined([f'第 {g["stage"]} 阶段 {g["name"]} · {g["next_try"]}'
                                            for g in s["review_gaps"]]))
    return notes


def text_summary(s):
    lines = [f"{s['title']} · 第 {s['stage']} 阶段 · " + ("已达标" if s["status"] == "completed" else "进行中"),
             "目标｜" + s["goal"], "想做成｜" + s["outcome_wish"], "想学会｜" + (s["craft_wish"] or "待探索"),
             "已有基础｜" + (s["learner_background"] or "待观察"), "达标条件｜" + joined(s["success_criteria"])]
    for k in ("mastered", "active", "deferred", "radiation"):
        lines.append(STATUS[k] + "｜" + joined(s[k]))
    lines.append("达标方式｜" + EVIDENCE[s["evidence_mode"]])
    if s["observation_ids"]:
        lines.append("需要本人实测｜" + joined(s["observation_ids"]))
    if s["selected_option"]:
        lines.append("已选方向｜" + s["selected_option"]["title"])
    lines.extend(learning_notes(s))
    for step in s["recent_steps"]:
        lines.append(f"• {result_label(step)} · {step['action']} → {step['visible_result']}｜{step['pace_advice']['message']}")
    review = s["last_review"]
    if review and review["stage"] != s["stage"]:
        lines.append(f"第 {review['stage']} 阶段复练｜{review['action']} → {review['visible_result']}")
    if s["next_action"] and s["status"] == "open":
        lines.append(("接着试｜" if s["recent_steps"] else "先试｜") + s["next_action"])
    if s["evidence_summary"]:
        lines.append("阶段证据｜" + s["evidence_summary"])
    lines.append("可选下一步｜" + joined([o["title"] for o in s["next_options"]]))
    return "\n".join(lines)


def digest(state):
    s = summary(state)
    lines = [f"## {s['title']} · 学习接续卡", f"- 第 {s['stage']} 阶段（" +
             ("已达标" if s["status"] == "completed" else "进行中") + "）｜" + s["goal"],
             "- 够用标准｜" + joined(s["success_criteria"]), "- 已掌握｜" + joined(s["mastered"][:4]),
             "- 目前主线｜" + joined(s["active"][:4]), "- 暂缓｜" + joined(s["deferred"][:3])]
    if s["recent_steps"]:
        step = s["recent_steps"][-1]
        lines += [f"- 最近一次（{result_label(step)}）｜{step['action']} → {step['visible_result']}",
                  "- 节奏｜" + step["pace_advice"]["message"]]
        if step["principle"]:
            lines.append("- 懂了｜" + step["principle"])
    if s["evidence_summary"]:
        lines.append("- 达标证据｜" + s["evidence_summary"])
    lines.extend("- " + note for note in learning_notes(s))
    if s["next_action"] and s["status"] == "open":
        lines.append("- 可以接着试｜" + s["next_action"])
    elif s["next_options"] and not s["next_action"]:
        lines.append("- 下一步可选｜" + joined([o["title"] for o in s["next_options"]]))
    flat = [" ".join(line.split()) for line in lines]
    return "\n".join(line if len(line) <= 150 else line[:149] + "…" for line in flat)


def roadmap(state):
    stage, mapping = state["stage"], state["map"]
    lines = ["# " + state["title"] + " · 领域路线图", "", f"第 {stage['number']} 阶段 · {stage['title']}",
             "", "当前目标：" + stage["goal"], "够用标准：" + joined(stage["success_criteria"]), "",
             mapping["summary"] or "当前路线待补全。"]
    names = {n["id"]: n["name"] for n in mapping["nodes"]}
    for dim, label in DIMENSIONS.items():
        if mapping.get("mode") == "quick" and not any(n["dimension"] == dim for n in mapping["nodes"]):
            continue
        lines += ["", "## " + label, "", mapping["dimensions"][dim]]
        for n in mapping["nodes"]:
            if n["dimension"] != dim:
                continue
            lines += ["", f"### {n['name']} · {STATUS[n['status']]}",
                      "", "- 用在：" + (n["use"] or "待定"), "- 够用：" + (n["enough"] or "待定")]
            for heading, value in [("前置", "、".join(names[k] for k in n["depends_on"])),
                                   ("延后至", n["defer_until"]), ("删掉的影响", n["if_removed"])]:
                if value:
                    lines.append(f"- {heading}：{value}")
            for source in n["sources"]:
                lines.append(f"- 依据：{source['title']} {source['url']} {source['note']}".rstrip())
    review = mapping["review_note"]
    if review:
        lines += ["", "## 路线复核", "", "方式：" + review["method"]]
        for key, label in (("added", "补入"), ("removed", "延后或删去"), ("uncertain", "待核实")):
            lines.append(f"- {label}：{review[key] or '无'}")
    first = mapping["first_step"]
    if first:
        lines += ["", "## 最快见效第一步", "", "材料：" + first["material"],
                  "由你决定：" + first["learner_choice"], "看变化：" + first["signal"]]
    elif stage["selected_option"]:
        lines += ["", "先试：" + stage["selected_option"]["first_try"]]
    return "\n".join(lines) + "\n"


def progress(state):
    lines = ["# " + state["title"] + " · 成长记录"]
    current = summary(state)
    lines.extend(["", *learning_notes(current)])
    if current["status"] == "open" and current["next_action"]:
        lines.append("接着试｜" + current["next_action"])
    stages = {s["number"]: s for s in state["history"]}
    stages[state["stage"]["number"]] = state["stage"]
    for number, stage in stages.items():
        lines += ["", f"## 第 {number} 阶段 · {stage['title']}", "", stage["goal"]]
        for step in state["steps"]:
            if step["stage"] != number:
                continue
            lines += ["", f"### {step['action']}", "", f"{step['timestamp']} · {result_label(step)}",
                      "", "变化：" + step["visible_result"]]
            if step["principle"]:
                lines.append("原理：" + step["principle"])
            if step["learner_note"]:
                lines.append("感受：" + step["learner_note"])
            lines.append("节奏：" + step["pace_advice"]["message"])
        for check in stage.get("recheck_history", []):
            lines.append(f'复核原记录 {check["step"]}｜{check["reason"]}')
        if stage["status"] == "completed":
            lines += ["", "达标证据：" + stage["evidence_summary"], "", *["- " + t for t in stage["takeaways"]]]
            for option in stage["next_options"]:
                lines.append(f"- {option['title']}（{KINDS[option['kind']]}）：{option['first_try']}")
    return "\n".join(lines) + "\n"


def save(folder, state):
    # Stage the complete generation before publishing. state.json is the commit point.
    state["updated_at"] = now()
    files = {"roadmap.md": roadmap(state), "progress.md": progress(state), "state.json": encode(state) + "\n"}
    temps = {}
    previous = {}
    replaced = []
    try:
        for name, content in files.items():
            path = folder / name
            temps[path] = stage_file(path, content)
            if name != "state.json":
                previous[path] = path.read_text(encoding="utf-8") if path.exists() else None
        for path, temp in temps.items():
            temp.replace(path)
            replaced.append(path)
    except OSError:
        for path in replaced:
            if previous[path] is None:
                path.unlink(missing_ok=True)
            else:
                write_file(path, previous[path])
        raise
    finally:
        for temp in temps.values():
            temp.unlink(missing_ok=True)


READ_ONLY_COMMANDS = {"list", "show", "export-digest"}

ATTEMPT_FIELDS = "action visible_result origin outcome principle learner_note load_signal next_try evidence_kind"
FIELDS = {
    "import-topic": ("slug from_root", ""),
    "init": ("slug title goal outcome_wish craft_wish learner_background evidence_mode first_try " + ATTEMPT_FIELDS, "success_criteria"),
    "set-map": ("slug goal outcome_wish craft_wish learner_background evidence_mode", "success_criteria"),
    "log-step": ("slug node_id stage " + ATTEMPT_FIELDS, ""),
    "complete-stage": ("slug evidence_summary next_options", "mastered_nodes takeaways"),
    "expand": ("slug option_id goal title outcome_wish craft_wish learner_background evidence_mode first_try", "success_criteria"),
    "profile": ("slug", ""), "recheck": ("slug node_id step reason", ""),
    "list": ("", ""), "show": ("slug", ""), "export-digest": ("slug", ""),
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Problem("命令参数有误（用 --help 查看用法）：" + message)


def parse_input():
    parser = Parser(description=__doc__)
    parser.add_argument("--root", help="可省略，仅用于核对当前固定档案目录")
    subs = parser.add_subparsers(dest="command", required=True)
    for cmd, (single, repeatable) in FIELDS.items():
        p = subs.add_parser(cmd)
        if cmd == "init":
            p.description = ("建档必填 title、goal、outcome_wish。首轮已有本人作品时，轻量模式用 first_try 和 "
                             "success_criteria 建节点，同时传 action、visible_result（保留原稿）、origin、outcome "
                             "及 next_try（本轮提示原话）。仅有练习计划时省略这些记录字段。")
        p.add_argument("--root", default=argparse.SUPPRESS, help="可省略，必须与固定档案目录一致")
        source = p.add_mutually_exclusive_group()
        value_options = {} if cmd in READ_ONLY_COMMANDS else {"nargs": "?", "const": "-"}
        source.add_argument("--json", metavar="JSON", help="JSON 对象，- 表示标准输入", **value_options)
        source.add_argument("--file", help="UTF-8 JSON 文件")
        if cmd in ("profile", "init", "set-map", "log-step", "expand"):
            single += "".join(" " + key for key in PROFILE if key not in single.split())
        for key in single.split():
            help_text = "JSON 列表" if key == "next_options" else None
            if cmd == "init" and key in ("origin", "outcome"):
                values = ORIGINS if key == "origin" else OUTCOMES
                help_text = " / ".join(f"{code}（{label}）" for code, label in values.items())
            p.add_argument("--" + key.replace("_", "-"), help=help_text)
        for key in repeatable.split():
            p.add_argument("--" + key.replace("_", "-"), action="append", help="列表项，可重复传入")
        if cmd in ("list", "show"):
            p.add_argument("--format", choices=("text", "json"), default="text")
    args = vars(parser.parse_args())
    cmd, root, fmt = args.pop("command"), root_path(args.pop("root")), args.pop("format", None)
    raw, file = args.pop("json"), args.pop("file")
    if file:
        raw = Path(file).read_text(encoding="utf-8")
    elif raw == "-" or (cmd not in READ_ONLY_COMMANDS and raw is None and not sys.stdin.isatty()):
        raw = sys.stdin.read()
    try:
        data = obj(json.loads(raw), "输入") if raw and raw.strip() else {}
        if args.get("next_options") is not None:
            args["next_options"] = json.loads(args["next_options"])
    except json.JSONDecodeError as exc:
        raise Problem(f"JSON 格式有误，第 {exc.lineno} 行第 {exc.colno} 列") from exc
    data.update({key: value for key, value in args.items() if value is not None})
    return cmd, root, fmt, data


def run():
    cmd, root, fmt, data = parse_input()
    if cmd == "list":
        rows = []
        topics = root / "topics"
        skipped = 0
        for file in topics.glob("*/state.json"):
            try:
                s = summary(read_state(topic_dir(root, file.parent.name)))
                if not isinstance(s["updated_at"], str):
                    raise Problem("更新时间格式有误")
            except (Problem, OSError, UnicodeError, TypeError, KeyError, AttributeError, IndexError) as exc:
                skipped += 1
                print(f"跳过无法读取的学习主题 {file.parent.name}（{exc}），原档保留。", file=sys.stderr)
                continue
            rows.append({k: s[k] for k in ("slug", "title", "stage", "status", "completed_main",
                                           "total_main", "updated_at")})
        rows.sort(key=lambda r: r["updated_at"], reverse=True)
        if skipped and not rows:
            raise Problem("没有可读取的主题，请先核对以上档案")
        if fmt == "json":
            return encode(rows)
        return "\n".join(f"{r['slug']} · {r['title']}｜第 {r['stage']} 阶段｜主线 "
                         f"{r['completed_main']}/{r['total_main']}｜{r['updated_at']}" for r in rows) or "还没有学习主题。"
    slug = title_slug(string(data, "title")) if cmd == "init" and "slug" not in data else string(data, "slug")
    folder = topic_dir(root, slug)
    if cmd in ("show", "export-digest"):
        state = read_state(folder)
        if cmd == "export-digest":
            return digest(state)
        s = summary(state)
        return encode(s) if fmt == "json" else text_summary(s)
    advice = None
    if cmd == "import-topic":
        source = Path(string(data, "from_root")).expanduser().resolve()
        old = topic_dir(source, slug)
        try:
            state = read_state(old)
            summary(state)
            roadmap(state)
            progress(state)
        except (AttributeError, IndexError, KeyError, TypeError) as exc:
            raise Problem("旧档案结构不完整，未导入") from exc
        if state.get("slug") != slug:
            raise Problem("源档案的主题标识不匹配")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    elif cmd == "init":
        state = initial(data, slug)
        if any(key in data for key in ATTEMPT_FIELDS.split()):
            if not state["stage"]["main_ids"]:
                raise Problem("首轮记录请附 first_try 和 success_criteria，系统路线请先建图再 log-step")
            # Validate the attempt before creating the folder. One save commits both.
            advice = log_step(state, data)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    elif not folder.is_dir():
        raise Problem(f"主题不存在：{slug}")
    with folder_lock(folder):
        if cmd in ("init", "import-topic"):
            if any((folder / name).exists() for name in ("state.json", "progress.md", "roadmap.md", "dashboard.html")):
                raise Problem(f"主题已存在：{slug}，请用 show 接续或另选 slug")
        else:
            state = read_state(folder)
            if cmd == "expand":
                expand(state, data)
            elif cmd == "log-step":
                advice = log_step(state, data)
            elif cmd == "profile":
                if not any(key in data for key in PROFILE):
                    raise Problem("请提供已有基础、兴趣或练习偏好")
            elif state["stage"]["status"] == "completed":
                raise Problem("当前阶段已达标，请选定新目标后用 expand 继续")
            elif cmd == "recheck":
                recheck(state, data)
            elif cmd == "set-map":
                set_map(state, data)
            elif cmd == "complete-stage":
                complete(state, data)
        if cmd in ("profile", "init", "set-map", "log-step", "expand"):
            update_profile(state, data)
        save(folder, state)
        stage = state["stage"]
        result = dict(slug=slug, path=str(folder), title=state["title"], stage=stage["number"],
                      goal=stage["goal"], status=stage["status"])
        if advice:
            result.update(pace_advice=advice, evidence_kind=state["steps"][-1]["evidence_kind"], recorded_stage=state["steps"][-1]["stage"],
                          review=state["steps"][-1]["review"], step_number=len(state["steps"]))
        if cmd == "init":
            result["step_count"] = len(state["steps"])
            if not state["steps"]:
                result["reminder"] = ("当前只有计划。若首条消息已有本人尝试，请在回复前用 log-step 保存原稿、"
                                      "实际结果及本轮提示 next_try。系统路线先建图。未尝试则保持零条。")
        result["main_ids"] = stage["main_ids"]
        return encode(result)


if __name__ == "__main__":
    try:
        print(run())
    except (Problem, OSError, UnicodeError) as exc:
        sys.exit("学习档案错误：" + str(exc))
