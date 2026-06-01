import requests
import json
from flask import current_app
from openai import OpenAI


def _call_ai(prompt: str, max_tokens: int = 4000) -> str:
    try:
        client = OpenAI(
            api_key=current_app.config.get("OPENAI_API_KEY")
        )

        response = client.chat.completions.create(
            model="gpt-4.1-mini",
            messages=[
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=max_tokens
        )

        return response.choices[0].message.content.strip()

    except Exception as e:
        print(f"OpenAI Error: {e}")
        return ""


def _parse_questions_json(content: str) -> list:
    if '```' in content:
        parts = content.split('```')
        for part in parts:
            part = part.strip()
            if part.startswith('json'):
                part = part[4:].strip()
            if part.startswith('['):
                content = part
                break
    content = content.strip()
    if not content.startswith('['):
        start = content.find('[')
        if start != -1:
            content = content[start:]
    return json.loads(content)


def extract_text_from_file(file_storage) -> str:
    """Extract plain text from uploaded PDF, DOCX, or TXT file."""
    filename = file_storage.filename.lower()
    data = file_storage.read()

    if filename.endswith('.pdf'):
        import io
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(io.BytesIO(data))
            pages = [p.extract_text() or '' for p in reader.pages]
            return '\n'.join(pages).strip()
        except Exception as e:
            print(f"PDF parse error: {e}")
            return ''

    elif filename.endswith('.docx'):
        import io
        try:
            from docx import Document
            doc = Document(io.BytesIO(data))
            return '\n'.join(p.text for p in doc.paragraphs).strip()
        except Exception as e:
            print(f"DOCX parse error: {e}")
            return ''

    else:
        # Plain text: try utf-8 then cp1252
        for enc in ('utf-8', 'utf-8-sig', 'cp1252', 'latin-1'):
            try:
                return data.decode(enc).strip()
            except UnicodeDecodeError:
                continue
        return ''


def generate_quiz_with_ai(topic: str, num_questions: int = 5,
                          difficulty: str = "medium", language: str = "turkmen") -> list:
    lang_instruction = {
        "turkmen": "Türkmen dilinde",
        "russian": "на русском языке",
        "english": "in English"
    }.get(language, "Türkmen dilinde")

    prompt = f"""Sen bilim ulgamy üçin quiz soraglaryny döredýän AI-siň.

Tema: {topic}
Sorag sany: {num_questions}
Kynlyk derejesi: {difficulty}
Dil: {lang_instruction}

{lang_instruction} {num_questions} sany test soragyny dörediň. Her sorag 4 jogap warianty bolan (A, B, C, D) köp saýlawly bolmaly.

DIŇE şu JSON formatda jogap ber, başga hiç zat ýazma:
[
  {{
    "text": "Sorag teksti?",
    "option_a": "Jogap A",
    "option_b": "Jogap B",
    "option_c": "Jogap C",
    "option_d": "Jogap D",
    "correct_answer": "A",
    "points": 1
  }}
]"""

    try:
        content = _call_ai(prompt, max_tokens=3000)
        return _parse_questions_json(content)
    except Exception as e:
        print(f"AI Error: {e}")
        return []


def generate_quiz_from_content(content_text: str, num_questions: int = 5,
                                difficulty: str = "medium", language: str = "turkmen") -> list:
    """Generate MCQ questions from arbitrary text content (PDF/DOCX/text)."""
    lang_instruction = {
        "turkmen": "Türkmen dilinde",
        "russian": "на русском языке",
        "english": "in English"
    }.get(language, "Türkmen dilinde")

    # Truncate very long content to avoid token limits
    max_chars = 6000
    if len(content_text) > max_chars:
        content_text = content_text[:max_chars] + "\n...(gysgaldyldy)"

    prompt = f"""Sen bilim ulgamy üçin quiz soraglaryny döredýän AI-siň.

Aşakdaky tekste esaslanyp {lang_instruction} {num_questions} sany test soragy dörediň.
Kynlyk derejesi: {difficulty}

TEKST:
{content_text}

Her sorag 4 jogap warianty bolan (A, B, C, D) köp saýlawly bolmaly. Soraglar diňe berilen tekstdäki maglumatlardan bolmaly.

DIŇE şu JSON formatda jogap ber, başga hiç zat ýazma:
[
  {{
    "text": "Sorag teksti?",
    "option_a": "Jogap A",
    "option_b": "Jogap B",
    "option_c": "Jogap C",
    "option_d": "Jogap D",
    "correct_answer": "A",
    "points": 1
  }}
]"""

    try:
        content = _call_ai(prompt, max_tokens=4000)
        return _parse_questions_json(content)
    except Exception as e:
        print(f"AI Content Error: {e}")
        return []


def analyze_quiz_results(quiz_title: str, results: list, language: str = "turkmen") -> str:
    api_key = current_app.config.get('OPENROUTER_API_KEY', '')
    if not api_key or not results:
        return ""

    scores = [r['percentage'] for r in results]
    summary = (f"Quiz: {quiz_title}\nJemi talyp: {len(results)}\n"
               f"Ortaça bal: {sum(scores)/len(scores):.1f}%\n"
               f"Iň ýokary bal: {max(scores):.1f}%\n"
               f"Iň pes bal: {min(scores):.1f}%\n")

    lang_instruction = "Türkmen dilinde" if language == "turkmen" else "in English"
    prompt = f"""Sen bilim analitigi. Şu quiz netijelerini seljeriň we {lang_instruction} gysgaça düşündiriş ber:

{summary}

2-3 sany gysga jümle bilen: näme gowy, näme gowulaşmaly?"""

    try:
        return _call_ai(prompt, max_tokens=300)
    except Exception:
        return ""
