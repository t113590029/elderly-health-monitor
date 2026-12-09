import argparse
import json
import random
import time
from datetime import datetime

import paho.mqtt.client as mqtt

BROKER = "localhost"
PORT = 1883
HEARTBEAT_EVERY = 10  # seconds


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def make_reading(device_id, mode, step):
    heart_rate = random.randint(65, 90)
    fall = False
    motion = True
    if mode == "high_hr":
        heart_rate = random.randint(125, 150)
    elif mode == "fall":
        fall = (step == 0)
        motion = False
    return {"device_id": device_id, "timestamp": now(),
            "heart_rate": heart_rate, "fall": fall, "motion": motion}


def main():
    parser = argparse.ArgumentParser(description="Wearable device simulator")
    parser.add_argument("--device", default="dev01")
    parser.add_argument("--mode", choices=["normal", "high_hr", "fall", "silent"], default="normal")
    parser.add_argument("--interval", type=int, default=3)
    args = parser.parse_args()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=args.device)
    client.connect(BROKER, PORT)
    client.loop_start()

    vitals_topic = f"elder/{args.device}/vitals"
    heartbeat_topic = f"elder/{args.device}/heartbeat"
    print(f"[{args.device}] mode={args.mode} – press Ctrl+C to stop")

    step = 0
    last_heartbeat = 0
    try:
        while True:
            if args.mode != "silent":
                data = make_reading(args.device, args.mode, step)
                client.publish(vitals_topic, json.dumps(data))
                print("vitals   ", data)
                if time.time() - last_heartbeat >= HEARTBEAT_EVERY:
                    beat = {"device_id": args.device, "timestamp": now()}
                    client.publish(heartbeat_topic, json.dumps(beat))
                    print("heartbeat", beat)
                    last_heartbeat = time.time()
            step += 1
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("stopped")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
