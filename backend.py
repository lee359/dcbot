"""Local Flask service for classifying family questions and querying Firestore."""

from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
import logging
import math
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request
import firebase_admin
from firebase_admin import firestore


logger = logging.getLogger(__name__)
app = Flask(__name__)
firebase_admin.initialize_app()
db = firestore.client()
TAIPEI = ZoneInfo("Asia/Taipei")


TRAINING_EXAMPLES = {
    "today": [
        "今天狀態如何", "今天的狀況", "今天有沒有異常", "查今日狀態", "今日狀況",
        "今天家人狀態", "今天的監測結果", "今天體重是多少", "目前體重", "現在狀況如何",
        "今天數據", "今天有什麼紀錄", "今天家人的健康狀態", "今天監測到什麼",
    ],
    "history": [
        "查詢歷史紀錄", "過去的紀錄", "之前的狀況", "最近一週紀錄", "昨天的狀態",
        "上週體重", "歷史資料", "最近的監測資料", "過去幾天的紀錄", "前幾天的數據",
        "查看以前的紀錄", "最近五筆資料", "過去的體重變化", "前一次紀錄",
    ],
    "unclear": [
        "幫我查一下", "請幫忙看看", "請問一下", "家人怎麼了", "查詢資料",
        "我想知道狀況", "可以幫我查嗎", "幫忙查詢", "給我資料", "狀態如何",
        "查一下家人", "有資料嗎", "請問目前如何", "我想查詢",
    ],
}


def _ngrams(text):
    normalized = "".join(char.lower() for char in text if not char.isspace())
    return [normalized[i:i + size] for size in (1, 2, 3)
            for i in range(max(0, len(normalized) - size + 1))]


class NaiveBayesIntentClassifier:
    """Small character n-gram multinomial Naive Bayes classifier (no API key)."""

    def __init__(self, examples):
        self.labels = tuple(examples)
        self.document_counts = Counter()
        self.feature_counts = defaultdict(Counter)
        self.total_features = Counter()
        self.vocabulary = set()
        for label, sentences in examples.items():
            for sentence in sentences:
                self.document_counts[label] += 1
                features = Counter(_ngrams(sentence))
                self.feature_counts[label].update(features)
                self.total_features[label] += sum(features.values())
                self.vocabulary.update(features)

    def classify(self, text):
        features = Counter(_ngrams(text))
        vocabulary_size = max(1, len(self.vocabulary))
        total_documents = sum(self.document_counts.values())
        scores = {}
        for label in self.labels:
            score = math.log(self.document_counts[label] / total_documents)
            denominator = self.total_features[label] + vocabulary_size
            for feature, count in features.items():
                probability = (self.feature_counts[label][feature] + 1) / denominator
                score += count * math.log(probability)
            scores[label] = score

        max_score = max(scores.values())
        exp_scores = {label: math.exp(score - max_score) for label, score in scores.items()}
        total = sum(exp_scores.values()) or 1
        probabilities = {label: value / total for label, value in exp_scores.items()}
        label = max(probabilities, key=probabilities.get)
        if label == "unclear" or probabilities[label] < 0.48:
            return "unclear"
        return label


classifier = NaiveBayesIntentClassifier(TRAINING_EXAMPLES)


def _format_record(snapshot):
    data = snapshot.to_dict() or {}
    created = data.get("createAt")
    if isinstance(created, datetime):
        created = created.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"時間：{created if created is not None else '未提供'}"]
    display_fields = ("device", "weight", "humidity", "temperature")
    found = False
    for field in display_fields:
        if field in data:
            lines.append(f"{field}：{data[field]}")
            found = True
    if not found:
        lines.append("文件中沒有 device、weight、humidity 或 temperature 欄位。")
    return "\n".join(lines)


def _today_status():
    now = datetime.now(TAIPEI)
    start = datetime.combine(now.date(), time.min, tzinfo=TAIPEI)
    end = start + timedelta(days=1)
    collection = db.collection("monitor")
    records = list(
        collection.where("createAt", ">=", start)
        .where("createAt", "<", end)
        .order_by("createAt", direction=firestore.Query.DESCENDING)
        .limit(1).stream()
    )
    if records:
        return "今日最新狀態：\n" + _format_record(records[0])

    # A document without a timestamp cannot be verified as today's data.
    existing = next(collection.limit(1).stream(), None)
    if existing is None:
        return "monitor 目前沒有資料。"
    if "createAt" not in (existing.to_dict() or {}):
        return ("monitor 有資料，但文件缺少 createAt 時間戳記，無法確認是否為今日狀態。"
                "請為每筆資料新增 Firestore Timestamp 類型的 createAt 欄位。")
    return "今天尚無紀錄。"


def _history():
    collection = db.collection("monitor")
    records = list(
        collection.order_by("createAt", direction=firestore.Query.DESCENDING)
        .limit(5).stream()
    )
    if records:
        return "最近的歷史紀錄：\n\n" + "\n\n".join(
            _format_record(record) for record in records
        )

    existing = next(collection.limit(1).stream(), None)
    if existing is None:
        return "monitor 目前沒有資料。"
    return ("monitor 有資料，但缺少 createAt 時間戳記，無法排序歷史紀錄。"
            "請為每筆資料新增 Firestore Timestamp 類型的 createAt 欄位。")


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/query")
def query():
    payload = request.get_json(silent=True) or {}
    question = str(payload.get("question", "")).strip()
    intent = payload.get("intent")
    if intent not in ("today", "history"):
        intent = classifier.classify(question)

    if intent == "unclear":
        return jsonify({
            "intent": "unclear",
            "reply": "我還不確定您想查哪一類資料，請選擇：今日狀態或歷史紀錄。",
        })

    try:
        reply = _today_status() if intent == "today" else _history()
        return jsonify({"intent": intent, "reply": reply})
    except Exception:
        logger.exception("Family Firestore query failed (intent=%s)", intent)
        return jsonify({
            "intent": intent,
            "reply": "查詢 Firestore 失敗，請檢查服務帳戶權限、資料欄位及終端機錯誤紀錄。",
        }), 503
