from flask import Flask, request, render_template, jsonify
from werkzeug.utils import secure_filename
import os
from openai import OpenAI
import base64
import json

ALLOWED_EXT = {'.jpg', '.jpeg', '.png', '.webp'}

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = int(os.getenv('MAX_UPLOAD_MB', '8')) * 1024 * 1024
app.config['UPLOAD_FOLDER'] = os.getenv('UPLOAD_FOLDER', 'uploads')

# Read your API key from environment: OPENAI_API_KEY
client = OpenAI()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/identify', methods=['POST'])
def identify():
    try:
        # ---- Required form fields (state + EULA) ----
        state = (request.form.get("state") or "").strip()
        eula_agree = (request.form.get("eula_agree") or "").strip().lower() in ['true', '1', 'yes', 'on']

        if not state:
            return jsonify({"error": "Please select a state before uploading."}), 400
        if not eula_agree:
            return jsonify({"error": "Please accept the EULA before uploading."}), 400

        # ---- File presence & validation ----
        if "image" not in request.files:
            return jsonify({"error": "No image uploaded"}), 400

        f = request.files["image"]
        if f.filename == "":
            return jsonify({"error": "Empty filename"}), 400

        ext = os.path.splitext(f.filename)[1].lower()
        if ext not in ALLOWED_EXT:
            return jsonify({"error": f"Unsupported file type {ext}"}), 400

        # Basic mimetype guard
        if not (f.mimetype or "").startswith("image/"):
            return jsonify({"error": "Invalid MIME type; please upload an image."}), 400

        # ---- Save upload ----
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        safe_name = secure_filename(f.filename)
        saved_path = os.path.join(app.config['UPLOAD_FOLDER'], safe_name)
        f.save(saved_path)

        # ---- Encode for model ----
        with open(saved_path, "rb") as imgf:
            b64 = base64.b64encode(imgf.read()).decode("utf-8")
        mime = (f.mimetype or "image/jpeg").split("/")[-1]
        data_url = f"data:image/{mime};base64,{b64}"

        # ---- Model prompt ----
        system_msg = (
            "You are an agronomy/pest identification assistant. "
            "Given an image, determine whether it shows an insect. "
            "If it does not, set non_insect=true. "
            "If it does, list one or more likely insect identifications with confidence scores (0-1) "
            "and a qualitative pest_level of 'low', 'medium', or 'high' based on potential damage typical for that species "
            "and the apparent severity in the image. "
            "Return STRICT JSON with keys: non_insect (bool), overall_pest_level ('low'|'medium'|'high'|'unknown'), "
            "detections (array of objects with keys: name, confidence, pest_level). "
            "Do not include any extra keys or prose."
        )

        user_text = (
            f"US State: {state or 'unknown'}. "
            "If multiple different insects seem present, include multiple entries in 'detections'. "
            "If none appear to be insects, set non_insect=true and return an empty detections list."
        )

        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_msg},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                },
            ],
            temperature=0.1,
        )

        content = resp.choices[0].message.content

        # ---- Parse model JSON safely ----
        try:
            j = json.loads(content)
        except Exception:
            j = {}

        non_insect = bool(j.get("non_insect")) if isinstance(j.get("non_insect"), bool) else False
        if non_insect:
            overall_pest_level = "none"
            clean_detections = []
        else:
            overall_pest_level = j.get("overall_pest_level") if j.get("overall_pest_level") in ["low", "medium", "high", "unknown"] else "unknown"
            detections = j.get("detections") if isinstance(j.get("detections"), list) else []
            clean_detections = []
            for d in detections:
                if not isinstance(d, dict):
                    continue
                name = d.get("name") or "unknown"
                try:
                    conf = float(d.get("confidence", 0))
                except Exception:
                    conf = 0.0
                pl = d.get("pest_level") if d.get("pest_level") in ["low", "medium", "high"] else "low"
                clean_detections.append({"name": name, "confidence": round(conf, 3), "pest_level": pl})

        return jsonify({
            "state": state or "unknown",
            "non_insect": non_insect,
            "overall_pest_level": overall_pest_level,
            "detections": clean_detections,
            "filename": os.path.basename(saved_path)
        })

    except Exception as e:
        # Don’t leak stack traces to users in production
        return jsonify({"error": str(e)}), 500

# ---- Utility routes ----
@app.route('/health')
def health():
    return "ok", 200

@app.route('/uploads', methods=['GET'])
def list_uploads():
    folder = app.config['UPLOAD_FOLDER']
    os.makedirs(folder, exist_ok=True)
    files = []
    try:
        for name in sorted(os.listdir(folder)):
            p = os.path.join(folder, name)
            if os.path.isfile(p):
                size = os.path.getsize(p)
                files.append({"name": name, "size_bytes": size})
    except Exception as e:
        return jsonify({"error": f"Unable to list uploads: {e}"}), 500
    return jsonify({"uploads": files})

@app.route('/eula')
def eula():
    html = """<!DOCTYPE html>
<html><head><meta charset='utf-8'><title>EULA</title>
<style>body{font-family:system-ui;margin:24px;max-width:800px}</style>
</head><body>
<h1>End-User License Agreement (Preview)</h1>
<p>This is a placeholder EULA for testing. By using this site, you agree that:
<ul>
<li>This tool is provided “as is” for informational purposes only.</li>
<li>You are responsible for verifying any identification or advice before acting.</li>
<li>We may process uploaded images to provide results.</li>
</ul>
</p>
<p>We will replace this text with our final EULA later.</p>
</body></html>"""
    return html, 200, {"Content-Type": "text/html; charset=utf-8"}

if __name__ == '__main__':
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    port = int(os.getenv('PORT', '8080'))
    app.run(host='0.0.0.0', port=port, debug=os.getenv('DEBUG', '0') == '1')
