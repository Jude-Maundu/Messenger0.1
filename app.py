"""
Flask web UI for the WhatsApp auto-sender.

Routes:
  GET  /            → the UI
  POST /api/wake    → start Chrome and show QR
  GET  /api/qr      → screenshot of WhatsApp Web (QR code)
  GET  /api/logged_in → check if logged in
  POST /api/send    → start a job (returns job_id)
  GET  /api/status  → poll job progress
  POST /api/close   → close Chrome
"""
import os
import io
import uuid
import threading
from flask import Flask, render_template, request, jsonify, send_file
from sender import WhatsAppSender

app = Flask(__name__)

sender = WhatsAppSender()
jobs = {}
worker_lock = threading.Lock()


def _run_job(job_id, phone, message, count, delay):
    job = jobs[job_id]

    def log(msg):
        job["logs"].append(msg)

    def on_progress(sent, total):
        job["sent"] = sent
        job["total"] = total

    try:
        with worker_lock:
            job["state"] = "running"
            log(f"🚀 Job started: {message!r} × {count} → {phone}")
            sender.send_repeated(phone, message, count, delay=delay,
                                 log=log, on_progress=on_progress)
            job["state"] = "done"
    except Exception as e:
        job["state"] = "error"
        log(f"❌ Job error: {e}")


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/wake", methods=["POST"])
def api_wake():
    threading.Thread(target=sender.start_browser_only, daemon=True).start()
    return jsonify(ok=True)


@app.route("/api/qr")
def api_qr():
    png = sender.get_qr_png()
    if png is None:
        return jsonify(error="no browser"), 400
    return send_file(io.BytesIO(png), mimetype="image/png")


@app.route("/api/debug")
def api_debug():
    return jsonify(sender.debug_info())


@app.route("/api/logged_in")
def api_logged_in():
    return jsonify(logged_in=sender.is_logged_in())


@app.route("/api/send", methods=["POST"])
def api_send():
    data = request.get_json(force=True) or {}
    phone = str(data.get("number", "")).strip()
    message = str(data.get("message", "")).strip()
    try:
        count = int(data.get("count", 10))
    except ValueError:
        return jsonify(error="count must be a number"), 400
    try:
        delay = float(data.get("delay", 1.5))
    except ValueError:
        delay = 1.5

    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) < 7:
        return jsonify(error="Enter a valid phone number with country code."), 400
    if not message:
        return jsonify(error="Message cannot be empty."), 400
    if count < 1 or count > 500:
        return jsonify(error="count must be between 1 and 500."), 400

    job_id = str(uuid.uuid4())
    jobs[job_id] = {
        "state": "queued",
        "logs": [],
        "sent": 0,
        "total": count,
        "phone": phone,
        "message": message,
    }
    t = threading.Thread(target=_run_job,
                         args=(job_id, phone, message, count, delay),
                         daemon=True)
    t.start()
    return jsonify(job_id=job_id)


@app.route("/api/status")
def api_status():
    job_id = request.args.get("job_id", "")
    job = jobs.get(job_id)
    if not job:
        return jsonify(error="unknown job"), 404
    return jsonify(
        state=job["state"],
        sent=job["sent"],
        total=job["total"],
        logs=job["logs"][-15:],
    )


@app.route("/api/close", methods=["POST"])
def api_close():
    sender.close()
    return jsonify(ok=True)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)