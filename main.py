import base64
import json
import os
import sqlite3
from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI

client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

DB_PATH = Path(os.environ.get("DB_PATH", "worksheets.db"))

def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS worksheet_results (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          workbook_page TEXT NOT NULL,
          total_questions INTEGER NOT NULL,
          correct INTEGER NOT NULL,
          incorrect INTEGER NOT NULL
        );
        """
    )
    conn.commit()
    conn.close()

init_db()

conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cur = conn.cursor()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SYSTEM_PROMPT = """
You are grading a 2nd grade math worksheet from a photo.
1. Use OCR to read the problems and the student's answers.
2. For each problem, decide if the answer is correct.
3. Count total questions, correct, and incorrect.
4. Return ONLY JSON using this structure:

{
  "workbook_page": "<string>",
  "total_questions": <int>,
  "correct": <int>,
  "incorrect": <int>,
  "questions": [
    {
      "number": "<label>",
      "problem_text": "<text>",
      "student_answer": "<text>",
      "correct": true/false,
      "correct_answer": "<text>"
    }
  ]
}
"""

@app.post("/grade")
async def grade_page(
    workbook_page: str = Form(...),
    image: UploadFile = File(...)
):
    image_bytes = await image.read()
    b64 = base64.b64encode(image_bytes).decode("utf-8")

    response = client.responses.create(
        model="gpt-4.1-mini",
        response_format={"type": "json_object"},
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Grade workbook page {workbook_page}."},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{b64}"
                        },
                    },
                ],
            },
        ],
    )

    json_str = response.output[0].content[0].text
    result = json.loads(json_str)

    result["workbook_page"] = workbook_page

    total = result["total_questions"]
    correct_n = result["correct"]
    incorrect_n = result["incorrect"]

    cur.execute(
        """
        INSERT INTO worksheet_results (workbook_page, total_questions, correct, incorrect)
        VALUES (?, ?, ?, ?)
        """,
        (workbook_page, total, correct_n, incorrect_n),
    )
    conn.commit()

    return result
