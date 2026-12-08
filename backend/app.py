from flask import Flask, jsonify

from database import init_db
from mqtt_client import start_mqtt, stop_mqtt

app = Flask(__name__)


@app.route("/", methods=["GET"])
def index():
    return jsonify({
        "service": "Elderly Health Monitor",
        "status": "running"
    })


@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify({
        "status": "ok"
    }), 200


if __name__ == "__main__":

    # 初始化 SQLite
    init_db()

    # 啟動 MQTT 背景執行緒
    mqtt_client = start_mqtt()

    try:
        # 啟動 Flask
        app.run(
            host="127.0.0.1",
            port=5000,
            debug=False
        )

    finally:
        # 結束程式時關閉 MQTT
        stop_mqtt(mqtt_client)
