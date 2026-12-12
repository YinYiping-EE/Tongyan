"""Use real public roles, including the Beta sensor project vocabulary."""
from sqlalchemy import text

from test_w2 import account, engine
from test_w3 import request
from test_matching import project
from app.matching import matching_labels


def test_fit_alternatives_and_aliases():
    tags = ["C语言", "JavaScript基础", "STM32或ESP32", "HTML/CSS", "C++", "ECharts（入组培训）"]
    hits = matching_labels(["C", "JS", "ESP32", "HTML", "ECharts"], tags)
    assert "c语言" in hits and "javascript基础" in hits and "stm32或esp32" in hits
    assert "html/css" not in hits and "c++" not in hits and "echarts（入组培训）" not in hits
    assert "html/css" in matching_labels(["HTML", "CSS"], tags)


def test_public_skill_vocabulary_and_ranking():
    owner, user = account(), account()
    tags = ["C语言", "I2C", "UART", "STM32或ESP32", "示波器（入组培训）"]
    role = project(owner, "hardware", tags)
    hidden = project(owner, "web", ["private-test-omit"])
    with engine.begin() as conn:
        conn.execute(text("UPDATE recruitment_roles SET is_open=false WHERE project_id=:id"), {"id":hidden["id"]})
    vocabulary = request(user, "GET", "/recommendations/skills")
    assert set(tags) <= set(vocabulary) and "private-test-omit" not in vocabulary
    for endpoint in ("preview", "rules"):
        response = request(user, "POST", "/recommendations/" + endpoint, json={
            "skills": ["C", "I2C", "UART", "ESP32"], "directions": ["hardware"], "weekly_hours": 8})
        item = next(row for row in response["items"] if row["project_id"] == role["id"])
        assert set(item["matched_skills"]) == set(tags[:-1])
        assert not item["missing_skills"] and item["training_skills"] == tags[-1:]
        assert item["coverage"] == 1
