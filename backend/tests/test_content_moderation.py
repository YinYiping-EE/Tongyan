from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from test_w2 import account, engine, scenario
from test_w3 import invite, profile, project, request, submit


def test_experience_excerpt_keeps_the_matching_fact():
    from app.articles import relevant_excerpt

    fact = "无法辨认的图像放入复核清单，保留原始照片和拍摄日期。"
    patterns = ["遇到", "无法辨认", "复核清单"]
    short = fact + "保存标注底稿并逐项核对记录，还应登记图像编号。遇到重复文件时，保留原始资料。"
    assert relevant_excerpt(short, patterns) == short

    long = "遇到重复文件时保留原始资料。" + "按地点与时间整理图像。" * 26 + fact
    excerpt = relevant_excerpt(long, patterns)
    assert fact in excerpt and len(excerpt) <= 211


def administrator():
    client, credentials = account(return_credentials=True)
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_admin=true WHERE username=:u"), {"u":credentials["username"]})
    assert request(client,"GET","/auth/me")["is_admin"]
    return client


def club_input(name):
    return {"name":name,"description":"面向新成员的图像训练","direction":"ai",
            "activities":[{"name":"入门练习","link":"https://example.com/training"}]}


def project_input(club_id):
    sample = scenario.build_scenario(datetime.now(timezone.utc))["projects"][0]
    data = {k:v for k,v in sample.items() if k not in {"id","status","owner_id","roles"}}
    data["roles"] = [{k:v for k,v in role.items() if k!="id"} for role in sample["roles"]]
    return dict(data,club_id=club_id)


def test_club_permissions_and_existing_projects():
    admin = administrator()
    manager, credentials = account(return_credentials=True)
    student = account()
    team = club_input("图像实践测试社")
    club = request(admin,"POST","/admin/clubs",201,json=team)
    other = request(admin,"POST","/admin/clubs",201,json=club_input("独立测试社"))
    path = f"/clubs/{club['id']}"
    request(student,"POST","/admin/clubs",403,json=team)
    request(admin,"PUT",f"/admin{path}/managers",204,json={"username":credentials["username"]})
    assert request(manager,"GET","/me/clubs")["items"][0]["id"] == club["id"]
    request(student,"PUT",path,403,json=team)
    request(manager,"PUT",f"/clubs/{other['id']}",403,json=team)
    request(manager,"PUT",path,json=club_input("图像科研实践社"))

    data = project_input(club["id"])
    request(student,"POST","/projects",403,json=data)
    pending = request(manager,"POST","/projects",201,json=data)
    live = request(manager,"POST","/projects",201,json=data)
    request(manager,"POST",f"/projects/{live['id']}/publish")
    assert [p["id"] for p in request(student,"GET",path)["projects"]] == [live["id"]]
    assert request(student,"GET",f"/projects/{live['id']}")["club_id"] == club["id"]
    request(admin,"PUT",f"/admin{path}/status",json={"active":False})
    request(student,"GET",path,404)
    request(manager,"POST",f"/projects/{pending['id']}/publish",409)
    request(student,"GET",f"/projects/{live['id']}")
    request(admin,"PUT",f"/admin{path}/status",json={"active":True})
    request(admin,"DELETE",f"/admin{path}/managers/{credentials['username']}",204)
    request(manager,"POST",f"/projects/{pending['id']}/publish",403)


def article_input(title):
    return {"title":title,"direction":"图像归档测试","stage":"入门",
            "body":"先核对样本编号和标注表格，确认各字段与图片一一对应。"*5,
            "source":"作者自编试验笔记","authorization":"作者允许平台公开展示"}


def test_article_review_revision_and_hidden_search():
    admin, author, reader = administrator(), account(), account()
    original = article_input("校内图像标注的入门流程")
    request(author,"POST","/articles",422,json=dict(original,authorization=" "))
    draft = request(author,"POST","/articles",201,json=original)
    article_path = f"/articles/{draft['article_id']}"
    version_path = f"/article-versions/{draft['id']}"
    request(reader,"GET",article_path,404)
    search = {"question":"第一次做图像标注，如何核对样本编号？"}
    assert not any(item["id"] == draft["article_id"]
                   for item in request(reader,"POST","/articles/search",json=search)["items"])
    request(reader,"GET",f"/me/article-versions/{draft['id']}",404)
    request(reader,"POST",version_path+"/submit",404)
    request(author,"POST",version_path+"/submit")
    review = {"decision":"publish","note":"已核对作者授权和来源"}
    request(reader,"POST",version_path+"/review",403,json=review)
    assert draft["id"] in [v["id"] for v in request(admin,"GET","/admin/article-versions")["items"]]
    request(admin,"POST",version_path+"/review",json=review)
    assert request(reader,"GET",article_path)["revision"] == 1
    source = next(item for item in request(reader,"POST","/articles/search",json=search)["items"]
                  if item["id"] == draft["article_id"])
    assert source["revision"] == 1 and source["excerpt"] in original["body"]
    assert source["source"] == original["source"] and "body" not in source
    followup = {"question": "文中说要如何核对？", "context_article_id": draft["article_id"]}
    scoped = request(reader, "POST", "/knowledge/search", json=followup)
    assert scoped["article_context"] == {"id": draft["article_id"], "title": original["title"], "revision": 1}
    assert [(item["id"], item["revision"]) for item in scoped["items"]] == [(draft["article_id"], 1)]
    unrelated = request(reader, "POST", "/knowledge/search", json={
        "question": "学校大创申报的官方截止是哪天？", "context_article_id": draft["article_id"],
    })
    assert unrelated["article_context"] == scoped["article_context"]
    assert unrelated["items"] == []

    revision = request(author,"POST",article_path+"/versions",201,
                       json=article_input("校内图像标注流程修订版"))
    second_path = f"/article-versions/{revision['id']}"
    request(author,"POST",second_path+"/submit")
    assert request(reader,"GET",article_path)["title"] == original["title"]
    assert next(item for item in request(reader,"POST","/articles/search",json=search)["items"]
                if item["id"] == draft["article_id"])["revision"] == 1
    request(admin,"POST",second_path+"/review",json={"decision":"return","note":"补充复核口径"})
    assert request(author,"GET",f"/me/article-versions/{revision['id']}")["review_note"] == "补充复核口径"
    update = request(author,"POST",article_path+"/versions",201,
                     json=article_input("校内图像标注流程最终修订"))
    third_path = f"/article-versions/{update['id']}"
    request(author,"POST",third_path+"/submit")
    request(admin,"POST",third_path+"/review",json=review)
    assert request(reader,"GET",article_path)["revision"] == 3
    assert request(reader, "POST", "/knowledge/search", json=followup)["items"][0]["revision"] == 3
    assert next(item for item in request(reader,"POST","/articles/search",json=search)["items"]
                if item["id"] == draft["article_id"])["revision"] == 3
    report = request(reader,"POST","/feedback",201,json={
        "target_type":"article","target_id":draft["article_id"],"category":"outdated","description":"说明已过期",
    })
    resolve = f"/admin/feedback/{report['id']}/resolve"
    request(author,"POST",resolve,403,json={"action":"hide","resolution":"下架"})
    assert request(author,"GET","/me/feedback")["items"] == []
    assert request(reader,"GET","/me/feedback")["items"][0]["article_title"] == update["title"]
    queued = next(item for item in request(admin, "GET", "/admin/feedback")["items"] if item["id"] == report["id"])
    assert queued["public_target_available"]
    request(admin,"POST",resolve,json={"action":"hide","resolution":"文章已下架"})
    resolved = request(admin, "GET", "/admin/feedback", params={"status": "resolved"})["items"][0]
    assert resolved["id"] == report["id"] and not resolved["public_target_available"]
    request(reader,"GET",article_path,404)
    assert request(reader, "POST", "/knowledge/search", json=followup) == {
        "kind": "unavailable", "article_context_unavailable": True,
    }
    results = request(reader,"GET","/articles",params={"direction":original["direction"],"q":"图像标注"})
    assert draft["article_id"] not in {article["id"] for article in results["items"]}
    assert not any(item["id"] == draft["article_id"]
                   for item in request(reader,"POST","/articles/search",json=search)["items"])
    feedback = request(reader,"GET","/me/feedback")["items"][0]
    assert feedback["status"] == "resolved" and feedback["article_title"] is None
    notice = request(author,"GET","/me/moderation-notices")["items"][0]
    assert notice["resolution"] == "文章已下架" and notice["article_title"] == update["title"]
    request(reader,"GET","/admin/audit",403)
    events = request(admin,"GET","/admin/audit")["items"]
    assert any(event["object_type"]=="article" and event["object_id"]==draft["article_id"]
               and event["action"]=="hidden" for event in events)


def test_knowledge_model_uses_verified_public_excerpts(monkeypatch):
    import json
    from io import BytesIO

    from fastapi.testclient import TestClient

    from app import model_gateway
    from test_w2 import ORIGIN, app

    # The outbound provider is stubbed in the same process as these API requests.
    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    admin, author = administrator(), account()
    quote = "显微图像需要先复核边缘标注与样本编号。"
    email = "example@tests.invalid"
    mobile = "+86 138-0013-8000"
    question = f"显微图像边缘标注怎么复核？{email} {mobile} 微信号：\nquestionteam"
    prefix = (f"{quote} 联系方式 {email}，微信号 sample_contact，QQ 7243916，"
              "ＷｅＣｈａｔ　ＩＤ＝\nreview_team。请加我微信 sourcealias。"
              "也可用微信小程序和 WeChat SDK 核对记录。")
    # The public excerpt ends within this phone number. Model text must redact before slicing.
    body = prefix.ljust(202, "核") + "＋８６　１３８－００１３－８０００。" + "补充复核记录。" * 10
    article = dict(article_input("显微图像边缘标注复核流程"),
                   body=body)
    draft = request(author, "POST", "/articles", 201, json=article)
    version = f"/article-versions/{draft['id']}"
    request(author, "POST", version + "/submit")
    request(admin, "POST", version + "/review", json={"decision": "publish", "note": "已核对"})
    query = {"question": question, "context_article_id": draft["article_id"]}
    search, answer = "/knowledge/search", "/knowledge/answer"
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as guest:
        assert "model_available" not in request(guest, "POST", search, json=query)
        request(guest, "POST", answer, 401, json=query)
    assert request(author, "POST", answer, json=query) == {"items": []}
    request(author, "POST", answer, 403, headers={"x-csrf-token": ""}, json=query)

    calls = []
    selections = [{"ref": "S1", "quote": quote}]
    hide_during_request = False

    class Provider:
        def __init__(self, host, timeout):
            assert host == "dashscope.aliyuncs.com" and timeout == 6

        def request(self, method, path, body, headers):
            assert (method, path) == ("POST", "/compatible-mode/v1/chat/completions")
            assert headers["Authorization"] == "Bearer local-test-key"
            calls.append(json.loads(body))

        def getresponse(self):
            if hide_during_request:
                request(admin, "POST", f"/admin/articles/{draft['article_id']}/hide", 204)
            content = json.dumps({"selections": selections})
            response = BytesIO(json.dumps({"choices": [
                {"finish_reason": "stop", "message": {"content": content}},
            ]}).encode())
            response.status = 200
            return response

        def close(self):
            pass

    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    monkeypatch.setattr(model_gateway, "HTTPSConnection", Provider)
    assert request(author, "POST", search, json=query)["model_available"]
    item, = request(author, "POST", answer, json=query)["items"]
    assert item["id"] == draft["article_id"] and item["revision"] == 1 and item["excerpt"] == quote
    assert item["source"] == article["source"] and item["title"] == article["title"]
    assert calls[0]["model"] == "qwen3.7-flash"
    assert calls[0]["enable_thinking"] is False
    assert calls[0]["response_format"] == {"type": "json_object"}
    context = json.loads(calls[0]["messages"][1]["content"])
    assert context["question"] == "显微图像边缘标注怎么复核?"
    excerpt = context["excerpts"]["S1"]
    assert quote in excerpt and excerpt.count(model_gateway.REDACTION) == 6
    assert "微信小程序和 WeChat SDK" in excerpt
    assert not any(value in excerpt for value in (
        email, "sample_contact", "7243916", "review_team", "sourcealias", "＋８６", "１３８",
    ))
    selections[0]["quote"] = "来源中没有出现过的虚构文本。"
    assert request(author, "POST", answer, json=query) == {"items": []}
    selections[0]["quote"] = quote
    hide_during_request = True
    assert request(author, "POST", answer, json=query) == {"items": []}
    assert request(author, "POST", answer, json=query) == {"items": []}
    assert len(calls) == 3


def test_library_answers_are_grounded_and_count_once_toward_daily_allowance(monkeypatch):
    from datetime import timedelta
    from app import ai_usage, knowledge_model

    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    monkeypatch.setattr(ai_usage, "DAILY_LIMIT", 2)
    admin, author, reader = administrator(), account(), account()
    quote = "第一次整理组件运行记录时，应先按温度区间分组。" + "复核时以日志中的原始温度和设备编号为准。" * 8
    assert 180 < len(quote) <= 210
    summary = "先按温度区间给组件运行记录分组。"
    draft = request(author, "POST", "/articles", 201, json=dict(
        article_input("组件运行记录如何整理"), body=quote * 12, direction="机电试验",
    ))
    version = f"/article-versions/{draft['id']}"
    request(author, "POST", version + "/submit")
    request(admin, "POST", version + "/review", json={"decision": "publish", "note": "已核对"})
    supported, quote_answers = [1], []
    seen_questions = []

    def model_reply(key, run, prompt, context, max_tokens):
        seen_questions.append(context["question"])
        if prompt == knowledge_model.VERIFY_PROMPT:
            assert context["candidates"] == [{"id": 1, "quote": quote, "summary": summary}]
            return {"supported": supported, "quote_answers": quote_answers}
        if prompt == knowledge_model.ANSWER_PROMPT:
            assert context["quotes"] == {1: quote}
            return {"answers": [{"id": 1, "summary": summary}]}
        assert prompt == knowledge_model.ANSWER_EVIDENCE_PROMPT
        return {"selections": [{"ref": "S1", "quote": quote}]}

    monkeypatch.setattr(knowledge_model, "structured_chat", model_reply)
    query = {"question": "组件运行记录怎么整理？", "context_article_id": draft["article_id"],
             "library_only": True, "compose": True}
    quota_path = "/auth/ai-quota"
    assert request(reader, "GET", quota_path)["remaining"] == 2
    item, = request(reader, "POST", "/knowledge/answer", json=query)["items"]
    assert item["summary"] == summary and item["excerpt"] == quote
    assert request(reader, "GET", quota_path)["used"] == 1
    supported.clear()
    item, = request(reader, "POST", "/knowledge/answer", json=query)["items"]
    assert "summary" not in item
    assert request(reader, "GET", quota_path)["remaining"] == 0
    assert request(reader, "POST", "/knowledge/answer", 429, json=query)["code"] == "AI_DAILY_LIMIT"
    assert request(author, "GET", quota_path)["used"] == 0
    next_day = ai_usage.usage_day() + timedelta(days=1)
    monkeypatch.setattr(ai_usage, "usage_day", lambda: next_day)
    assert request(reader, "GET", quota_path)["remaining"] == 2
    quote_answers.append(1)
    item, = request(reader, "POST", "/knowledge/answer", json=query)["items"]
    assert item["summary"] == quote
    assert request(reader, "GET", quota_path)["used"] == 1
    blank = {**query, "question": "   "}
    search = {key: value for key, value in blank.items() if key != "compose"}
    assert request(author, "POST", "/knowledge/search", json=search)["model_available"]
    starter, = request(author, "POST", "/knowledge/answer", json=blank)["items"]
    assert starter["summary"] == quote and "新手" in seen_questions[-1]


def test_answer_without_library_evidence_is_labeled_and_keeps_one_quota_charge(monkeypatch):
    import json
    from app import knowledge, knowledge_model
    from test_w2 import PREFIX

    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    monkeypatch.setattr(knowledge, "indexed_content_available", lambda *_: False)
    monkeypatch.setattr(knowledge, "search_published_excerpts", lambda *args, **kwargs: [])
    reader = account()
    answer = "我无法确认学校的报名截止时间。请查校内竞赛官网或联系主办方确认。"
    prompts = []

    def reply(key, run, prompt, context, max_tokens):
        assert prompt == knowledge_model.GENERAL_ANSWER_PROMPT
        assert "student@example.invalid" not in context["question"]
        assert "报名截止" in context["question"]
        prompts.append(context["question"])
        return {"answer": answer}

    monkeypatch.setattr(knowledge_model, "structured_chat", reply)
    query = {"question": "某校星芒远征赛报名截止是什么时候？ student@example.invalid", "allow_general": True}
    results = request(reader, "POST", "/knowledge/search", json=query)
    assert results == {"kind": "articles", "items": [], "model_available": True}
    assert request(reader, "POST", "/knowledge/answer", json=query) == {"items": []}
    response = reader.post(PREFIX + "/knowledge/answer", json={**query, "compose": True},
                           headers={"Accept": "text/event-stream"})
    assert response.status_code == 200
    frames = [(frame.splitlines()[0][7:], json.loads(frame.splitlines()[1][6:]))
              for frame in response.text.strip().split("\n\n")]
    assert frames == [("progress", {"stage": "answering"}), ("general", {"text": answer}), ("done", {})]
    assert len(prompts) == 1 and request(reader, "GET", "/auth/ai-quota")["used"] == 1
    followup = {"question": "我该先问谁", "compose": True, "allow_general": True,
                "previous_turn": {"question": query["question"], "answer": answer}}
    reply_to_turn = request(account(), "POST", "/knowledge/answer", json=followup)
    assert reply_to_turn == {"items": [], "general_answer": answer}
    context = json.loads(prompts[-1])
    assert context["current_question"] == followup["question"] and context["previous_answer"] == answer
    assert "报名截止" in context["previous_question"]



def test_semantic_citation_preserves_published_code_line_breaks(monkeypatch):
    from app import article_index, knowledge, knowledge_model

    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    admin, author, reader = administrator(), account(), account()
    quote = 'val_ids = set(row["sample"] for row in validation)\n\n    assert train_ids.isdisjoint(val_ids)'
    body = "划分训练集和验证集后，执行交叉校验。\n\n" + quote
    draft = request(author, "POST", "/articles", 201,
                    json=dict(article_input("验证集交叉校验脚本"), body=body))
    path = f"/article-versions/{draft['id']}"
    request(author, "POST", path + "/submit")
    request(admin, "POST", path + "/review", json={"decision": "publish", "note": "已核对"})
    article_id = draft["article_id"]
    article = request(reader, "GET", f"/articles/{article_id}")
    chunk, = article_index.public_chunks(article["body"])
    flattened = " ".join(quote.split())
    assert flattened in chunk and flattened not in article["body"]

    monkeypatch.setattr(knowledge, "indexed_content_available", lambda *_: True)
    monkeypatch.setattr(knowledge, "embed_texts", lambda *_: [[1.0] + [0.0] * 255])
    monkeypatch.setattr(knowledge, "semantic_excerpts", lambda *_: [dict(article, excerpt=chunk)])

    def reply(key, run, prompt, context, max_tokens):
        assert flattened in context["excerpts"]["S1"]
        return {"selections": [{"ref": "S1", "quote": flattened}]}

    monkeypatch.setattr(knowledge_model, "structured_chat", reply)
    result = request(reader, "POST", "/knowledge/answer",
                     json={"question": "怎样核对验证集对象是否重叠？", "library_only": True})
    citation, = result["items"]
    assert (citation["id"], citation["revision"], citation["excerpt"]) == (article_id, 1, quote)


def test_knowledge_answer_stream_sends_only_verified_excerpts(monkeypatch):
    import json

    from fastapi import HTTPException
    from langsmith.utils import tracing_is_enabled

    from app import knowledge_model
    from app.model_gateway import ModelRun

    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    admin, author = administrator(), account()
    quote = "先将组件运行日志按温度区间分组。"
    document = dict(article_input("低温组件稳定性记录"), body=quote * 12, direction="机电试验")
    draft = request(author, "POST", "/articles", 201, json=document)
    version = f"/article-versions/{draft['id']}"
    request(author, "POST", version+"/submit")
    request(admin, "POST", version+"/review", json={"decision":"publish", "note":"已核对"})
    query = {"question":"低温组件运行日志如何分组？"}
    headers = {"Accept":"text/event-stream"}

    def model_reply(*args, **kwargs):
        assert not tracing_is_enabled()
        return {"selections":[{"ref":"S1","quote":quote}]}

    monkeypatch.setattr(knowledge_model, "structured_chat", model_reply)

    def stream():
        from test_w2 import PREFIX

        response = author.post(PREFIX+"/knowledge/answer", json=query, headers=headers)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["x-accel-buffering"] == "no"
        return [(frame.splitlines()[0][7:], json.loads(frame.splitlines()[1][6:]))
                for frame in response.text.strip().split("\n\n")]

    request(author, "POST", "/knowledge/answer", 403, json=query, headers={**headers, "x-csrf-token":""})
    events = stream()
    assert [event for event, _ in events] == ["progress", "source", "delta", "done"]
    assert events[1][1]["id"] == draft["article_id"] and events[1][1]["revision"] == 1
    assert events[2][1] == {"excerpt":quote}
    assert request(author, "POST", "/knowledge/answer", json=query) == {
        "items": [events[1][1] | events[2][1]],
    }
    occupied = [ModelRun(), ModelRun()]
    try:
        for run in occupied:
            run.start(None)
        request(author, "POST", "/knowledge/answer", 429, json=query, headers=headers)
        assert request(author, "POST", "/knowledge/search", json=query)["items"]
    finally:
        for run in occupied:
            run.close()

    def limited(*args, **kwargs):
        raise HTTPException(429)

    monkeypatch.setattr(knowledge_model, "structured_chat", limited)
    assert stream()[-1] == ("error", {"code":"HTTP_429"})


def test_knowledge_index_retries_and_only_keeps_public_versions(monkeypatch):
    from fastapi import HTTPException
    from sqlalchemy.orm import Session

    from app import article_index, embeddings, knowledge, knowledge_model

    monkeypatch.delenv("TONGYAN_TEST_LIVE_HTTP", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    admin, author = administrator(), account()
    excerpt = "将观测记录按采样点编号整理成册。"
    email = "contact@example.invalid"
    landline = "（0591）1234 5678"
    sender = "participant@query.orbit"
    content = dict(article_input("湿地鸟类观测手册"), direction="生态调查",
                   body=(f"{excerpt} 联系人 {email}，电话 {landline}。") * 18)
    draft = request(author, "POST", "/articles", 201, json=content)
    article_id, version_id = draft["article_id"], draft["id"]
    vector = [1., *([0.] * 255)]
    hide = False

    def embed(key, user, inputs):
        assert all(not any(value in item for value in (email, sender, "0591", "1234 5678")) for item in inputs)
        if hide:
            request(admin, "POST", f"/admin/articles/{article_id}/hide", 204)
        return [vector for _ in inputs]

    def timeout(*args):
        raise HTTPException(504)

    def publish(version):
        path = f"/article-versions/{version}"
        request(author, "POST", path + "/submit")
        request(admin, "POST", path + "/review", json={"decision":"publish", "note":"已核对"})
        with engine.begin() as conn:
            # Place this fixture first without relying on jobs created by other tests.
            assert conn.execute(text("""UPDATE knowledge_index_jobs SET ready_at='2000-01-01'
                WHERE version_id=:id"""), {"id": version}).rowcount == 1

    monkeypatch.setattr(embeddings, "request_model", timeout)
    with pytest.raises(HTTPException) as timeout_error:
        embeddings.embed_texts("local-test-key", 1, ["体验样例"])
    assert timeout_error.value.status_code == 504
    publish(version_id)
    with Session(engine) as db:
        assert article_index.build_index(db, "local-test-key", 1) == 0
        attempt, lease = db.execute(text("""SELECT attempts,lease_token FROM knowledge_index_jobs
            WHERE version_id=:id"""), {"id":version_id}).one()
        assert attempt == 1 and lease is None
        db.execute(text("UPDATE knowledge_index_jobs SET ready_at='2000-01-01' WHERE version_id=:id"), {"id":version_id})
        db.commit()
        monkeypatch.setattr(article_index, "embed_texts", embed)
        assert article_index.build_index(db, "local-test-key", 1) == 1
        if db.execute(text("SELECT EXISTS(SELECT 1 FROM pg_available_extensions WHERE name='vector')")).scalar_one():
            db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            db.commit()
        if article_index.vector_installed(db):
            monkeypatch.setattr(knowledge, "embed_texts", embed)
            monkeypatch.setattr(knowledge_model, "structured_chat", lambda *args, **kwargs:
                                {"selections":[{"ref":"S1", "quote":excerpt}]})
            query = {"question":"户外行动如何复盘？ " + sender}
            found = request(author, "POST", "/knowledge/search", json=query)
            assert found["items"] == [] and found["model_available"]
            item, = request(author, "POST", "/knowledge/answer", json=query)["items"]
            assert (item["id"], item["revision"], item["excerpt"]) == (article_id, 1, excerpt)
            scoped = dict(query, context_article_id=article_id)
            assert request(author, "POST", "/knowledge/answer", json=scoped) == {"items": [item]}
            assert article_index.semantic_excerpts(db, vector, article_id + 10000) == []

        changed = request(author, "POST", f"/articles/{article_id}/versions", 201, json=content)
        publish(changed["id"])
        assert db.execute(text("SELECT count(*) FROM knowledge_chunks WHERE version_id=:id"),
                          {"id":version_id}).scalar_one() == 0
        db.rollback()
        hide = True
        assert article_index.build_index(db, "local-test-key", 1) == 0
        assert db.execute(text("""SELECT
            EXISTS(SELECT 1 FROM knowledge_chunks WHERE version_id=:id),
            EXISTS(SELECT 1 FROM knowledge_index_jobs WHERE version_id=:id)
        """), {"id":changed["id"]}).one() == (False, False)


def test_index_service_uses_configured_batches(monkeypatch, capsys):
    from app import article_index

    command = ["--recruitment-batches", "2", "--limit", "3"]
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    with pytest.raises(SystemExit) as missing:
        article_index.main(command)
    assert missing.value.code == 2 and "DASHSCOPE_API_KEY" in capsys.readouterr().err

    monkeypatch.setenv("DASHSCOPE_API_KEY", "local-test-key")
    monkeypatch.setattr(article_index, "vector_installed", lambda db: False)
    with pytest.raises(SystemExit) as missing:
        article_index.main(command)
    assert missing.value.code == 2 and "pgvector" in capsys.readouterr().err

    monkeypatch.setattr(article_index, "vector_installed", lambda db: True)
    calls = []

    def roles(db, key, batches):
        assert key == "local-test-key"
        calls.append(("roles", batches))
        return 15

    def articles(db, key, limit):
        assert key == "local-test-key"
        calls.append(("articles", limit))
        return 3

    monkeypatch.setattr(article_index, "build_role_index", roles)
    monkeypatch.setattr(article_index, "build_index", articles)
    article_index.main(command)
    assert calls == [("roles", 2), ("articles", 3)]
    assert capsys.readouterr().out.splitlines() == ["Indexed recruitment roles: 15", "Indexed article versions: 3"]


def test_admin_project_takedown_and_signup_code():
    admin, owner, student = administrator(), account(), account()
    invite_code = request(admin,"POST","/admin/signup-codes",201)["invite_code"]
    assert len(invite_code)>20
    assert invite_code not in str(request(admin,"GET","/admin/audit"))
    saved = request(owner,"POST","/projects",201,json=project_input(None))
    path = f"/projects/{saved['id']}"
    request(owner,"POST",path+"/publish")
    filters = {"q":"植物图像","skill":"python","category":"学生科研","beginners":True,"max_hours":4}
    assert saved["id"] in {p["id"] for p in request(student,"GET","/projects",params=filters)["items"]}
    request(student,"PUT",f"/me/favorites/{saved['id']}",204)
    request(admin,"POST",f"/admin{path}/hide",204)
    request(student,"GET",path,404)
    assert saved["id"] not in {p["id"] for p in request(student,"GET","/projects",params=filters)["items"]}
    favorite = request(student,"GET","/me/favorites")["items"][0]
    assert favorite["status"] == "unavailable" and favorite["title"] is None
    assert request(owner,"GET","/projects/mine")[0]["id"] == saved["id"]
    hidden_team = request(owner, "GET", "/me/teams")["items"][0]
    assert hidden_team["project_id"] == saved["id"] and hidden_team["is_owner"] and hidden_team["title"] is None
    request(owner, "GET", path+"/team")


def test_team_resource_feedback_context_follows_membership():
    admin, owner, reporter, outsider = administrator(), account(), account(), account()
    project_id, role_id = project(owner)
    profile(reporter)
    invitation = invite(owner, submit(reporter, project_id, role_id))
    request(reporter, "POST", f"/invitations/{invitation['id']}/accept")
    team_path = f"/projects/{project_id}"
    original = {"name": "样本复核表", "url": "https://example.com/synthetic-private", "description": "仅供队内核对的资料说明"}
    resource = request(owner, "POST", team_path+"/resources", 201, json=original)
    report = request(reporter, "POST", "/feedback", 201, json={
        "target_type": "resource", "target_id": resource["id"], "category": "broken_link",
        "description": "请检查链接", "resource_version": resource["version"],
    })
    assert request(outsider, "GET", "/me/feedback")["items"] == []
    request(outsider, "GET", "/admin/feedback", 403)
    request(admin, "GET", team_path+"/resources", 404)
    queued = next(item for item in request(admin, "GET", "/admin/feedback")["items"] if item["id"] == report["id"])
    assert (queued["resource_name"], queued["resource_project_id"], queued["resource_project_title"]) == (
        original["name"], project_id, request(owner, "GET", team_path)["title"],
    )
    assert not queued["public_target_available"]
    assert original["description"] not in str(queued) and original["url"] not in str(queued)
    report_details = request(reporter, "GET", "/me/feedback")["items"][0]
    assert (report_details["resource_project_id"], report_details["resource_name"]) == (project_id, original["name"])
    request(admin, "POST", f"/admin/feedback/{report['id']}/resolve",
            json={"action": "request_changes", "resolution": "请维护者核对链接"})
    notice = request(owner, "GET", "/me/moderation-notices")["items"][0]
    assert (notice["resource_project_id"], notice["resource_name"]) == (project_id, original["name"])
    request(reporter, "POST", team_path+"/team/leave")
    previous = request(reporter, "GET", "/me/feedback")["items"][0]
    assert previous["resource_id"] == resource["id"] and previous["status"] == "resolved"
    assert previous["resolution"] == "请维护者核对链接"
    assert previous["resource_project_id"] is None and previous["resource_name"] is None
