"""A single local operation per process. Inputs and results use UTF-8 JSON on pipes."""
# Isolated mode excludes the script directory. Add only the signed app resources.
import os
import sys
if __name__=="__main__" and os.environ.get("CIALLO_EMBEDDED")=="1":
    from pathlib import Path
    import platform
    resources=Path(__file__).resolve().parent
    runtime=resources/"runtime"
    if not sys.flags.isolated or Path(sys.prefix).resolve()!=runtime:
        raise SystemExit("Unexpected Python runtime")
    sys.path.insert(0,str(resources))
    arch={"arm64":"arm64","x86_64":"x64"}[platform.machine()]
    os.environ["PLAYWRIGHT_BROWSERS_PATH"]=str(resources/"browsers"/arch)
    os.environ["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"]="1"
    import certifi
    os.environ["SSL_CERT_FILE"]=certifi.where()

from datetime import date
from dataclasses import asdict
import json
import sqlite3
from ccnn.notice import InputError, Plan, Talk, notice, parse_day
from ccnn.sheet import example, online, source, verify
from ccnn.papers import download, doi


def from_dict(obj):
    def talk(o):
        return Talk(parse_day(o["day"]), o["name"], o["kind"]) if o else None
    return Plan(talk(obj["current"]), talk(obj["following"]), obj["title"], obj["link"])


def handle(data):
    op = data["operation"]
    if op.startswith("auto_"):
        from ccnn.automation import dispatch
        return dispatch(data)
    if op.startswith("video_"):
        from ccnn.video import dispatch
        return dispatch(data)
    if op.startswith("room_"):
        from ccnn.rooms import dispatch
        return dispatch(data)
    if op == "sheet_verify":
        return verify(data.get("url"))
    from ccnn.automation import root
    src = source(root())
    if "source" in data and data["source"] != src.revision:
        raise InputError("腾讯文档已更换，请刷新后重读本场。")
    number = data.get("number", "")
    if op == "example":
        plan, number = example()
    elif op == "read":
        plan = online(parse_day(data["day"]), url=src.url)
    elif op in {"render", "pdf"}:
        plan = from_dict(data["plan"])
    else:
        raise InputError("不支持的操作。")
    if op == "pdf":
        path, kind = download(plan, data.get("folder"))
        return {"file": str(path) if path else "", "kind": kind}
    used=dated=False
    if op in {"read","render"} and not plan.current.cancelled and not data.get("sample"):
        from ccnn.video import log_for, provider
        provider(data)
        try:
            log=log_for(data)
            if op=="read" and not number.strip():
                number=log.match(plan.current.day,data["time"],data.get("purpose") or "ccnn 组会")
                used=bool(number)
            dated=not data.get("uncertain") and log.date_password(plan.current.day,data["time"],number)
        except (OSError, InputError, sqlite3.Error):
            dated=False
    out = dict(source=src.revision,auto_number=used,plan=asdict(plan), paper=plan.can_download, cancelled=plan.current.cancelled,
               number=number, doi=doi(plan.link), text="")
    if not plan.current.cancelled:
        try:
            out["text"] = notice(plan, number, data["time"], data["room"], dated=dated, url=src.url)
        except InputError as err:
            out["format_error"] = str(err)
    return out


if __name__ == "__main__":
    try:
        result = handle(json.load(sys.stdin))
    except InputError as err:
        result = {"error": str(err)}
    except OSError:
        result = {"error": "操作未完成，请检查下载目录权限、网络或浏览器。"}
    except Exception as err:
        result = {"error": "操作未完成（%s），请重试。" % type(err).__name__}
    print(json.dumps(result, default=str))
