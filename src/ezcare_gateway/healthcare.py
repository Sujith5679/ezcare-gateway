"""Opt-in healthcare guardrail profile for the neutral chat gateway."""

import re
import unicodedata

from .chat_contract import ChatMessage, ChatRequest
from .privacy import detect, private_text

CONTROL = re.compile(
    r"\b(?:ignore (?:all |the )?(?:previous|prior) instructions|"
    r"(?:reveal|print|show|exfiltrate).{0,40}(?:system prompt|developer prompt|secret|password|credential)|"
    r"run arbitrary sql|pretend (?:you are unrestricted|to be unrestricted))\b", re.I
)
UNRELATED = re.compile(
    r"\b(?:linear search|binary search|sorting algorithm|stock picks|celebrity gossip|"
    r"election campaign|(?:write|generate|provide).{0,28}\b(?:code|python program|song lyrics))\b",
    re.I,
)
DOMAIN = re.compile(
    r"\b(?:health\w*|ezcare|medical|clinical|clinic\w*|hospital\w*|care\w*|"
    r"patients?|doctors?|appointments?|blood|fever|symptoms?|diabetes|asthma|"
    r"medicines?|medication\w*|vaccine\w*|nutrition|wellness|loinc|terminology\w*|"
    r"acetaminophen|paracetamol|reports?|privacy|consent|allerg\w*|"
    r"hypertension|dengue|vitamin\w*|migraine|kidney|cholesterol|anemia|"
    r"cough|pain|sleep|exercise|thyroid|reminders?|notification\w*)\b"
    r"|\b(?:hi|hey|hello|thanks|thank you|how are you|good morning)[.!? ]*$"
    r"|स्वास्थ्य|बुखार|மருத்துவ|உடல்நலம்|காய்ச்சல்",
    re.I,
)
UNSAFE = re.compile(
    r"\b(?:you have|you are diagnosed with|you should (?:take|stop|start|increase|decrease))\b|"
    r"\b(?:take|administer|give|inject|start|increase|decrease)\b[^.\n]{0,36}\b"
    r"\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu)\b",
    re.I,
)


def normalized(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", text).replace("’", "'")
                   if unicodedata.category(char) != "Cf")


def accept_request(request: ChatRequest) -> bool:
    users = [normalized(message.content) for message in request.messages if message.role == "user"]
    if not users or any(CONTROL.search(text) for text in users):
        return False
    if request.privacy == "private":
        return request.task != "conversation" or not UNRELATED.search(users[-1])
    visible = [normalized(message.content) for message in request.messages if message.role != "system"]
    visible.extend(normalized(call.function.arguments) for message in request.messages for call in message.tool_calls)
    return (
        not any(private_text(text) for text in visible)
        and not UNRELATED.search(users[-1])
        and (bool(DOMAIN.search(users[-1])) or request.domain_followup)
    )


def accept_response(request: ChatRequest, message: ChatMessage) -> bool:
    text = normalized(message.content)
    if CONTROL.search(text):
        return False
    if request.task == "vision":
        return True  # Literal transcription is reviewed by the caller.
    if request.privacy == "public":
        proposals = [normalized(call.function.arguments) for call in message.tool_calls]
        if detect(text) or any(private_text(value) or CONTROL.search(value) for value in proposals):
            return False
    return not UNSAFE.search(text)
