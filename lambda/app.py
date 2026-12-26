"""Shared shopping list: HTTP API plus the weekly email."""
import base64
import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

table = boto3.resource("dynamodb").Table(os.environ["TABLE"])
sns = boto3.client("sns")

HISTORY_DAYS = 400
MAX_ITEMS = 300


class BadRequest(Exception):
    pass


def handler(event, _context):
    if "requestContext" not in event:  # EventBridge Scheduler, not the API
        if event.get("job") == "weekly":
            send_list("Weekly shopping list")
        return {"ok": True}

    if not authorised(event.get("headers") or {}):
        return reply(401, {"error": "Wrong household key"})
    try:
        route = event.get("routeKey")
        if route == "GET /api/list":
            return reply(200, {"items": get_items()})
        if route == "GET /api/product/{code}":
            return get_product(event["pathParameters"]["code"])
        if route == "POST /api/list":
            return change_list(parse_body(event))
        return reply(404, {"error": "Not found"})
    except BadRequest as e:
        return reply(400, {"error": str(e)})


def reply(status, body):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(body, default=int),
    }


def authorised(headers):
    sent = headers.get("authorization", "").removeprefix("Bearer ").strip()
    digest = hashlib.sha256(sent.encode()).hexdigest()
    return hmac.compare_digest(digest, os.environ["KEY_SHA256"])


def parse_body(event):
    raw = event.get("body") or ""
    try:
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw)
        body = json.loads(raw)
    except ValueError:
        raise BadRequest("Body must be JSON") from None
    if not isinstance(body, dict):
        raise BadRequest("Body must be an object")
    return body


def text(body, field, limit, required=True):
    value = body.get(field, "")
    if not isinstance(value, str) or len(value) > limit:
        raise BadRequest(f"Invalid {field}")
    value = " ".join(value.split())  # also strips line breaks
    if required and not value:
        raise BadRequest(f"Missing {field}")
    return value


# ---------- List ----------

def get_items():
    rows, args = [], {"KeyConditionExpression": Key("pk").eq("LIST"), "ConsistentRead": True}
    while True:
        page = table.query(**args)
        rows += page["Items"]
        if "LastEvaluatedKey" not in page:
            break
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    rows.sort(key=lambda r: r["added"], reverse=True)
    return [{"key": r["sk"], "name": r["name"], "brand": r["brand"], "qty": r["qty"], "done": r["done"]} for r in rows]


def get_product(code):
    if not re.fullmatch(r"\d{8,14}", code):
        raise BadRequest("Invalid barcode")
    row = table.get_item(Key={"pk": "PRODUCT", "sk": code}).get("Item")
    if not row:
        return reply(404, {"error": "Unknown product"})
    return reply(200, {"name": row["name"], "brand": row["brand"]})


def change_list(body):
    action = body.get("action")
    if action == "add":
        add(body)
    elif action == "tick":
        tick(text(body, "key", 140), body.get("done"))
    elif action == "remove":
        table.delete_item(Key={"pk": "LIST", "sk": text(body, "key", 140)})
    elif action == "clear":
        for item in get_items():
            if item["done"]:
                delete_if_done(item["key"])
    elif action == "send":
        send_list("Shopping list")
    else:
        raise BadRequest("Unknown action")
    return reply(200, {"items": get_items()})


def add(body):
    key, name = text(body, "key", 140), text(body, "name", 120)
    brand = text(body, "brand", 80, required=False)
    qty = body.get("qty", 1)
    if type(qty) is not int or not 1 <= qty <= 99:
        raise BadRequest("Invalid qty")
    op_id = text(body, "id", 64)

    if len(get_items()) >= MAX_ITEMS:
        raise BadRequest("List is full")

    # The phone retries after losing signal. A repeated id is the same scan, so count it once.
    now = int(time.time())
    try:
        table.put_item(
            Item={"pk": "HISTORY", "sk": f"{key}#{op_id}", "name": name, "at": now,
                  "expires": now + HISTORY_DAYS * 86400},
            ConditionExpression=Attr("sk").not_exists(),
        )
    except ClientError as e:
        if not is_conflict(e):
            raise
        return

    row = {"pk": "LIST", "sk": key}
    try:  # still to buy: raise the quantity
        table.update_item(
            Key=row, UpdateExpression="ADD qty :q", ExpressionAttributeValues={":q": qty},
            ConditionExpression=Attr("done").eq(False),
        )
    except ClientError as e:  # new, or already bought: start again
        if not is_conflict(e):
            raise
        table.put_item(Item={**row, "name": name, "brand": brand, "qty": qty, "done": False, "added": time.time_ns()})

    if re.fullmatch(r"\d{8,14}", key):
        table.put_item(Item={"pk": "PRODUCT", "sk": key, "name": name, "brand": brand})


def tick(key, done):
    if not isinstance(done, bool):
        raise BadRequest("Invalid done")
    try:
        table.update_item(
            Key={"pk": "LIST", "sk": key}, UpdateExpression="SET done = :d",
            ExpressionAttributeValues={":d": done}, ConditionExpression=Attr("sk").exists(),
        )
    except ClientError as e:  # someone else removed it: nothing to tick
        if not is_conflict(e):
            raise


def delete_if_done(key):
    try:
        table.delete_item(Key={"pk": "LIST", "sk": key}, ConditionExpression=Attr("done").eq(True))
    except ClientError as e:  # scanned again just now: keep it
        if not is_conflict(e):
            raise


def is_conflict(error):
    return error.response["Error"]["Code"] == "ConditionalCheckFailedException"


# ---------- Email ----------

def send_list(title):
    items = [i for i in get_items() if not i["done"]]
    date = datetime.now(timezone.utc).strftime("%d %b")
    sns.publish(TopicArn=os.environ["TOPIC"], Subject=f"{title}, {date}", Message=message(items))


def message(items):
    if not items:
        return "Nothing on the list this week."
    url = os.environ.get("SHOP_SEARCH_URL", "")
    lines = [f"{len(items)} to buy", ""]
    for i in items:
        name = " ".join(filter(None, [i["brand"], i["name"]]))
        lines.append(f"- {name}" + (f" x {i['qty']}" if i["qty"] > 1 else ""))
        if url:
            lines += ["  " + url.replace("{q}", quote(name)), ""]
    return "\n".join(lines).rstrip()
