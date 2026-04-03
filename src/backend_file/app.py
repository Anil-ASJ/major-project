from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
import google.generativeai as genai
import os
import fitz  # PyMuPDF
from gtts import gTTS
from docx import Document
import sqlite3
import re
import logging

# --- Config / logging ---
logging.basicConfig(level=logging.INFO)
app = Flask(__name__)
CORS(app)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
AUDIO_FOLDER = os.path.join(BASE_DIR, 'audio')
DB_PATH = os.path.join(BASE_DIR, 'database.db')

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(AUDIO_FOLDER, exist_ok=True)

# --- Gemini API Key Configuration (use env var first, fallback to hardcoded if present) ---
GEMINI_API_KEY = "AIzaSyB2YB70JQ2Byj1UgRIb654JNiqchyPzac8"
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel("gemini-2.5-flash")


# --- Database helpers ---
def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def load_translations_map():
    conn = get_db_connection()
    rows = conn.execute("SELECT english_word, telugu_word FROM translations").fetchall()
    conn.close()
    # create dict with lowercase english keys
    return {row["english_word"].lower(): row["telugu_word"] for row in rows}


def replace_words_in_text(text):
    """
    Replace exact English words (word-boundary) with Telugu equivalents from DB.
    Case-insensitive for matching; replacement uses stored Telugu as-is.
    """
    mapping = load_translations_map()
    if not mapping:
        return text

    # Build regex to match any english word in mapping (word boundaries)
    # sort keys by length desc to prefer longest match
    keys = sorted(mapping.keys(), key=lambda k: -len(k))
    pattern = re.compile(r'\b(' + '|'.join(re.escape(k) for k in keys) + r')\b', flags=re.IGNORECASE)

    def repl(m):
        key = m.group(0).lower()
        return mapping.get(key, m.group(0))

    return pattern.sub(repl, text)


def clean_telugu_text(text):
    """Keep only Telugu script characters and whitespace/newlines."""
    if not text:
        return ""

    # Telugu Unicode block U+0C00 - U+0C7F
    # Allow spaces/newlines and optionally limited punctuation if needed.
    cleaned = re.sub(r'[^\u0C00-\u0C7F\s]', '', text)

    # Normalize whitespace
    cleaned = re.sub(r'[ \t\r]+', ' ', cleaned)
    cleaned = re.sub(r'\n+', '\n', cleaned)
    cleaned = cleaned.strip()

    return cleaned


# --- Routes for managing translations ---
@app.route('/add_translation', methods=['POST'])
def add_translation():
    try:
        data = request.get_json()
        english = (data.get('english_word') or "").strip()
        telugu = (data.get('telugu_word') or "").strip()
        if not english or not telugu:
            return jsonify({"error": "english_word and telugu_word required"}), 400
        conn = get_db_connection()
        try:
            conn.execute(
                "INSERT INTO translations (english_word, telugu_word) VALUES (?, ?)",
                (english, telugu),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            # update existing
            conn.execute(
                "UPDATE translations SET telugu_word = ? WHERE english_word = ?",
                (telugu, english),
            )
            conn.commit()
        conn.close()
        return jsonify({"message": "Pair saved"}), 201
    except Exception as e:
        logging.exception("add_translation error")
        return jsonify({"error": "failed", "details": str(e)}), 500


@app.route('/translations', methods=['GET'])
def list_translations():
    try:
        conn = get_db_connection()
        rows = conn.execute("SELECT id, english_word, telugu_word FROM translations ORDER BY english_word").fetchall()
        conn.close()
        data = [{"id": r["id"], "english_word": r["english_word"], "telugu_word": r["telugu_word"]} for r in rows]
        return jsonify({"translations": data})
    except Exception as e:
        logging.exception("list_translations error")
        return jsonify({"error": "failed", "details": str(e)}), 500


# --- Upload endpoint ---
@app.route('/upload', methods=['POST'])
def upload_file():
    try:
        if 'file' not in request.files:
            return jsonify({"error": "No file part"}), 400
        file = request.files['file']
        if file.filename == '':
            return jsonify({"error": "No filename"}), 400
        filename = file.filename
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        file.save(filepath)
        logging.info(f"File uploaded: {filename}")
        return jsonify({"message": "File uploaded successfully!", "filename": filename})
    except Exception as e:
        logging.exception("Upload Error")
        return jsonify({"error": "Upload failed", "details": str(e)}), 500


# --- Translate endpoint (integrates DB replacements) ---
@app.route('/translate', methods=['POST'])
def translate_file():
    try:
        data = request.get_json()
        filename = data.get('filename')
        if not filename:
            return jsonify({"error": "No filename provided"}), 400
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        if not os.path.exists(filepath):
            return jsonify({"error": "File not found"}), 404

        ext = filename.lower().split('.')[-1]
        text = ""
        if ext == "pdf":
            doc = fitz.open(filepath)
            text = "\n".join([page.get_text() for page in doc])
            doc.close()
        elif ext == "txt":
            with open(filepath, "r", encoding="utf-8") as f:
                text = f.read()
        elif ext == "docx":
            docx = Document(filepath)
            text = "\n".join([para.text for para in docx.paragraphs])
        else:
            return jsonify({"error": "Unsupported file type"}), 400

        if not text or not text.strip():
            return jsonify({"error": "No text extracted from file."}), 400

        # 1) apply DB-driven replacements to English text (creates mixed text)
        mixed_text = replace_words_in_text(text)
        logging.info("Applied DB replacements; length: %d -> %d", len(text), len(mixed_text))

        # 2) instruct Gemini to translate remaining English into Telugu but keep existing Telugu words
        prompt = (
            "Translate the following mixed English/Telugu text into Telugu. "
            "IMPORTANT RULES:\n"
            "1. Do NOT change words that are already in Telugu.\n"
            "2. Only translate English parts to natural, meaningful Telugu.\n"
            "3. Maintain proper sentence structure and grammar.\n"
            "4. Ensure sentences are coherent and easy to read.\n"
            "5. Use natural Telugu vocabulary that conveys the original meaning.\n"
            "6. Output only the translated Telugu text in well-formed sentences (no explanations).\n\n"
            f"{mixed_text[:30000]}"  # truncate to safe prompt size
        )
        logging.info("Prompt to Gemini (truncated): %s", prompt[:300])

        response = model.generate_content(prompt)
        translated = getattr(response, "text", "") or str(response)
        translated = translated.strip()
        logging.info("Gemini response length: %d", len(translated))

        # Enforce pure Telugu output, remove any English letters, other language text, punctuation/symbols.
        pure_telugu = clean_telugu_text(translated)

        return jsonify({"translated_text": pure_telugu})
    except Exception as e:
        logging.exception("Translation Error")
        return jsonify({"error": "Translation failed", "details": str(e)}), 500


# --- TTS endpoint ---
@app.route('/tts', methods=['POST'])
def tts():
    try:
        data = request.get_json()
        text = data.get('text')
        if not text:
            return jsonify({"error": "No text provided"}), 400
        tts_obj = gTTS(text=text, lang='te')
        audio_path = os.path.join(AUDIO_FOLDER, 'output.mp3')
        tts_obj.save(audio_path)
        logging.info("Audio generated for text length: %d", len(text))
        return send_file(audio_path, mimetype="audio/mpeg")
    except Exception as e:
        logging.exception("TTS Error")
        return jsonify({"error": "TTS failed", "details": str(e)}), 500


if __name__ == '__main__':
    app.run(debug=True, host="0.0.0.0", port=5000)