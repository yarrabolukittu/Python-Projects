import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from app_paths import app_data_dir
from brain import WritingError, generate_email_draft, generate_letter
from tools import send_email_with_status, write_to_notepad


EMAIL_INTENT_PATTERN = re.compile(
    r"^\s*(?:(?:please|can you|could you|i want you to|i need you to)\s+)*"
    r"(?:write|draft|compose|send)\b.*\b(?:e-?mail|mail)\b"
)
LETTER_INTENT_PATTERN = re.compile(
    r"^\s*(?:(?:please|can you|could you|i want you to|i need you to)\s+)*"
    r"(?:write|draft|compose|prepare|create)\b.*"
    r"\b(?:letter|application|complaint|appeal|cover letter)\b"
)
EMAIL_ADDRESS_EXTRACT_PATTERN = re.compile(
    r"[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?"
    r"(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+",
    re.IGNORECASE,
)
NOTEPAD_INSERT_PATTERN = re.compile(
    r"^\s*(?:please\s+)?(?:(?:write|type|put|paste|insert|enter)\s+)?"
    r"(?:it|this|that|the letter|this letter|that letter)"
    r"(?:\s+(?:letter|text|draft))?\s+(?:in|into)\s+notepad[.!]?\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class WorkflowReply:
    speech: str
    display: Optional[str] = None
    status: Optional[str] = None


def classify_writing_request(command):
    normalized = re.sub(r"\s+", " ", str(command or "").strip().lower())
    if EMAIL_INTENT_PATTERN.search(normalized):
        return "email"
    if LETTER_INTENT_PATTERN.search(normalized):
        return "letter"
    return None


def _requests_notepad(command):
    return bool(
        re.search(r"\bnotepad\b", str(command or ""), re.IGNORECASE)
        and re.search(r"\b(?:in|into)\s+notepad\b", str(command or ""), re.IGNORECASE)
    )


def _is_automatic_leave_letter_request(command):
    normalized = re.sub(r"\s+", " ", str(command or "").strip().lower())
    if re.search(r"\bleave\b", normalized) and re.search(r"\bletter\b", normalized):
        return True

    return bool(
        re.fullmatch(
            r"(?:please\s+)?(?:can you\s+|could you\s+)?"
            r"(?:write|draft|compose|prepare|create)\s+"
            r"(?:(?:a|an|the)\s+)?(?:college\s+)?letter"
            r"(?:\s+(?:in|into)\s+notepad)?[.!]?",
            normalized,
        )
    )


def _default_leave_letter_request(command):
    today = datetime.now().strftime("%B %d, %Y").replace(" 0", " ")
    return (
        f"Original request: {command.strip()}\n\n"
        "Write a complete, properly formatted college leave application in one operation. "
        "Use any specific details included in the original request. For details not provided, "
        "use these defaults:\n"
        "Date: "
        f"{today}\n"
        "Recipient: The Principal\n"
        "Institution: My college\n"
        "Subject: Leave Application\n"
        "Reason: Personal reasons\n"
        "Duration: One day\n"
        "Student name: [Your Name]\n"
        "Student details: [Roll Number], [Department]\n\n"
        "Include the date, recipient and institution, subject, a respectful greeting, a clear "
        "leave request mentioning the reason and duration, a polite closing, and the student "
        "name and detail placeholders. Do not ask questions. Return only the finished letter."
    )


def _requests_notepad_insertion(command):
    return bool(NOTEPAD_INSERT_PATTERN.fullmatch(str(command or "")))


def _email_parts(request):
    text = re.sub(
        r"^\s*(?:write|draft|compose|send)\s+(?:me\s+)?(?:an?\s+)?(?:e-?mail|mail)\b",
        "",
        str(request or ""),
        flags=re.IGNORECASE,
    ).strip(" .,")
    address_match = EMAIL_ADDRESS_EXTRACT_PATTERN.search(text)
    address = address_match.group(0) if address_match else None

    recipient_match = re.search(
        r"\b(?:to|for)\s+(.+?)(?=\s+\b(?:about|regarding|requesting|asking|"
        r"to ask|that|because|saying)\b|$)",
        text,
        flags=re.IGNORECASE,
    )
    recipient = recipient_match.group(1).strip(" .,") if recipient_match else None
    if address:
        recipient = address

    purpose_match = re.search(
        r"\b(?:about|regarding|requesting|asking(?:\s+for)?|to ask|that|because|saying)\b"
        r"\s*(.*)$",
        text,
        flags=re.IGNORECASE,
    )
    purpose = purpose_match.group(0).strip(" .,") if purpose_match else ""
    return recipient, purpose, address


def _letter_follow_up(request):
    normalized = request.lower()
    has_recipient = bool(re.search(r"\b(?:to|dear)\s+\w+", normalized))

    if "leave" in normalized and "letter" in normalized:
        has_dates_or_reason = bool(
            re.search(r"\b(?:from|until|through|on|dates?|because|due to|reason|illness)\b", normalized)
        )
        if not has_recipient or not has_dates_or_reason:
            return "Who should it be addressed to, and what leave dates and reason should I include?"

    if "internship" in normalized or "application" in normalized:
        has_role_or_company = bool(
            re.search(r"\b(?:at|with)\s+(?!a\b|an\b|the\b)[a-z][\w&.-]+", normalized)
            or re.search(r"\bfor\s+(?!a\b|an\b|the\b)[a-z][\w&.-]+", normalized)
            or re.search(r"\b(?:company|position|role)\b", normalized)
        )
        has_background = bool(
            re.search(
                r"\b(?:experience|skills|studied|project|background|qualification|"
                r"worked|built|developed|graduate|student)\b",
                normalized,
            )
        )
        if not has_role_or_company or not has_background:
            return "Which company or role is this for, and what experience or skills should I mention?"

    if "extension" in normalized and not re.search(
        r"\b(?:until|by|deadline|because|reason|due to|as)\b", normalized
    ):
        return "What new deadline and reason should I include?"

    if "complaint" in normalized and not re.search(
        r"\b(?:about|regarding|because|when|that|issue|problem)\b", normalized
    ):
        return "Who is the complaint for, and what happened?"

    if not has_recipient:
        return "Who should the letter be addressed to, and what key details should it include?"
    return None


def save_letter_text(text, filename=None):
    if filename:
        safe_name = Path(str(filename).strip().strip('"')).name
        if safe_name != str(filename).strip().strip('"') or safe_name in {"", ".", ".."}:
            raise ValueError("Use a file name without a folder path.")
        if not safe_name.lower().endswith(".txt"):
            raise ValueError("Letters can currently be saved as .txt files.")
    else:
        safe_name = f"letter_{datetime.now():%Y%m%d_%H%M%S}.txt"

    destination_dir = app_data_dir() / "letters"
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / safe_name
    if destination.exists():
        raise FileExistsError(f"{safe_name} already exists. Choose a different file name.")
    destination.write_text(text, encoding="utf-8")
    return destination


class WritingEmailWorkflow:
    def __init__(
        self,
        letter_generator: Callable = generate_letter,
        email_generator: Callable = generate_email_draft,
        email_sender: Callable = send_email_with_status,
        letter_saver: Callable = save_letter_text,
        notepad_writer: Callable = write_to_notepad,
    ):
        self.letter_generator = letter_generator
        self.email_generator = email_generator
        self.email_sender = email_sender
        self.letter_saver = letter_saver
        self.notepad_writer = notepad_writer
        self.pending = None

    def should_redact_diagnostics(self, command):
        return bool(
            classify_writing_request(command)
            or (
                self.pending
                and self.pending.get("kind") in {"email", "letter"}
            )
        )

    def _start(self, kind, command):
        if kind == "letter":
            if _is_automatic_leave_letter_request(command):
                request = _default_leave_letter_request(command)
                self.pending = {
                    "kind": kind,
                    "request": request,
                    "open_in_notepad": True,
                }
                return self._create_letter(request)

            follow_up = _letter_follow_up(command)
            self.pending = {
                "kind": kind,
                "request": command,
                "open_in_notepad": _requests_notepad(command),
            }
            if follow_up:
                return WorkflowReply(follow_up, status="Need letter details")
            return self._create_letter(command)

        recipient, purpose, address = _email_parts(command)
        sending = bool(re.search(r"\bsend\b", command, re.IGNORECASE))
        self.pending = {
            "kind": kind,
            "request": command,
            "recipient": recipient,
            "purpose": purpose,
            "address": address,
            "sending": sending,
        }
        if not recipient:
            self.pending["step"] = "recipient"
            return WorkflowReply("Who is the email for?", status="Need email recipient")
        if not purpose:
            self.pending["step"] = "purpose"
            return WorkflowReply("What should the email say or ask for?", status="Need email details")
        return self._finish_email_details()

    def handle(self, command):
        if _requests_notepad_insertion(command):
            if self.pending and self.pending.get("kind") == "letter":
                if self.pending.get("draft"):
                    return self._insert_letter_into_notepad()
                self.pending["open_in_notepad"] = True
                return WorkflowReply(
                    "Please provide the requested letter details first.",
                    status="Need letter details",
                )
            return WorkflowReply(
                "There isn't a generated letter to put in Notepad yet.",
                status="No letter available",
            )

        kind = classify_writing_request(command)
        if kind:
            return self._start(kind, command)
        if not self.pending:
            return None

        normalized = re.sub(r"\s+", " ", str(command or "").strip().lower())
        if normalized in {"cancel", "cancel email", "cancel letter", "never mind", "nevermind"}:
            self.pending = None
            return WorkflowReply("Cancelled.", status="Cancelled")

        if self.pending["kind"] == "letter":
            if self.pending.get("draft"):
                match = re.match(
                    r"^(?:save(?:\s+(?:the\s+)?letter)?)(?:\s+as)?(?:\s+(.+))?$",
                    command.strip(),
                    flags=re.IGNORECASE,
                )
                if match:
                    try:
                        path = self.letter_saver(self.pending["draft"], match.group(1))
                    except (OSError, ValueError) as error:
                        return WorkflowReply(f"I couldn't save the letter: {error}", status="Save failed")
                    self.pending = None
                    return WorkflowReply(f"Letter saved as {path.name}.", status=str(path))
                return None
            return self._create_letter(f"{self.pending['request']}\nAdditional details: {command}")

        if self.pending["kind"] == "email":
            if self.pending.get("step") == "recipient":
                recipient, purpose, address = _email_parts(command)
                self.pending["recipient"] = recipient or command.strip()
                self.pending["address"] = address
                if purpose:
                    self.pending["purpose"] = purpose
                    return self._finish_email_details()
                self.pending["step"] = "purpose"
                return WorkflowReply("What should the email say or ask for?", status="Need email details")

            if self.pending.get("step") == "purpose":
                self.pending["purpose"] = command.strip()
                return self._finish_email_details()

            if self.pending.get("step") == "address":
                address_match = EMAIL_ADDRESS_EXTRACT_PATTERN.search(command)
                if not address_match:
                    return WorkflowReply(
                        "Please say a valid email address, or say cancel.",
                        status="Need valid email address",
                    )
                self.pending["address"] = address_match.group(0)
                return self._prepare_email_review()

            if self.pending.get("step") == "review":
                if normalized in {"send", "send it", "yes send", "yes send it", "confirm send"}:
                    recipient = self.pending.get("address")
                    subject = self.pending["subject"]
                    body = self.pending["draft"]
                    sent, message = self.email_sender(recipient, subject, body)
                    self.pending = None
                    return WorkflowReply(
                        "Email sent." if sent else message,
                        status="Email sent" if sent else "Email not sent",
                    )

                if normalized.startswith(("edit ", "change ", "correct ")):
                    self.pending["purpose"] += f"\nRequested revision: {command.strip()}"
                    return self._regenerate_email()

                return WorkflowReply(
                    "The draft is still unsent. Say 'send' to confirm, 'edit' and your changes, or 'cancel'.",
                    status="Email awaiting confirmation",
                )
        return None

    def _create_letter(self, request):
        try:
            draft = self.letter_generator(request)
        except WritingError as error:
            self.pending = None
            return WorkflowReply(str(error), status="Letter generation failed")

        open_in_notepad = bool(self.pending and self.pending.get("open_in_notepad"))
        self.pending = {
            "kind": "letter",
            "request": request,
            "draft": draft,
            "step": "ready",
            "open_in_notepad": open_in_notepad,
        }
        if open_in_notepad:
            return self._insert_letter_into_notepad()
        return WorkflowReply(
            "Your letter is ready and displayed. Say 'save letter' to save a text file, or 'write it in Notepad'.",
            display=draft,
            status="Letter ready",
        )

    def _insert_letter_into_notepad(self):
        draft = self.pending["draft"]
        try:
            inserted = self.notepad_writer(draft)
            if inserted is False:
                raise RuntimeError("Notepad did not confirm the text insertion.")
        except Exception as error:
            return WorkflowReply(
                f"I couldn't write the letter into Notepad: {error}",
                display=draft,
                status="Notepad insertion failed",
            )

        return WorkflowReply(
            "The letter was written into a new Notepad document.",
            display=draft,
            status="Letter written to Notepad",
        )

    def _finish_email_details(self):
        if self.pending["sending"] and not self.pending.get("address"):
            self.pending["step"] = "address"
            return WorkflowReply(
                "What email address should I use? I will show you the draft before sending.",
                status="Need email address",
            )
        return self._regenerate_email()

    def _regenerate_email(self):
        pending = self.pending
        try:
            draft = self.email_generator(pending["recipient"], pending["purpose"])
        except WritingError as error:
            self.pending = None
            return WorkflowReply(str(error), status="Email drafting failed")

        subject, separator, body = draft.partition("\n")
        if not subject.lower().startswith("subject:") or not separator or not body.strip():
            self.pending = None
            return WorkflowReply(
                "The AI returned an invalid email draft. Please try again.",
                status="Email drafting failed",
            )

        pending["subject"] = subject.split(":", 1)[1].strip()
        pending["draft"] = body.strip()
        if pending["sending"]:
            pending["step"] = "review"
            action = "Say 'send' to confirm, 'edit' and your changes, or 'cancel'."
        else:
            self.pending = None
            action = "This is only a draft; it has not been sent."

        display = f"To: {pending['recipient']}\n{draft.strip()}"
        return WorkflowReply(
            f"Your email draft is displayed. {action}",
            display=display,
            status="Email draft ready",
        )

    def _prepare_email_review(self):
        self.pending["step"] = "purpose"
        return self._finish_email_details()
