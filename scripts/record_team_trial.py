"""Generate and summarize the five-person Tongyan pilot trial record."""
import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from statistics import median


MEMBERS = tuple(f"试用成员 {number}" for number in range(1, 6))
ROLE_NAMES = ("负责人", "学生", "学生", "学生", "学生")
OUTCOME = "独立完成"
START = "开始时间"
END = "结束时间"
MILESTONES = ("注册完成", "发布或申请完成", "加入确认完成", "任务验收完成")
CAPACITY = ("发邀请前余量", "发邀请后余量", "确认后余量", "已确认人数")
COLUMNS = ("成员", "角色", "设备", "浏览器", START, *MILESTONES, END,
           OUTCOME, "最后完成步骤", "第一个卡点", *CAPACITY)
CHINA_TIME = timezone(timedelta(hours=8))


def template(path):
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(COLUMNS)
        writer.writerows([member, role, *([""] * (len(COLUMNS) - 2))]
                         for member, role in zip(MEMBERS, ROLE_NAMES, strict=True))


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != list(COLUMNS):
            raise ValueError("请保留模板中的所有列及其顺序。")
        rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError("CSV 某一行的列数与表头不一致。")
    if sorted(row["成员"] for row in rows) != list(MEMBERS):
        raise ValueError("试用成员 1 至 5 必须各有一行。")
    return {row["成员"]: {key: value.strip() for key, value in row.items()} for row in rows}


def timestamp(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?", value):
        raise ValueError(f"无法读取时间 {value}，请使用 YYYY-MM-DD HH:MM:SS。")
    point = datetime.fromisoformat(value)
    return point if point.tzinfo else point.replace(tzinfo=CHINA_TIME)


def participant(row):
    member = row["成员"]
    decision = row[OUTCOME]
    if decision not in {"是", "否"} or any(not row[column] for column in ("设备", "浏览器", START, END, "最后完成步骤")):
        raise ValueError(f"{member} 的设备、浏览器、开始和结束时间、最后完成步骤及独立完成情况均需填写。")
    if decision == "否" and not row["第一个卡点"]:
        raise ValueError(f"{member} 未独立完成，请记录第一个卡点或获得协助的步骤。")
    points = [timestamp(row[column]) for column in (START, *MILESTONES, END) if row[column]]
    if points != sorted(points):
        raise ValueError(f"{member} 的各步骤时间须按实际发生顺序填写。")
    return {"member": member, "role": row["角色"], "device": row["设备"], "browser": row["浏览器"],
            "independent": decision == "是", "elapsed_seconds": int((points[-1] - points[0]).total_seconds()),
            "last_step": row["最后完成步骤"], "first_blocker": row["第一个卡点"],
            "milestones": {key: timestamp(row[key]).isoformat() for key in MILESTONES if row[key]}}


def capacity_check(row):
    values = [row[column] for column in CAPACITY]
    if not any(values):
        return None
    if not all(re.fullmatch(r"[0-9]{1,3}", value) for value in values):
        raise ValueError("名额核对的四列须填写非负整数。")
    before, invited, after, joined = map(int, values)
    return {"before_invitations": before, "after_invitations": invited, "after_confirmations": after,
            "members_confirmed": joined,
            "consistent": 4 <= before <= 20 and joined <= 4 and before == invited and invited - after == joined}


def summarize(path, frontend, api):
    rows = read_rows(path)
    participants = []
    for index, member in enumerate(MEMBERS):
        row = rows[member]
        if row["角色"] != ROLE_NAMES[index] or (index != 0 and any(row[column] for column in CAPACITY)):
            raise ValueError(f"{member} 的角色或名额核对字段与任务单不符。")
        if row[OUTCOME]:
            participants.append(participant(row))

    independent = [row["elapsed_seconds"] for row in participants if row["independent"]]
    return {"frontend_commit": frontend, "api_commit": api, "planned": len(MEMBERS),
            "recorded": len(participants), "independent": len(independent),
            "independent_rate": len(independent) / len(MEMBERS) if len(participants) == len(MEMBERS) else None,
            "completion_target_met": len(independent) >= 4 if len(participants) == len(MEMBERS) else None,
            "median_independent_seconds": median(independent) if independent else None,
            "missing_members": [member for member in MEMBERS if not rows[member][OUTCOME]],
            "capacity_check": capacity_check(rows[MEMBERS[0]]), "participants": participants}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("template")
    make.add_argument("--output", required=True, type=Path)
    report = commands.add_parser("score")
    report.add_argument("--input", required=True, type=Path)
    report.add_argument("--frontend", required=True)
    report.add_argument("--api", required=True)
    report.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "template":
            template(args.output)
        else:
            if any(not re.fullmatch(r"[0-9a-f]{7,40}", value) for value in (args.frontend, args.api)):
                raise ValueError("前端及 API 版本须填写实际运行的 Git 提交号。")
            result = summarize(args.input, args.frontend, args.api)
            with args.output.open("x", encoding="utf-8") as output:
                json.dump(result, output, ensure_ascii=False, indent=2)
                output.write("\n")
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
