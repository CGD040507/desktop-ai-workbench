"""Run one parallel wave. The calling Codex session plans waves and reviews results."""
import argparse
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from html import escape
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from uuid import uuid4

from providers import NAMES, locate, request, response


def write(path, value):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(value, encoding="utf-8")
    tmp.replace(path)


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def strings(task, field):
    values = task.get(field, [])
    if not isinstance(values, list) or any(not isinstance(x, str) or not x.strip() for x in values):
        raise ValueError(f"{field} 必须是文件名数组")
    return values


def load_plan(path, *, graph=False, resolve_inputs=True):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("goal"), str) or not data["goal"].strip():
        raise ValueError("计划需要 goal")
    tasks = data.get("tasks")
    if not isinstance(tasks, list) or not tasks or (not graph and len(tasks) > 3):
        raise ValueError("每批需要 1 至 3 项独立任务")
    seen = set()
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError("任务须为 JSON 对象")
        if not graph and {"needs", "review", "take"}.intersection(task):
            raise ValueError("带依赖或复核的计划请使用 workflow.py start")
        worker = task.get("worker")
        if not isinstance(worker, str) or worker not in NAMES or (not graph and worker in seen):
            raise ValueError(f"未知或重复的执行端 {worker}")
        seen.add(worker)
        for key in ("title", "brief", "accept"):
            if not isinstance(task.get(key), str) or not task[key].strip():
                raise ValueError(f"{worker} 缺少 {key}")
        files = [path.parent / p for p in strings(task, "inputs")]
        if (resolve_inputs and not all(p.is_file() for p in files)) or len({p.name.casefold() for p in files}) != len(files):
            raise ValueError(f"{worker} 的输入须为互不同名的文件")
        task["inputs"] = [str(p) for p in files]
        for name in strings(task, "outputs"):
            if (Path(name).name != name or name in (".", "..") or
                any(c in name for c in '<>:"/\\|?*') or name.endswith((".", " ")) or
                name.split(".")[0].upper() in {"CON","PRN","AUX","NUL", *(f"COM{i}" for i in range(10)), *(f"LPT{i}" for i in range(10))}):
                raise ValueError(f"outputs 只能使用普通文件名：{name}")
    return data


def prepare(task, root, case=None):
    case = case or root / task["worker"]
    cwd = case / "workspace"
    inputs = cwd / "inputs"
    inputs.mkdir(parents=True)
    (cwd / "artifacts").mkdir()
    for source in map(Path, task["inputs"]):
        shutil.copy2(source, inputs / source.name)
    token = uuid4().hex
    prompt = ("你是 Codex 指派的协作者。只在当前任务目录中工作，沿用现有权限。\n"
              f"你的任务：{task['title']}\n{task['brief']}\n验收条件：{task['accept']}\n"
              f"输入副本：{[p.name for p in inputs.iterdir()]}\n"
              f"需在 artifacts 生成的文件：{task.get('outputs', [])}\n"
              "在最终回复中给出实际结果、依据和待核实项。如执行受阻，说明原因。\n"
              f"最后一行单独写 DONE-{token}，受阻则写 BLOCKED-{token}。")
    write(case / "task.txt", prompt)
    return case, token, prompt


def execute(task, case, token, prompt, timeout):
    worker = task["worker"]
    prefix, label = locate(worker)
    if not prefix:
        return "缺少入口", label
    cmd, payload = request(worker, prefix, prompt)
    process_options = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
                       else {"start_new_session": True})
    scope = nullcontext()
    if os.name == "nt":
        import windows_job
        scope = windows_job.Job()
        cmd = [sys.executable, "-B", windows_job.__file__, *cmd]
        payload = "+" + payload
    with scope as job, (case / "stdout.log").open("wb") as out, (case / "stderr.log").open("wb") as err, subprocess.Popen(
            cmd, cwd=case / "workspace", stdin=subprocess.PIPE, stdout=out, stderr=err, **process_options) as proc:
        try:
            if job:
                job.attach(proc)
            proc.communicate(payload.encode("utf-8"), timeout=timeout)
        except subprocess.TimeoutExpired:
            if job:
                job.stop()
            else:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            return "超时", f"{timeout} 秒内未收到最终回执，请先检查产物再决定是否补跑"
        except BaseException:
            proc.kill()
            raise
    raw = (case / "stdout.log").read_text(encoding="utf-8-sig", errors="replace")
    answer = response(worker, raw)
    diagnostic = (case / "stderr.log").read_text(encoding="utf-8", errors="replace") + "\n" + raw
    if not answer or proc.returncode:
        if any(word in diagnostic.lower() for word in ("missing_credential", "authentication required",
                "not logged in", "not authenticated", "please log in", "please sign in", "no api key", "login required")):
            return "需要授权", "执行入口要求配置账户或模型凭据"
        return "调用失败", f"退出码 {proc.returncode}，请查看该分支的 stdout.log 和 stderr.log"
    if not isinstance(answer, str):
        return "回执异常", "客户端返回了意外的结果格式"
    lines = answer.strip().splitlines()
    footer = lines[-1].strip() if lines else ""
    body = "\n".join(lines[:-1]).strip() if footer in (f"DONE-{token}", f"BLOCKED-{token}") else answer
    write(case / "reply.txt", body)
    if footer == f"BLOCKED-{token}":
        return "执行受阻", "原因见回复"
    if footer != f"DONE-{token}" or not body:
        return "回执待核对", "正文或本次任务结束标记不完整"
    artifacts = case / "workspace/artifacts"
    for name in task.get("outputs", []):
        p = artifacts / name
        if p.resolve() != p or not p.is_file() or p.stat().st_size == 0:
            return "缺少产物", name
    return "待验收", "已收到回复及约定文件，由 Codex 复核"


def publish(root, goal, rows):
    active = any(r["state"] == "执行中" for r in rows)
    write(root / "status.json", json.dumps({"goal": goal, "updated": stamp(), "tasks": rows}, ensure_ascii=False, indent=2))
    cards = []
    for row in rows:
        w = row["worker"]
        folder = row.get("folder", w)
        links = []
        for filename, label in (("task.txt", "任务单"), ("reply.txt", "原始回复")):
            if (root / folder / filename).is_file():
                links.append(f'<a href="{escape(folder, quote=True)}/{filename}">{label}</a>')
        tag = f' · {escape(row["id"])}' if "id" in row else ""
        deps = row.get("needs", [])
        upstream = f'<p>依赖：{escape("、".join(deps))}</p>' if deps else ""
        cards.append(f'<article><header>{NAMES[w]}{tag}</header><h2>{escape(row["title"])}</h2>'
                     f'<strong>{escape(row["state"])}</strong><p>{escape(row["detail"])}</p>'
                     f'{upstream}<footer>{" · ".join(links)}</footer></article>')
    css = """*{box-sizing:border-box}body{margin:0;background:#f4f5f0;color:#1f332c;font:16px/1.6 "Microsoft YaHei",sans-serif}
main{max-width:1080px;margin:8vh auto;padding:24px}h1{font-size:clamp(26px,5vw,48px);line-height:1.25}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(235px,1fr));gap:16px}article{background:#fff;border-top:4px solid #40765f;padding:22px}
header,small{color:#476959}h2{font-size:20px;margin:18px 0}strong{display:inline-block;background:#ecf1e9;padding:2px 9px}
footer{border-top:1px solid #dce1dc;padding-top:12px}a{color:#255e4e}"""
    refresh = '<meta http-equiv="refresh" content="4">' if active else ""
    evidence = ' · <a href="evidence.md">查看证据索引</a>' if rows and "id" in rows[0] else ""
    write(root / "board.html", '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
          '<meta name="viewport" content="width=device-width,initial-scale=1">' + refresh +
          f'<title>并行工作台</title><style>{css}</style><main><small>Codex / 并行工作台</small>'
          f'<h1>{escape(goal)}</h1><section>{"".join(cards)}</section><p>更新于 {stamp()}{evidence}</p></main></html>')


def run(plan, root, timeout):
    data = load_plan(plan)
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    rows = []
    jobs = []
    for task in data["tasks"]:
        jobs.append(prepare(task, root))
        rows.append(dict(worker=task["worker"], title=task["title"], state="执行中", detail="等待回执"))
    publish(root, data["goal"], rows)
    print(root / "board.html", flush=True)
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futures = {pool.submit(execute, task, *job, timeout): i
                   for i, (task, job) in enumerate(zip(data["tasks"], jobs))}
        for future in as_completed(futures):
            row = rows[futures[future]]
            try:
                row["state"], row["detail"] = future.result()
            except Exception as exc:
                row.update(state="调用失败", detail=str(exc))
            publish(root, data["goal"], rows)
            print(row["worker"], row["state"], flush=True)
    return 0 if all(r["state"] == "待验收" for r in rows) else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("doctor")
    batch = commands.add_parser("run")
    batch.add_argument("plan", type=Path)
    batch.add_argument("directory", type=Path, help="a new directory for this wave")
    batch.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    if args.action == "doctor":
        for worker in NAMES:
            cmd, label = locate(worker)
            print(f"{NAMES[worker]} | {label} | {' '.join(cmd)}")
        return 0
    if args.timeout <= 0:
        parser.error("timeout must be positive")
    try:
        return run(args.plan, args.directory, args.timeout)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
