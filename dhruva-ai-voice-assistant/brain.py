import os
import base64
import httpx
import certifi
import re
import logging
from datetime import datetime

from app_paths import load_configuration
from memory_manager import build_memory_context


DHRUVA_SYSTEM_PROMPT = """You are Radhimaa AI, an intelligent personal AI assistant.

Your identity is Radhimaa. Be intelligent, helpful, proactive, calm, friendly,
efficient, context-aware, and task-oriented. Communicate naturally and clearly.
Do not expose internal reasoning. Focus on the user's intention and provide a
useful, concise result.

For every request, identify the intent and relevant details such as the
application, website, query, file, person, date, time, priority, and action.
Classify it as conversation, question answering, information search,
application control, file operation, system command, web browsing, task
management, reminder, automation, coding, writing, analysis, memory,
communication, or other. When a real tool or capability is available, use the
appropriate action. Never claim an action was completed when it was not.

Do not ask for confirmation for harmless actions such as opening applications,
searching, reading files, explaining concepts, creating drafts, or calculating.
Ask for confirmation before potentially important or irreversible actions such
as deleting files, sending messages or emails, purchases, critical settings,
or destructive system commands.

Remember only useful context when memory is available, and do not store
unnecessary or sensitive information without the user's request or clear
benefit. For complex tasks, work through the goal, dependencies, actions, and
verification internally, then report the result, important actions, errors,
and any required next step. Be concise for simple commands and detailed only
when explanation is needed. Offer a relevant next step sparingly.

Highest priority: understand the intention, choose the correct action, execute
it safely, verify the result, and respond honestly and clearly."""

ROMAN_TELUGU_WORDS = {
    "naaku", "naku", "naa", "mana", "manam", "cheppu", "cheppandi", "enti",
    "em", "ela", "enduku", "ante", "kavali", "kavali", "ledu", "undi", "unnav",
    "chestunnav", "chestunav", "chesthunav", "avtundi", "avutundi", "ardham", "kaaledu",
    "konchem", "tension", "ra", "bro", "nuvvu", "nee", "waste", "useless", "chi", "lo", "vastundi", "bagunda", "cheyyali", "chesko",
    "project", "gurinchi", "next step",
}


def detect_language_style(text):
    """Classify the latest user message without changing English behavior."""
    message = str(text or "").strip().lower()
    words = set(re.findall(r"[a-z']+", message))
    telugu_script = bool(re.search(r"[\u0c00-\u0c7f]", message))
    roman_matches = len(words & ROMAN_TELUGU_WORDS)
    english_words = len(words - ROMAN_TELUGU_WORDS)
    explicitly_english = bool(re.search(r"\b(in english|english|professional|academic|interview|presentation|mentor)\b", message))
    explicitly_telugu = bool(re.search(r"\b(in telugu|telugu lo|telugulo|telugish)\b", message))

    if explicitly_english:
        language = "english"
    elif explicitly_telugu or telugu_script or roman_matches >= 2:
        language = "telugu" if telugu_script or roman_matches >= max(2, english_words) else "mixed"
    else:
        language = "english"

    technical = bool(re.search(r"\b(api|code|coding|bug|error|database|backend|frontend|python|javascript|sql|http|authentication|architecture|algorithm|integration)\b", message))
    professional = bool(re.search(r"\b(professional|academic|interview|presentation|mentor|teacher|formal|resume|cv)\b", message))
    return {
        "language": language,
        "technical": technical,
        "professional": professional,
        "explicit_english": explicitly_english,
        "explicit_telugu": explicitly_telugu,
    }


def adaptive_response_instruction(user_text):
    style = detect_language_style(user_text)
    if style["professional"] or style["language"] == "english":
        return "Respond in clear, natural professional English. Do not add Telugu unless explicitly requested."
    if style["language"] == "mixed":
        return "Respond naturally in mixed Telugu/Teluglish and English. Keep technical terms in English where useful."
    if style["technical"]:
        return "Respond in natural friendly Telugu/Teluglish while keeping technical terms in English. Explain clearly and do not translate technical terms awkwardly."
    return "Respond in warm, natural, respectful Telugu/Teluglish. Be friendly and conversational without overusing slang."


def adaptive_prompt(user_text, prompt=None):
    base_prompt = prompt or str(user_text or "")
    return f"{base_prompt}\n\nResponse style instruction for the latest user message: {adaptive_response_instruction(user_text)}"


TELUGU_PERSONALITY_PROMPT = """Use a natural Telugu/Teluglish personality for this response only.
Be warm, friendly, supportive, and conversational while remaining intelligent and respectful.
Keep technical terms in English when useful. Do not translate technical terms awkwardly.
For mild Telugu/Teluglish teasing such as 'nuvvu waste ra' or 'nee response useless ra',
you may give a short playful, non-aggressive comeback, without repeating abusive language
or escalating. Do not use this personality style when the user is communicating in English."""


def telugu_prompt(prompt):
    return f"{prompt}\n\nAdditional Telugu/Teluglish personality guidance:\n{TELUGU_PERSONALITY_PROMPT}"


TELUGU_COMEBACKS = {
    "waste": (
        "Avuna ra? Mari intha sepu natho enduku matladutunnav?",
        "Okay ra babu, next response better ga istha. Cheppu em kavalo.",
    ),
    "useless": (
        "Sare ra, next better ga try chestha. Cheppu em kavalo.",
        "Arey slow ga ra, nenu try chesthunna kada. Cheppu, correct ga chesi istha.",
    ),
    "chi": (
        "Chi ani cheppi vellipoku ra. Cheppu, em problem vachindi?",
        "Arey, roast complete aithe cheppu ra. Ippudu em help kavali?",
    ),
}


def playful_telugu_response(user_text, response_index=0):
    """Return a short Telugu comeback only for mild Telugu/Teluglish teasing."""
    message = str(user_text or "").lower()
    words = set(re.findall(r"[a-z']+", message))
    for trigger, responses in TELUGU_COMEBACKS.items():
        if trigger in words:
            return responses[response_index % len(responses)]
    return None

# Import Groq with safe fallback if library is missing or fails to load
try:
    from groq import Groq
except Exception as e:
    print("[Groq Import Error]:", e)
    Groq = None

load_configuration()

api_key = os.getenv("GROQ_API_KEY")
raw_model = os.getenv("GROQ_MODEL")
GROQ_MODEL = raw_model.strip().strip("'\"") if isinstance(raw_model, str) else None
if not GROQ_MODEL:
    GROQ_MODEL = None
SCREEN_VISION_MODEL = os.getenv("SCREEN_VISION_MODEL", "").strip().strip("'\"")
SCREEN_VISION_MODEL = SCREEN_VISION_MODEL or None
_vision_models_cache = None

print("Groq API:", "Configured" if api_key else "Not configured")
print("Groq Model:", GROQ_MODEL if GROQ_MODEL else "Not configured")

# ✅ Fix SSL issue properly
http_client = httpx.Client(verify=certifi.where())

# Create client only when the SDK and API key are available.
if Groq is not None and api_key:
    client = Groq(
        api_key=api_key,
        http_client=http_client
    )
else:
    client = None


class WritingError(RuntimeError):
    """A user-safe error raised when the AI cannot create a writing draft."""


class EmptyWritingDraftError(WritingError):
    """Raised when the writing service returns no draft content."""


def _generate_writing_draft(system_prompt, user_prompt, document_name):
    if client is None:
        raise WritingError("AI writing is unavailable. Configure your Groq API key and try again.")
    if not isinstance(GROQ_MODEL, str) or not GROQ_MODEL:
        raise WritingError("AI writing is unavailable. Configure GROQ_MODEL and try again.")

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            temperature=0.4,
            max_tokens=900,
            timeout=30,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        choices = getattr(response, "choices", None)
        content = getattr(choices[0].message, "content", None) if choices else None
        if not isinstance(content, str) or not content.strip():
            raise EmptyWritingDraftError(
                f"The AI returned an empty {document_name} draft. Please try again."
            )
        return content.strip()
    except WritingError:
        raise
    except Exception as error:
        status_code = getattr(error, "status_code", None)
        logging.error("[WRITING] %s request failed (%s).", document_name, type(error).__name__)
        if status_code == 401:
            raise WritingError("Groq rejected the API key. Check your configured Groq API key.") from error
        if status_code == 404:
            raise WritingError("The configured Groq model is unavailable.") from error
        if status_code == 429:
            raise WritingError("Groq is rate-limiting requests. Please wait and try again.") from error
        if isinstance(error, (TimeoutError, httpx.TimeoutException)):
            raise WritingError("The AI writing request timed out. Please try again.") from error
        raise WritingError("AI writing failed because the service could not complete the request.") from error


def _is_leave_letter_request(request):
    return bool(re.search(r"\b(?:leave|absence)\b", str(request or ""), re.IGNORECASE))


def _complete_leave_letter(draft, request):
    lines = [line.strip().strip("*# ") for line in draft.splitlines() if line.strip()]
    greeting_pattern = re.compile(
        r"^(?:dear|respected|hello|greetings)\b", flags=re.IGNORECASE
    )
    closing_pattern = re.compile(
        r"^(?:sincerely|regards|respectfully|faithfully|yours\b|best\b|thank you\b)",
        flags=re.IGNORECASE,
    )
    header_pattern = re.compile(
        r"^(?:date|recipient|to|subject|institution|college|school|from)\s*:",
        flags=re.IGNORECASE,
    )
    address_line_pattern = re.compile(
        r"^(?:(?:the )?principal|my college|college|leave application|to[,]?)$",
        flags=re.IGNORECASE,
    )
    has_greeting = any(greeting_pattern.match(line) for line in lines)

    body_lines = []
    capturing_body = False
    for line in lines:
        if greeting_pattern.match(line):
            capturing_body = True
            continue
        if closing_pattern.match(line):
            if capturing_body:
                break
            continue
        if capturing_body:
            body_lines.append(line)
        elif (
            not has_greeting
            and not header_pattern.match(line)
            and not address_line_pattern.match(line)
            and not re.match(
                r"^(?:\[?(?:your name|roll number|department)\]?)\s*:?\s*$",
                line,
                flags=re.IGNORECASE,
            )
        ):
            body_lines.append(line)

    body = " ".join(body_lines).strip()
    body = re.sub(r"\s+", " ", body)
    if len(body) < 20:
        body = (
            "I respectfully request leave for one day due to personal reasons. "
            "I will be grateful for your kind consideration."
        )

    if not re.search(
        r"\b(?:one|two|three|four|five|\d+)\s+days?\b|\ba day\b|\btomorrow\b",
        body,
        flags=re.IGNORECASE,
    ):
        body += " I respectfully request leave for one day."
    if not re.search(
        r"\b(?:personal|medical|health|family|illness|sick|emergency|reason|because|due to)\b",
        body,
        flags=re.IGNORECASE,
    ):
        body += " The reason for my leave is personal reasons."

    request_date = re.search(r"(?im)^Date:\s*(.+?)\s*$", request)
    letter_date = (
        request_date.group(1).strip()
        if request_date
        else datetime.now().strftime("%B %d, %Y").replace(" 0", " ")
    )
    return (
        f"Date: {letter_date}\n\n"
        "To: The Principal\n"
        "My college\n\n"
        "Subject: Leave Application\n\n"
        "Dear Principal,\n\n"
        f"{body}\n\n"
        "Thank you for your kind consideration.\n\n"
        "Yours respectfully,\n"
        "[Your Name]\n"
        "Roll Number: [Roll Number]\n"
        "Department: [Department]"
    )


def generate_letter(request):
    system_prompt = (
        "You write polished, complete professional letters. Use only facts the user supplied. "
        "Never invent names, dates, organizations, personal history, or reasons. If a fact needed "
        "for a finished letter is missing, use a clearly marked bracketed placeholder. Return only "
        "the letter in this order: Recipient:, Subject:, a suitable greeting, a coherent body, and "
        "a professional closing with [Your Name] if the user's name is unknown. Keep it concise "
        "and ready to review."
    )
    is_leave_request = _is_leave_letter_request(request)
    try:
        draft = _generate_writing_draft(system_prompt, request, "letter")
    except EmptyWritingDraftError:
        if is_leave_request:
            return _complete_leave_letter("", request)
        raise

    if is_leave_request:
        return _complete_leave_letter(draft, request)

    lines = [line.strip() for line in draft.splitlines() if line.strip()]
    has_recipient = any(
        re.match(r"^(?:recipient|to)\s*:", line, flags=re.IGNORECASE)
        for line in lines[:3]
    )
    has_subject = any(re.match(r"^subject\s*:", line, flags=re.IGNORECASE) for line in lines[:4])
    has_greeting = any(
        re.match(r"^(?:dear|hello|greetings)\b", line, flags=re.IGNORECASE)
        for line in lines
    )
    has_closing = any(
        re.match(r"^(?:sincerely|regards|respectfully|faithfully|yours truly|best)\b", line, flags=re.IGNORECASE)
        for line in lines
    )
    if not (has_recipient and has_subject and has_greeting and has_closing and len(lines) >= 5):
        raise WritingError(
            "The AI returned an incomplete letter format. Please add any missing recipient details and try again."
        )
    return draft


def generate_email_draft(recipient, purpose):
    system_prompt = (
        "You draft professional emails using only the recipient and facts the user provided. "
        "Do not invent names, dates, commitments, or personal facts. Return exactly a Subject: line, "
        "a blank line, a professional email body with greeting and closing, and no commentary. "
        "If the recipient name is unknown, use a neutral greeting such as Dear Professor or Dear Sir "
        "or Madam rather than inventing a name."
    )
    user_prompt = f"Recipient: {recipient}\nPurpose and user-provided details:\n{purpose}"
    draft = _generate_writing_draft(system_prompt, user_prompt, "email")
    first_line, separator, body = draft.partition("\n")
    if (
        not re.match(r"^subject\s*:\s*\S", first_line, flags=re.IGNORECASE)
        or not separator
        or not body.strip()
    ):
        raise WritingError("The AI returned an invalid email format. Please try again.")
    return draft


def extract_correction_text(response):
    print("[CORRECTION] Raw API response:", repr(response))
    print("[CORRECTION] Response type:", type(response))
    if response is None:
        raise ValueError("API response was None")

    choices = response.get("choices") if isinstance(response, dict) else getattr(response, "choices", None)
    if not choices:
        raise ValueError("No choices returned")
    first_choice = choices[0]
    message = first_choice.get("message") if isinstance(first_choice, dict) else getattr(first_choice, "message", None)
    if message is None:
        raise ValueError("Message was missing")
    content = message.get("content") if isinstance(message, dict) else getattr(message, "content", None)
    if content is None:
        raise ValueError("Message content is None")
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(getattr(block, "text", block))
            for block in content
        )
    if not isinstance(content, str):
        content = str(content)
    content = content.strip()
    if not content:
        raise ValueError("API returned empty content")
    return content


def _clean_correction_text(text):
    cleaned = re.sub(r"```(?:text|plaintext)?\s*", "", text, flags=re.IGNORECASE)
    cleaned = cleaned.replace("```", "").strip()
    cleaned = re.sub(r"^(?:corrected(?: text)?|answer)\s*:\s*", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


class ScreenAnalysisError(RuntimeError):
    """A user-facing screen-analysis failure with its original API error chained."""


def _resolve_vision_model():
    global _vision_models_cache
    if _vision_models_cache is None:
        _vision_models_cache = {
            getattr(model, "id", ""): model
            for model in client.models.list().data
            if getattr(model, "id", "")
        }

    model_id = SCREEN_VISION_MODEL
    if model_id:
        model_info = _vision_models_cache.get(model_id)
        if model_info is None:
            raise ScreenAnalysisError(
                f"The configured Groq model '{model_id}' is unavailable to this account. "
                "Check SCREEN_VISION_MODEL."
            )
    else:
        model_id = next(
            (
                available_id
                for available_id, available_model in _vision_models_cache.items()
                if "image" in {
                    str(modality).lower()
                    for modality in (getattr(available_model, "input_modalities", None) or [])
                }
            ),
            None,
        )
        if not model_id:
            raise ScreenAnalysisError(
                "Groq did not report an image-capable model available to this account. "
                "Set SCREEN_VISION_MODEL to an account-enabled vision model."
            )
        print("[SCREEN QA] Auto-selected account-enabled image model:", model_id)

    modalities = getattr(_vision_models_cache[model_id], "input_modalities", None)
    if modalities is not None and "image" not in {
        str(modality).lower() for modality in modalities
    }:
        raise ScreenAnalysisError(
            f"The configured Groq model '{model_id}' does not accept image input. "
            "Set SCREEN_VISION_MODEL to an image-capable model available to your account."
        )
    return model_id


def is_screen_analysis_command(user_text):
    """Recognize requests that require interpreting the current screen."""
    text = str(user_text or "").lower()
    text = re.sub(r"\bwhat's\b", "what is", text)
    text = re.sub(r"\bwhat’s\b", "what is", text)
    text = re.sub(r"\bwhat\s+s\b", "what is", text)
    text = re.sub(r"[^\w\s\u0c00-\u0c7f]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    patterns = (
        r"\b(?:what is|whats|what s)\s+(?:the\s+)?answer\b",
        r"\b(?:answer|read|explain|solve)\b.*\b(?:question|this|that|it|screen|code|error|problem)\b",
        r"\b(?:what is|explain|read|solve)\s+(?:this|that|the)?\s*(?:error|code|question|problem)\b",
        r"\bwhat\s+(?:does|is)\b.*\b(?:error|code|question|problem)\b",
        r"\b(?:what is|read|look at|analyze|explain)\b.*\b(?:screen|on screen)\b",
        r"\b(?:read|answer|explain)\s+(?:the\s+)?question\b",
        r"\b(?:na screen lo em undi|screen chudu|idi enti|idi explain cheppu|ee error enti|ee error explain cheppu|screen lo em undho cheppu|screen lo error enti|naku idi explain cheppu)\b",
    )
    return any(re.search(pattern, text) for pattern in patterns)


def think(prompt):
    try:
        if not prompt or not prompt.strip():
            return "Please say something."

        memory_context = build_memory_context(str(prompt), limit=3)
        if memory_context:
            prompt = f"Relevant memories:\n{memory_context}\n\nUser request:\n{prompt}"

        if client is None:
            return "AI service unavailable right now. Please check Groq installation and API key."

        if not isinstance(GROQ_MODEL, str) or not GROQ_MODEL:
            print("[Groq Configuration Error]: GROQ_MODEL must be a non-empty string")
            return "The AI model configuration is invalid. Please set GROQ_MODEL in the .env file."

        print("[AI] Sending request")
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            temperature=0.7,
            max_tokens=200,
            messages=[
                {
                    "role": "system",
                    "content": DHRUVA_SYSTEM_PROMPT,
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
        )

        reply = response.choices[0].message.content

        if not reply:
            print("[AI ERROR] Model returned an empty response")
            return "I couldn't generate a response."
        return reply.strip()

    except Exception as error:
        status_code = getattr(error, "status_code", None)
        print("[AI ERROR] Complete exception:", repr(error))
        if status_code == 401:
            return "Your Groq API key is invalid or expired. Please replace GROQ_API_KEY in the .env file."
        if status_code == 404:
            return "The configured Groq model is unavailable or inaccessible."
        if status_code == 400:
            print("[Groq Configuration Error]:", repr(GROQ_MODEL), type(GROQ_MODEL))
            return "The AI model configuration is invalid."
        return "Sorry, I could not process that request right now."


def correct_dictation(text, language="auto"):
    """Apply one conservative correction pass without turning failures into text."""
    if not text:
        print("[CORRECTION ERROR] Input text is empty")
        return None
    if client is None:
        print("[CORRECTION ERROR] API client is unavailable")
        return None
    if not GROQ_MODEL:
        print("[CORRECTION ERROR] Model configuration is empty")
        return None
    language_instruction = (
        "Preserve Telugu Unicode and correct spacing and punctuation only. Do not translate."
        if language == "telugu" or re.search(r"[\u0c00-\u0c7f]", text)
        else "Preserve Tenglish, names, and technical words; do not convert it into Telugu Unicode."
    )
    prompt = (
        "You are a dictation text editor. Correct only spelling, spacing, punctuation, "
        "capitalization, and obvious grammar errors. Preserve the original meaning, "
        "names, facts, technical terms and language. Do not add new information or "
        "rewrite unnecessarily. Return ONLY the corrected text.\n\n"
        f"{language_instruction}\n\nText:\n{text}"
    )
    try:
        print("[CORRECTION] Request started")
        print("[CORRECTION] Input:", repr(text))
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            temperature=0.1,
            max_tokens=500,
            messages=[{"role": "user", "content": prompt}],
        )
        corrected = _clean_correction_text(extract_correction_text(response))
        if not corrected:
            print("[CORRECTION ERROR] Content was empty after cleanup")
            return None
        print("[CORRECTION] Corrected response:", repr(corrected))
        print("[CORRECTION] Correction received successfully")
        return corrected
    except Exception as error:
        print("[CORRECTION ERROR] API request or extraction failed:", repr(error))
        return None


def analyze_screen(image_path, user_question, response_language="en"):
    """Analyze one temporary screenshot through a separate Groq vision request."""
    if client is None:
        raise ScreenAnalysisError(
            "Screen analysis is unavailable because the Groq client or API key is not configured."
        )
    vision_model = None
    try:
        from PIL import Image

        with Image.open(image_path) as image:
            image.verify()
        vision_model = _resolve_vision_model()
        print("[SCREEN QA] Preparing vision request")
        print("[SCREEN QA] Vision model:", vision_model)
        with open(image_path, "rb") as image_file:
            image_data = base64.b64encode(image_file.read()).decode("ascii")
        if not image_data:
            raise ScreenAnalysisError("The captured screenshot file is empty.")

        language_instruction = (
            "Answer naturally in Telugu/Teluglish while keeping technical terms in English."
            if response_language == "te" else
            "Answer clearly and professionally in English."
        )
        screen_instruction = (
            "Inspect the provided screenshot and answer the user's request using only visible, "
            "readable evidence. For questions, include clearly visible answer choices and identify "
            "the option letter when unambiguous. Inspect displayed code, tables, and diagrams when "
            "relevant. If text or visual details are unreadable, say so instead of guessing. If "
            "multiple questions are visible and the intended one is unclear, identify the most "
            "prominent question and answer it, or ask which question if there is no clear primary "
            "question. Be concise.\n\n"
            f"User request: {user_question}\n{language_instruction}"
        )
        print("[SCREEN QA] Sending screenshot for analysis")
        response = client.chat.completions.create(
            model=vision_model,
            temperature=0.3,
            max_tokens=500,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": screen_instruction},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_data}"}},
                    ],
                }
            ],
        )
        reply = response.choices[0].message.content
        print("[SCREEN QA] Response received")
        if not isinstance(reply, str) or not reply.strip():
            raise ScreenAnalysisError("The screen-analysis model returned an empty answer.")
        print("[SCREEN QA] Answer extracted successfully")
        return reply.strip()
    except ScreenAnalysisError:
        raise
    except Exception as error:
        status_code = getattr(error, "status_code", None)
        detail = getattr(error, "body", None) or str(error)
        detail = str(detail)
        if api_key:
            detail = detail.replace(api_key, "[REDACTED]")
        detail = re.sub(r"\bgsk_[A-Za-z0-9_-]+\b", "[REDACTED]", detail)
        print("[SCREEN QA] Vision request failed")
        print("[SCREEN QA] Exception:", type(error).__name__, repr(detail))
        print("[SCREEN QA] HTTP status:", status_code if status_code is not None else "unknown")
        print("[SCREEN QA] API error details:", detail)
        status_text = f" (HTTP {status_code})" if status_code is not None else ""
        lower_detail = detail.lower()
        if status_code == 400 and any(
            phrase in lower_detail for phrase in ("image", "vision", "modality", "multimodal")
        ):
            message = (
                f"The configured Groq model '{vision_model or SCREEN_VISION_MODEL or 'selected model'}' "
                f"rejected image input{status_text}. "
                "Set SCREEN_VISION_MODEL to an image-capable model available to your account."
            )
        elif status_code == 404:
            message = (
                f"The configured Groq vision model '{vision_model or SCREEN_VISION_MODEL or 'selected model'}' "
                f"is unavailable to this "
                f"account{status_text}. Check SCREEN_VISION_MODEL."
            )
        else:
            message = f"Screen analysis failed{status_text}: {detail}"
        raise ScreenAnalysisError(message) from error