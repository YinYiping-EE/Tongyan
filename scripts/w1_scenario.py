"""Generate isolated Tongyan development scenarios as JSON. No DB or network access."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


SHANGHAI = timezone(timedelta(hours=8))


def build_scenario(now):
    def at(days):
        return (now + timedelta(days=days)).isoformat(timespec="seconds")

    def role(key, name, hours, beginner):
        return dict(id=key, name=name, min_hours=hours, accepts_beginners=beginner,
                    capacity=1, prerequisites="能读懂 Python 列表和循环" if beginner else "有独立训练分类模型的经历",
                    responsibilities="整理样本并核对标注" if beginner else "训练分类模型并记录误差",
                    required_skills=["Python"])

    def project(key, title, roles, deadline, status):
        return dict(id=key, title=title, category="学生科研", direction="ai",
                    owner_id="owner", goal="比较校园植物图像的分类结果",
                    expected_output="一份标注样本和分类误差报告", starts_at=at(8),
                    ends_at=at(36), deadline=at(deadline), status=status, roles=roles)

    main = project("flora", "校园植物图像分类实践", [
        role("label4", "样本标注", 4, True), role("model6", "模型训练", 6, False)
    ], 7, "draft")
    # The cheaper role and the beginner role are deliberately different.
    mixed = project("mixed", "校园图像特征比较", [
        role("expert3", "模型验证", 3, False), role("junior6", "样本核对", 6, True)
    ], 7, "published")
    expired = project("past", "往期校园图像整理", [role("old4", "样本整理", 4, True)],
                      -1, "published")
    expired.update(starts_at=at(-7), ends_at=at(10))
    article_text = ("先向项目负责人核对标注类别和交付格式，再用少量样本做一次练习。"
                    "每张图先记录样本编号，自己无法判断的类别单独列出，保留原始图像。"
                    "完成后让另一位同学复核，把有分歧的例子带回小组讨论。"
                    "确认标注口径一致后再扩大样本量，最后交付标注表和修改记录。")
    return {
        "as_of": at(0),
        "accounts": [
            {"id": key, "username": "trial_" + key, "display_name": name,
             "platform_admin": key == "reviewer"}
            for key, name in [("owner", "项目发起同学"), ("student", "新生甲"),
                              ("second", "新生乙"), ("clubadmin", "社团维护同学"),
                              ("reviewer", "平台审核同学")]
        ],
        "profiles": [{"user_id": key, "skills": ["Python"], "interest": "ai", "weekly_hours": 4}
                     for key in ("student", "second")],
        "clubs": [{"id": "practice", "name": "图像实践测试社", "visible": True,
                   "description": "开发环境中的图像标注学习小组。", "manager_ids": ["clubadmin"]}],
        "projects": [main, mixed, expired],
        "articles": [{"id": "guide", "author_id": "clubadmin", "club_id": "practice",
                      "title": "第一次参加标注任务如何准备", "direction": "ai", "stage": "入门",
                      "published_version": 1,
                      "versions": [{"version": n, "status": status, "updated_at": at(n-3),
                                    "source": "同研联调自编样例", "authorization": "限开发测试引用",
                                    "body": article_text + suffix}
                                   for n, status, suffix in [(1, "published", ""), (2, "in_review", "提交前再核对样本编号。")]]}],
        "applications": [], "invitations": [], "favorites": [],
        "memberships": [{"project_id": p["id"], "user_id": "owner", "kind": "owner"}
                        for p in [main, mixed, expired]],
        "application_input": {"project_id": "flora", "role_id": "label4", "weekly_hours": 4,
                              "intent": "我学过基础循环和列表，愿意每周投入四小时，从样本整理与标注开始。"}
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=datetime.fromisoformat, help="ISO timestamp with UTC offset")
    parser.add_argument("--output", type=Path, help="UTF-8 JSON output file")
    args = parser.parse_args()
    now = args.as_of or datetime.now(SHANGHAI)
    if now.tzinfo is None:
        parser.error("--as-of requires a UTC offset")
    data = json.dumps(build_scenario(now.astimezone(SHANGHAI)), ensure_ascii=False, indent=2)
    if args.output is None:
        print(data)
    else:
        args.output.write_text(data + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
