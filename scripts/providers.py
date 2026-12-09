"""Headless entry points for the three desktop products (Python 3.10+)."""
import json
import os
from pathlib import Path
import re
import shutil


NAMES = {"antigravity": "Antigravity", "deepseek": "DeepSeek Harness", "workbuddy": "WorkBuddy"}


def first_file(paths):
    return next((str(Path(p).resolve()) for p in paths if p and Path(p).is_file()), None)


def locate(worker):
    local = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    if worker == "antigravity":
        exe = first_file([os.getenv("WORKBENCH_AGY"), shutil.which("agy.exe"),
                          local / "agy/bin/agy.exe", Path.home() / "AppData/Local/agy/bin/agy.exe",
                          shutil.which("agy")])
        if exe:
            return [exe], "Google agy"
    if worker == "deepseek":
        roots = [Path(p) for p in (os.getenv("WORKBENCH_DSH_ROOT"), local / "Programs/DeepSeek Harness",
                                   "D:/APP/DeepSeek Harness") if p]
        cmd = first_file([p / "resources/runtime/cli/bin/dsh.cmd" for p in roots] +
                         [shutil.which("dsh")])
        if cmd:
            return [cmd], "DeepSeek dsh"
    if worker == "workbuddy":
        roots = [Path(p) for p in (os.getenv("WORKBENCH_WB_ROOT"), local / "Programs/WorkBuddy",
                                   "D:/APP/WorkBuddy") if p]
        for root in roots:
            versions = [p for p in (root / "versions").glob("*") if re.fullmatch(r"\d+(\.\d+)+", p.name)]
            versions.sort(key=lambda p: tuple(map(int, p.name.split("."))), reverse=True)
            bundle = first_file(p / "resources/app.asar.unpacked/cli/dist/codebuddy-lite-wb.mjs"
                                for p in [*versions, root])
            node = shutil.which("node")
            if bundle and node:
                return [node, bundle], "WorkBuddy desktop · lite-wb"
    return [], "未找到调用入口"


def request(worker, prefix, prompt):
    if worker == "antigravity":
        event = {"event": "user", "message": {"content": prompt}}
        return prefix + ["--input-format", "stream-json", "--output-format", "stream-json"], json.dumps(event) + "\n"
    if worker == "deepseek":
        # All arguments after the batch launcher are constants. Task text only travels via stdin.
        return prefix + ["headless", "-"], prompt
    return prefix + ["-p", "--output-format", "json"], prompt


def response(worker, raw):
    if worker == "deepseek":
        return raw.strip()
    records = []
    try:
        data = json.loads(raw)
        records = data if isinstance(data, list) else [data]
    except ValueError:
        for line in raw.splitlines():
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
    for item in reversed(records):
        if not isinstance(item, dict):
            continue
        if worker == "antigravity" and item.get("event") == "result":
            final = item.get("result", {})
            if isinstance(final, dict) and final.get("status") == "SUCCESS":
                return final.get("response", "")
            break
        if worker == "workbuddy" and item.get("type") == "result":
            if item.get("subtype") == "success" and not item.get("is_error"):
                return item.get("result", "")
            break
    return ""
