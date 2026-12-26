import hashlib
import importlib.util
import json
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

KEY = "test-key"


@pytest.fixture
def app(monkeypatch):
    for k, v in {"AWS_DEFAULT_REGION": "eu-west-2", "AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "x",
                 "TABLE": "t", "KEY_SHA256": hashlib.sha256(KEY.encode()).hexdigest(),
                 "SHOP_SEARCH_URL": "https://shop.test/?q={q}"}.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="t", BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in ("pk", "sk")])
        monkeypatch.setenv("TOPIC", boto3.client("sns").create_topic(Name="t")["TopicArn"])
        spec = importlib.util.spec_from_file_location("app", Path(__file__).parent.parent / "lambda/app.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.sent = []
        mod.sns.publish = lambda **kw: mod.sent.append(kw)
        yield mod


def call(app, route, body=None, key=KEY, **params):
    r = app.handler({"requestContext": {}, "routeKey": route, "headers": {"authorization": f"Bearer {key}"},
                     "pathParameters": params, "body": json.dumps(body) if body is not None else None}, None)
    return r["statusCode"], json.loads(r["body"])


def post(app, **body):
    return call(app, "POST /api/list", body)


def add(app, id, key="5000157024671", name="Beans", **kw):
    return post(app, action="add", id=id, key=key, name=name, **kw)


def test_wrong_or_missing_key_is_refused(app):
    assert call(app, "GET /api/list", key="nope")[0] == 401
    assert call(app, "GET /api/list", key="")[0] == 401
    assert app.handler({"requestContext": {}, "routeKey": "GET /api/list"}, None)["statusCode"] == 401


def test_repeat_scan_raises_quantity(app):
    add(app, "1", brand="Heinz")
    _, r = add(app, "2", brand="Heinz")
    assert r["items"] == [{"key": "5000157024671", "name": "Beans", "brand": "Heinz", "qty": 2, "done": False}]


def test_retry_of_same_scan_counts_once(app):
    add(app, "1")
    assert add(app, "1")[1]["items"][0]["qty"] == 1


def test_scanning_a_bought_item_starts_again(app):
    add(app, "1", qty=5)
    post(app, action="tick", key="5000157024671", done=True)
    item = add(app, "2")[1]["items"][0]
    assert (item["qty"], item["done"]) == (1, False)


def test_clear_keeps_unticked(app):
    add(app, "1")
    add(app, "2", key="t:milk", name="milk")
    post(app, action="tick", key="t:milk", done=True)
    _, r = post(app, action="clear")
    assert [i["name"] for i in r["items"]] == ["Beans"]


def test_ticking_or_removing_a_missing_item_does_not_create_it(app):
    assert post(app, action="tick", key="gone", done=True) == (200, {"items": []})
    assert post(app, action="remove", key="gone") == (200, {"items": []})


def test_product_names_are_shared(app):
    assert call(app, "GET /api/product/{code}", code="5000157024671")[0] == 404
    add(app, "1", brand="Heinz")
    assert call(app, "GET /api/product/{code}", code="5000157024671") == (200, {"name": "Beans", "brand": "Heinz"})


@pytest.mark.parametrize("body", [
    {}, [], {"action": "drop"}, {"action": "add"}, {"action": "tick", "key": "a", "done": "yes"},
    {"action": "add", "id": "1", "key": "a", "name": "b", "qty": 0},
    {"action": "add", "id": "1", "key": "a", "name": "b", "qty": True},
    {"action": "add", "id": "1", "key": "a", "name": "x" * 121}])
def test_bad_input_is_rejected(app, body):
    assert call(app, "POST /api/list", body)[0] == 400


def test_weekly_email(app):
    add(app, "1", brand="Heinz", qty=2)
    add(app, "2", key="t:milk", name="milk")
    post(app, action="tick", key="t:milk", done=True)
    app.handler({"job": "weekly"}, None)
    m = app.sent[0]
    assert m["Subject"].startswith("Weekly shopping list")
    assert m["Message"] == "1 to buy\n\n- Heinz Beans x 2\n  https://shop.test/?q=Heinz%20Beans"


def test_send_on_demand_and_empty_list(app):
    assert post(app, action="send")[0] == 200
    assert app.sent[0]["Message"] == "Nothing on the list this week."


def test_api_caller_cannot_trigger_the_weekly_job(app):
    app.handler({"requestContext": {}, "job": "weekly", "routeKey": "GET /api/list"}, None)
    assert app.sent == []
