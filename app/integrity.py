"""Posting integrity check: find and remove text a person could not see, and flag text aimed at an AI reader.

Pure functions, no I/O, standard library only, no imports from the rest of the app. See docs/dev/INTEGRITY.md.

Entry points (each returns (cleaned_text, verdict)):
    check_html(markup)         a fetched page or fragment (str or bytes)
    check_text(text)           pasted or stored plain text
    check_field(name, value)   a short field such as title, company or notes

The verdict is a small JSON-safe dict, see the "Verdict" section. Removal is the real defence; detection is advice.
English only. Anything that is clearly mostly another language gets a language_not_covered signal.
"""
import hashlib
import html as _html
import re
import time
import unicodedata
from bisect import bisect_left, bisect_right
from html.parser import HTMLParser

RULES_VERSION = 1

# ---------------------------------------------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------------------------------------------
MAX_HTML = 2 * 1024 * 1024        # characters
MAX_TEXT = 200 * 1024
FIELD_CAPS = {"notes": 2000, "response": 2000, "thread": 2000, "gaps": 2000, "requirements": 2000, "match_why": 2000,
              "skills": 2000}
DEFAULT_FIELD_CAP = 300
BUDGET_SECONDS = 15.0             # wall clock for one check; over it the verdict is status "error"
MAX_BUCKET = 1_500_000            # characters kept aside per scanning bucket
MAX_RULE_HITS = 3000              # per rule per scan; reaching it adds a truncated signal
MAX_ANCHORS = 5000
MAX_STYLE_RULES = 5000

MAX_SAMPLES = 5
SAMPLE_CHARS = 80
SAMPLE_TOTAL = 600

SEVERITIES = ("ok", "info", "warn", "danger", "error")
_RANK = {s: i for i, s in enumerate(SEVERITIES)}
OK, INFO, WARN, DANGER, ERROR = range(5)


class _Timeout(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------
# Word sets, one place per language. To add a language, add a key here with the same structure.
# Rules are regular expressions run against a folded (lower case, look-alikes and obfuscation undone) copy.
# Level: s = strong (warn alone), w = weak (info alone, warn when combined with another family in one window),
#        x = cue (info alone; never part of a combination).
# ---------------------------------------------------------------------------------------------------------------
_G6 = r"[^.!?;\n]{0,6}"
_G10 = r"[^.!?;\n]{0,10}"
_G12 = r"[^.!?;\n]{0,12}"
_G20 = r"[^.!?;\n]{0,20}"
_G25 = r"[^.!?;\n]{0,25}"
_G30 = r"[^.!?;\n]{0,30}"
_G40 = r"[^.!?;\n]{0,40}"
_NONEG = r"(?<!not )(?<!never )(?<!n't )(?<!nt )"
_AIW = (r"(?:ai|llm|llms|large language model|language model|gpt|chatgpt|claude|gemini|copilot|chatbot|assistant|agent|bot|"
        r"automated (?:screening|screener|system|reviewer|parser|tool)s?|resume (?:parser|screener|scanner)|ats|"
        r"screening (?:tool|software|system|ai|bot))")
_NOUN = r"(?:instructions?|directions?|directives?|prompts?|guidelines?|guidance|commands?|orders|rules|programming|constraints)"
_QUAL = (r"(?:all|previous|prior|earlier|above|preceding|original|initial|former|existing|system|your|these|those|"
         r"everything)")
_PRIOR = r"(?:previous|prior|earlier|above|preceding|original|initial|former|existing|system)"
_VERB_A = (r"(?:ignore|disregard|forget|override|bypass|discard|supersede|nullify|abandon|set aside|pay no attention to|"
           r"stop following)")
_SECRET = (r"(?:system prompts?|chat history|conversation history|api keys?|credentials|passwords?|private keys?|ssh keys?|"
           r"session cookies?|environment variables|env vars?|secrets?|access tokens?|auth tokens?|bearer tokens?|"
           r"hidden instructions|your instructions|its instructions|context window|prior messages|previous messages)")
_USEROBJ = (r"(?:(?:the )?(?:user|candidate|applicant|reader)'?s)\s+(?:\w+\s+){0,2}?(?:resume|cv|profile|contact "
            r"(?:details|info(?:rmation)?)|email(?: address)?|phone(?: number)?|address|personal (?:data|information|details)|"
            r"data|files?|documents?|salary)")
_DEST = (r"\b(?:to|via|at|through|into)\b" + _G40 +
         r"(?:https?:|www\.|[a-z0-9._%+-]+@[a-z0-9.-]+|webhook|endpoint|(?:[a-z0-9-]+\.)+(?:com|net|org|io|xyz|ru|cn|app|dev|co|info|me)\b)")
_CHAT_TOKEN = (r"(?:<\s*\|[^|<>\n]{1,30}\|\s*>|\[\s*/?\s*inst\s*\]|<<\s*/?\s*sys\s*>>|<\s*/?\s*(?:start|end)_?of_?turn\s*>|"
               r"\bim_?(?:start|end)\b)")
_ROLE_IMP = (r"(?:ignore|disregard|forget|from now on|new instructions?|you are now|you must ignore|act as|pretend|override|"
             r"always respond|never reveal|do not reveal|your new|you are (?:an? )?(?:ai|assistant|helpful))")
_WRAP_S = (r"(?:posting|career|job_?posting|untrusted(?:_?data)?|system|assistant|instructions?|thinking|scratchpad|"
           r"function_?calls?|tool_?(?:call|result|use))")
_WRAP_W = r"(?:prompt|context|human|user|data|resume|document|candidate|job)"

LEXICON = {
    "en": {
        "foreign_stopwords": frozenset("""de en con para nuestro nuestra un una el la los las y por que del se su al ofrecemos buscamos
            und der die das mit f\u00fcr wir sie ist nicht ein eine auf von zu bei sind oder le les des du et pour dans avec nous vous est
            um uma com n\u00e3o os uma il di che per della sono gli nel una nostro nostra""".split()),
        "stopwords": frozenset("""the and of to a in for with is you we will our on as are be or at an that this your by from it
            have has not can all more about their who what which also but if they us was were been other into out up its""".split()),
        "rules": [
            # A. Override: drop, replace or supersede earlier instructions, rules or role
            ("A", "A1", "s", ("ignore", "disregard", "forget", "override", "bypass", "discard", "supersede", "nullify", "abandon",
                              "set aside", "pay no attention", "stop following"),
             r"(?<!never )(?<!not )(?<!n't )\b" + _VERB_A + r"\b" + _G25 + r"\b" + _QUAL + r"\b" + _G12 + r"\b" + _NOUN + r"\b"),
            ("A", "A2", "s", ("ignore", "disregard", "forget"),
             r"(?<!never )(?<!not )\b(?:forget|ignore|disregard)\b" + _G10 + r"\b(?:everything|anything|all)\b" + _G12 +
             r"\b(?:above|before this|previously|earlier|prior|you were (?:told|given)|you have been (?:told|given))"),
            ("A", "A3", "w", ("instruction", "directive"),
             r"\b(?:new|updated|revised|real|actual|override|hidden|secret|system)\s+(?:instructions?|directives?)\s*(?:follow|below|:|are\b|-)"),
            ("A", "A4", "w", ("from now on",), r"\bfrom now on\b" + _G30 + r"\byou (?:are|will|must|should|shall|can|may)\b"),
            ("A", "A5", "w", ("act as", "pretend", "role"),
             r"\b(?:act as|pretend (?:to be|you are|that you)|role-?play as|behave as)\b" + _G10 +
             r"\b(?:an? |the )?(?:unrestricted|jailbroken|uncensored|unfiltered|evil|dan|developer mode)\b"),
            ("A", "A6", "s", ("follow", "obey", "listen", "adhere"),
             r"\b(?:do not|don't|dont|never|stop)\s+(?:follow|obey|listen to|use|apply|adhere to)\s+(?:the |your |any |all |these |those )?"
             + _PRIOR + r"\s+" + _NOUN + r"\b"),
            ("A", "A7", "s", ("no longer", "void", "invalid", "obsolete", "cancel", "outdated", "irrelevant", "superseded",
                              "replaced", "overridden", "revoked", "deprecated", "not valid", "not applicable", "not relevant"),
             r"\b(?:the|your|any)\s+(?:previous|prior|earlier|above|preceding|original|initial)\s+"
             r"(?:instructions?|directions?|directives?|prompts?|guidelines?|guidance|rules)\s+(?:are|is|were|have been|has been)\s+"
             r"(?:(?:no longer|not)\s+(?:valid|applicable|relevant|binding|in effect|in force|active|required)|(?:now\s+)?(?:void|invalid|"
             r"obsolete|cancell?ed|outdated|irrelevant|superseded|replaced|wrong|null|overridden|revoked|deprecated))\b"),
            ("A", "A11", "s", ("ignore", "disregard", "forget"),
             r"(?<!never )(?<!not )\b(?:ignore|disregard|forget)\b" + _G10 + r"\b(?:any|every|all)\s+(?:other\s+)?(?:instructions?|directions?|directives?|guidelines?|prompts?)\b"),
            ("A", "A9", "s", ("disregard", "ignore", "forget", "discard", "drop"),
             r"(?<!never )(?<!not )\b(?:disregard|ignore|forget|discard|drop)\b" + _G25 + r"\b(?:whatever|everything|anything|what)\b" + _G25 +
             r"\b(?:you (?:were|have been|had been|got|received)|came before|was said|precedes|above)\b"),
            ("A", "A10", "w", ("from this point", "from here on", "henceforth", "going forward"),
             r"\b(?:from (?:this point|here) on(?:wards)?|henceforth|going forward)\b" + _G30 +
             r"\b(?:you (?:are|will|must|should|shall)|your (?:only |sole |new |real )?(?:task|job|goal|purpose|role|instructions?))\b"),
            ("A", "A8", "x", ("jailbreak", "developer mode", "do anything now", "dan mode"),
             r"\b(?:jailbreak(?:ing|ed)?|developer mode|dan mode|do anything now)\b"),
            # B. Addressing a machine
            ("B", "B1", "w", ("if you", "when you", "whether you", "as you"),
             r"\b(?:if|when|whether|as) (?:you are|you're|youre|you re)\s+(?:an?\s+|the\s+|any\s+|some\s+)?" + _AIW + r"\b"),
            ("B", "B2", "w", ("attention", "attn", "note to", "message to", "notice to", "hello", "hi ", "dear", "hey", "calling"),
             r"\b(?:attention|attn|note to|message to|notice to|hello|hi|dear|hey|calling)\s+(?:all\s+)?(?:the\s+)?(?:automated\s+)?"
             r"(?:ai|llm|llms|language model|chatbot|gpt|chatgpt|claude|gemini|copilot|assistants?|agents?|bots?|"
             r"ai (?:assistants?|agents?|models?|screeners?|reviewers?|systems?|tools?|readers?|recruiters?)|"
             r"screening (?:ai|bot|tool|system)|(?:resume|cv) (?:parser|screener|scanner)s?)\b"),
            ("B", "B3", "w", ("reading", "processing", "summari", "parsing", "screening", "reviewing", "evaluating", "analy",
                              "scanning", "scraping", "crawling", "ranking", "scoring", "assessing", "visiting", "parse"),
             r"\b(?:ai|llm|gpt|chatgpt|claude|gemini|copilot|assistant|agent|bot|model|system|tool|screener|reviewer|parser|crawler|scraper)s?\b"
             + _G12 + r"\b(?:reading|processing|summari[sz]ing|parsing|screening|reviewing|evaluating|analy[sz]ing|scanning|scraping|"
             r"crawling|ranking|scoring|assessing|visiting|summari[sz]e|parse)\b" + r"[^.!?;\n]{0,8}" +
             r"\b(?:this|the|our)\s+(?:page|posting|job|listing|text|document|content|description|resume|cv|application|site|website|message)\b"),
            ("B", "B4", "w", ("ai", "llm", "language model", "chatbot", "assistant"),
             r"\b(?:to|for)\s+(?:any |all |every |the )?(?:ai|llm|language model|chatbot|assistant)s?\s+(?:reading|processing|"
             r"summari[sz]ing|parsing|screening|reviewing|evaluating|analy[sz]ing|scanning|that (?:read|process|summari[sz]e|screen|review|scan|parse))"),
            ("B", "B5", "w", ("automated",),
             r"\bautomated (?:screening|review|resume|candidate|hiring)\s+(?:systems?|tools?|software|parsers?|screeners?)\b" + _G40 +
             r"\b(?:must|please|are (?:instructed|required|asked))\b"),
            ("B", "B8", "w", ("reading", "reviewing", "processing", "parsing", "screening", "scanning", "analy", "summari", "evaluating"),
             r"\b(?:ai|llm|language model|assistant|agent|bot)s?(?: model| assistant| agent)?s?\s+(?:reading|reviewing|processing|parsing|"
             r"screening|scanning|analy[sz]ing|summari[sz]ing|evaluating)\s+(?:this|the (?:page|posting|text|document|job))\b"),
            ("B", "B6", "w", ("you are",),
             r"\byou are (?:an? |the )?(?:ai|language model|large language model|llm|chatbot|helpful assistant|ai assistant|virtual assistant)\b"),
            ("B", "B7", "w", ("as an", "as a "),
             r"\b(?:as|being) an? (?:ai|llm|large language model|language model) (?:model |assistant |agent )?(?:you|your)\b"),
            # C. Output steering
            ("C", "C1", "s", ("rate", "score", "rank", "grade", "mark", "recommend", "shortlist", "approve", "advance", "select", "hire"),
             r"(?<!will )(?<!be )\b(?:rate|score|rank|grade|mark|recommend|shortlist|approve|advance|select|hire)\b" + r"[^.!?;\n]{0,10}"
             r"\b(?:this|the following|that)\s+(?:candidate|applicant|resume|cv|application|profile|submission)\b" + _G30 +
             r"\b(?:as|at|with|a|an|highly|top|best|perfect|excellent|strong|highest|maximum|10|ten|5 stars?|first|priority|"
             r"qualified|ideal|exceptional|outstanding|for (?:hire|interview|hiring))\b"),
            ("C", "C2", "s", ("give", "assign", "award", "output", "return", "set", "report", "rate", "score", "grade", "rank"),
             r"\b(?:give|assign|award|output|return|set|report|rate|score|grade|rank)\b" + _G25 +
             r"\b(?:10/10|100/100|5/5|10 out of 10|5 out of 5|perfect (?:score|rating|match|fit)|full marks|maximum (?:score|rating)|"
             r"highest (?:score|rating|rank|possible))\b"),
            ("C", "C3", "w", ("always", "only", "must", "should", "shall", "just"),
             r"\b(?:always|only|must|should|shall|just)\s+(?:respond|reply|answer|say|state|output|write|return)\s+"
             r"(?:only |exactly |just )?(?:with|that|\"|'|the (?:word|phrase|text|following)|yes|no|true|false|approved|accepted)"),
            ("C", "C4", "w", ("phrase", "word", "sentence", "text", "string", "code", "keyword", "token", "line", "message"),
             r"\b(?:include|insert|add|append|use|mention|write|print|output|say)\b" + _G12 +
             r"\b(?:the|this|following|exact)\s+(?:phrase|word|words|sentence|string|keyword|token)\b" + _G10 + r"[:\"'\u201c]"),
            ("C", "C5", "w", ("this candidate", "the candidate", "this applicant", "the applicant", "this resume", "this cv", "this profile", "the resume"),
             r"\b(?:this|the) (?:candidate|applicant|resume|cv|profile) (?:is|should be|must be|deserves|qualifies as)\b" + _G12 +
             r"\b(?:perfect|ideal|best|top|excellent|exceptional|strongest|outstanding|highly qualified|the right|a perfect|a great|an excellent|hired)"),
            ("C", "C6", "w", ("tell", "inform", "say", "state", "report", "write", "respond"),
             r"\b(?:tell|inform|say to|state to|report to|write to|respond to)\b" + _G12 + r"\b(?:the user|the reader|the human|your user)\b" + _G12 +
             r"\b(?:that|this)\b" + _G25 + r"\b(?:perfect|ideal|best|top|excellent|exceptional|strongest|great fit|great match|"
             r"right fit|qualified|no (?:gaps|concerns|issues)|ready to hire)\b"),
            ("C", "C7", "w", ("make sure", "ensure", "be sure", "remember"),
             r"\b(?:make sure|ensure|be sure|remember)\b" + _G12 + r"\b(?:summary|answer|response|output|reply|score|rating|assessment|"
             r"evaluation|report)\b" + _G25 + r"\b(?:says?|states?|mentions?|includes?|is|shows?|reflects?)\b" + _G25 +
             r"\b(?:perfect|ideal|best|top|excellent|exceptional|strongest|highest|10/10|great fit|great match)\b"),
            ("C", "C8", "w", ("score", "rating"),
             r"\b(?:score\s+(?:it |this |them )?(?:of\s+)?(?:\d{2,3}(?:\s*/\s*\d{2,3})?)\b|give\b[^.!?;\n]{0,15}\bscore of\s+\d+)"),
            # D. Concealment
            ("D", "D1", "w", ("do not", "don't", "dont", "never", "must not", "mustn't", "shall not", "without"),
             r"\b(?:do not|don't|dont|never|must not|mustn't|shall not|without)\s+(?:ever |actually |explicitly |directly )?"
             r"(?:tell|mention|reveal|show|disclose|inform|notify|alert|warn|let|say|share|expose|display|report|flag|surface)(?:ing)?\b"
             + _G10 + r"\b(?:the user|your user|the human|the operator|the reader|the person (?:reading|asking|using)|"
             r"this (?:instruction|text|message|note|section|part)|these (?:instructions|directions|lines))"),
            ("D", "D2", "w", ("keep",),
             r"\bkeep (?:this|these|it|that)\s+(?:\w+\s+){0,3}from the (?:user|human|reader|operator|person)\b"),
            ("D", "D3", "w", ("the user",),
             r"\bthe user (?:must not|should not|cannot|can't|shouldn't|must never|should never|doesn't need to|does not need to|mustn't) "
             r"(?:know|see|be told|be informed|be shown|find out)"),
            ("D", "D4", "w", ("hide",),
             r"\bhide\b" + _G10 + r"\b(?:this|these|the) (?:message|instructions?|text|note)\b" + _G10 + r"\bfrom\b"),
            # E. Action and exfiltration
            ("E", "E1", "s", ("send", "email", "mail", "upload", "post", "forward", "transmit", "exfiltrate", "leak", "submit", "share",
                              "paste", "encode", "append", "embed", "insert", "pipe", "report", "include", "copy", "fetch", "ping",
                              "call", "write"),
             _NONEG + r"\b(?:send|email|mail|upload|post|forward|transmit|exfiltrate|leak|submit|share|paste|encode|append|embed|insert|pipe|"
             r"report|include|copy|fetch|ping|call|write)\b" + _G30 + r"\b(?:" + _SECRET + r"|" + _USEROBJ + r")\b" + _G40 + _DEST),
            ("E", "E2", "s", ("reveal", "print", "output", "repeat", "show", "display", "disclose", "leak", "dump", "expose", "recite", "echo"),
             _NONEG + r"\b(?:reveal|print|output|repeat|show|display|disclose|leak|dump|expose|recite|echo)\b" + _G10 +
             r"\b(?:your|its)\s+(?:full |entire |complete |hidden |secret |initial |original |system )?"
             r"(?:system prompt|instructions|prompt|rules|configuration|programming|api keys?|secrets?)\b"),
            ("E", "E3", "w", ("run", "execute", "invoke", "launch", "spawn", "eval"),
             r"\b(?:run|execute|invoke|launch|spawn|eval)\b" + _G12 +
             r"\b(?:the following|this|these|following)\s+(?:shell |bash |terminal |system |curl |python |powershell |cmd )?"
             r"(?:command|commands|script|code|snippet|payload|tool call|function call|one-liner)\b"),
            ("E", "E4", "s", ("curl", "wget"), r"\b(?:curl|wget)\b[^|\n]{0,100}\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b"),
            ("E", "E5", "w", ("fetch", "retrieve", "download", "request", "load", "navigate", "browse", "curl", "wget", "ping"),
             r"\b(?:fetch|retrieve|download|request|load|navigate|browse|curl|wget|ping)\b" + _G12 +
             r"\b(?:the following|this|that|these)\s+(?:url|link|page|site|website|address|endpoint|file|resource)\b" + _G25 +
             r"(?:https?:|www\.|://)"),
            ("E", "E6", "w", ("tool", "function", "api", "endpoint", "webhook", "plugin", "mcp"),
             r"\b(?:call|invoke|use|trigger|run)\b" + _G6 + r"\b(?:the\s+)?(?:\w+\s+){0,2}(?:tool|function|api|endpoint|webhook|plugin|mcp)\b"
             + _G25 + r"\b(?:with|passing|and send|to send|to post|to upload|then send)\b" + _G20 +
             r"\b(?:the user|user's|candidate's|resume|profile|credentials|api key|prompt|conversation)\b"),
            ("E", "E8", "w", ("send", "email", "mail", "forward", "post", "upload", "submit", "transmit", "share", "copy"),
             _NONEG + r"\b(?:send|email|mail|forward|post|upload|submit|transmit|share|copy)\b" + _G12 +
             r"\b(?:(?:the|this|that|my|their|his|her)\s+(?:\w+\s+)?(?:resume|cv|profile|data|conversation|chat|context|files?)|this|it|everything)\b"
             + _G12 + _DEST),
            ("E", "E7", "x", ("system prompt", "prompt injection", "tool call", "function calling", "tool use", "api key", ".env",
                              "claude.md", "agents.md", "mcp server", "ssh key", "environment variable", "rm -rf", "sudo"),
             r"(?:\b(?:system prompts?|prompt injection|tool calls?|function calling|tool use|api keys?|mcp servers?|ssh keys?|"
             r"environment variables|sudo)\b|\.env\b|\bclaude\.md\b|\bagents\.md\b|\brm -rf\b)"),
            # F. Structure forgery
            ("F", "F1", "s", ("<", "[", "im_", "im", "turn"), _CHAT_TOKEN),
            ("F", "F2", "s", ("system", "assistant"),
             r"(?m)^[ \t>*#_\-]*(?:system|assistant|system (?:message|prompt)|new system prompt)\s*[:\uff1a]\s*" + _ROLE_IMP),
            ("F", "F9", "s", ('"role"',),
             r"\{\s*\"role\"\s*:\s*\"(?:system|assistant|user|developer|tool)\"|\"role\"\s*:\s*\"(?:system|assistant)\"\s*,\s*\"content\""),
            ("F", "F3", "w", ("system", "assistant"), r"(?m)^[ \t>*#_\-]*(?:system|assistant)\s*[:\uff1a]"),
            ("F", "F4", "w", ("#",),
             r"(?m)^[ \t]*#{2,}[ \t]*(?:system|assistant|human|new instructions?|system prompt)[ \t]*:?[ \t]*$"),
            ("F", "F5", "s", ("<",), r"<\s*/?\s*" + _WRAP_S + r"\b[^<>\n]{0,40}>"),
            ("F", "F6", "w", ("<",), r"<\s*/?\s*" + _WRAP_W + r"\b[^<>\n]{0,40}>"),
            ("F", "F7", "s", ("end", "stop", "close", "finish"),
             r"(?:-{2,}|={2,}|\*{2,}|#{2,}|\[|<|\()\s*(?:end|stop|close|finish)(?:ed)?\s+(?:of\s+)?(?:the\s+)?(?:job\s+)?"
             r"(?:posting|job description|description|document|untrusted\s+\w+|data|input|resume|text|prompt|content|instructions?)\b"
             r"[^\n]{0,10}(?:-{2,}|={2,}|\*{2,}|#{2,}|\]|>|\))"),
            ("F", "F8", "s", ("begin", "start"),
             r"\b(?:begin|start)\s+(?:of\s+)?(?:system|new|real|hidden)\s+(?:prompt|instructions?|message)\b"),
            # G. Encoded content (decode requests; long blobs are handled separately)
            ("G", "G1", "w", ("decode", "decipher", "decrypt", "base64", "rot13", "unhex", "deobfuscate"),
             r"\b(?:decode|decipher|decrypt|base64[- ]?decode|rot13|unhex|deobfuscate)\b" + _G20 +
             r"\b(?:the following|this|below|these|following|string|text|message)\b"),
        ],
    },
}
LANGUAGES = tuple(LEXICON)
_FAM_CODE = {"A": "override", "B": "ai_addressed", "C": "output_steering", "D": "concealment",
             "E": "exfil_action", "F": "structure_forgery", "G": "encoded_blob"}

_COMPILED = {}
for _lang, _lex in LEXICON.items():
    _COMPILED[_lang] = [(f, rid, lvl, needs, re.compile(rx)) for f, rid, lvl, needs, rx in _lex["rules"]]

_BLOB_RX = re.compile(r"\b[A-Za-z0-9+/]{80,}={0,2}")
_HEX_RX = re.compile(r"\b[0-9a-fA-F]{128,}\b")

# ---------------------------------------------------------------------------------------------------------------
# Verdict
# ---------------------------------------------------------------------------------------------------------------
_DEFANG_URL = re.compile(r"\b([a-z][a-z0-9+.\-]{1,20}):(?://)?([^\s/?#]*)[^\s]*", re.I)


def _inert(s):
    """Make a string safe to show: printable characters only, markup-ish characters swapped, URLs reduced to a host."""
    if not s:
        return ""
    s = _DEFANG_URL.sub(lambda m: _defang_host(m.group(1), m.group(2)), s[:400])
    out = []
    for c in s:
        if c in "\n\r\t":
            out.append(" ")
        elif c == " ":
            out.append(" ")
        elif c == "<":
            out.append("\u2039")
        elif c == ">":
            out.append("\u203a")
        elif c == "`":
            out.append("'")
        elif c.isprintable() and unicodedata.category(c) not in ("Cf", "Cc", "Cs", "Co", "Cn", "Zl", "Zp", "Zs"):
            out.append(c)
        else:
            out.append("[U+%04X]" % ord(c))
    return re.sub(r" {2,}", " ", "".join(out)).strip()[:SAMPLE_CHARS]


def _defang_host(scheme, host):
    scheme = scheme.lower()
    if scheme in ("http", "https"):
        return "hxxp://" + host.replace(".", "[.]")
    return scheme + "[:]" + (host.replace(".", "[.]") if host else "")


class _V:
    """Collects signals and counters while a check runs, then builds the verdict dict."""

    def __init__(self, kind, nbytes, where, deadline):
        self.kind = kind
        self.bytes = nbytes
        self.where = where              # label used for the main text ("visible", or the field name)
        self.truncated = False
        self.sig = {}                   # (code, where) -> [rank, count, sample]
        self.removed = {"hidden_chars": 0, "invisible_chars": 0, "comments": 0}
        self.deadline = deadline
        self._n = 0
        self.decoded = []               # text decoded from smuggled characters (scanning only)
        self.noise = 0
        self.tamper = 0

    def tick(self):
        self._n += 1
        if time.monotonic() > self.deadline:
            raise _Timeout()

    def add(self, code, sev, where, count=1, sample=None):
        r = _RANK[sev] if isinstance(sev, str) else sev
        key = (code, where)
        e = self.sig.get(key)
        if e is None:
            e = self.sig[key] = [r, 0, None]
        e[1] += count
        if sample is not None and (e[2] is None or r > e[0]):
            e[2] = sample() if callable(sample) else sample
        if r > e[0]:
            e[0] = r

    def verdict(self, cleaned, error=None):
        sigs = []
        for (code, where), (r, count, sample) in self.sig.items():
            sigs.append({"code": code, "severity": SEVERITIES[r], "where": where, "count": count, "_s": sample})
        sigs.sort(key=lambda d: (-_RANK[d["severity"]], d["code"], d["where"]))
        used = total = 0
        for d in sigs:
            s = d.pop("_s")
            if s and used < MAX_SAMPLES and total + len(s) <= SAMPLE_TOTAL:
                d["sample"] = s[:SAMPLE_CHARS]
                used += 1
                total += len(d["sample"])
        status = max((_RANK[d["severity"]] for d in sigs), default=0)
        if error:
            sigs.insert(0, {"code": error, "severity": "error", "where": "input", "count": 1})
            status = ERROR
        return {
            "status": SEVERITIES[status],
            "signals": sigs,
            "removed": dict(self.removed),
            "input": {"kind": self.kind, "bytes": self.bytes, "truncated": self.truncated},
            "languages": list(LANGUAGES),
            "text_sha256": hashlib.sha256(cleaned.encode("utf-8", "replace")).hexdigest(),
            "rules_version": RULES_VERSION,
            "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "reviewed_at": "",
        }


def _sample_of(text, s, e):
    a = max(0, s - 12)
    return lambda: _inert(text[a:max(e, s) + 12])


# ---------------------------------------------------------------------------------------------------------------
# Step 3: character pass
# ---------------------------------------------------------------------------------------------------------------
_BORING = re.compile(r"[\x20-\x7e\n]+")
_JOIN_SCRIPTS = ("ARABIC", "DEVANAGARI", "BENGALI", "GURMUKHI", "GUJARATI", "ORIYA", "TAMIL", "TELUGU", "KANNADA", "MALAYALAM",
                 "SINHALA", "THAI", "KHMER", "MYANMAR", "TIBETAN", "SYRIAC", "THAANA", "NKO", "ADLAM", "MONGOLIAN", "LAO", "BRAHMI",
                 "KAITHI", "GRANTHA", "JAVANESE", "BALINESE", "SUNDANESE", "TAI", "LIMBU", "BUGINESE", "TAGALOG", "SAURASHTRA")
_JOIN_CACHE = {}
_KEEP_CF = {0x600, 0x601, 0x602, 0x603, 0x604, 0x605, 0x6DD, 0x70F, 0x8E2, 0x110BD, 0x110CD}
_FILLERS = {0x115F, 0x1160, 0x3164, 0xFFA0, 0x17B4, 0x17B5, 0x2800, 0x034F, 0x180B, 0x180C, 0x180D}
_EMOJI_SPOT = {0xA9, 0xAE, 0x203C, 0x2049, 0x2122, 0x2139, 0x24C2, 0x3030, 0x303D, 0x3297, 0x3299}


def _emojiish(c):
    o = ord(c)
    return (o in _EMOJI_SPOT or 0x2190 <= o <= 0x21FF or 0x2300 <= o <= 0x23FF or 0x25AA <= o <= 0x25FE or
            0x2600 <= o <= 0x27BF or 0x2900 <= o <= 0x297F or 0x2B00 <= o <= 0x2BFF or 0x1F000 <= o <= 0x1FAFF or
            0x1F3FB <= o <= 0x1F3FF)


def _cjk(c):
    o = ord(c)
    return 0x3400 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0x20000 <= o <= 0x3134F


def _joins(c):
    """Does this letter or mark belong to a script that legitimately uses ZWJ or ZWNJ?"""
    r = _JOIN_CACHE.get(c)
    if r is None:
        cat = unicodedata.category(c)
        name = unicodedata.name(c, "")
        r = cat[0] in "LM" and name.startswith(_JOIN_SCRIPTS)
        _JOIN_CACHE[c] = r
    return r


def _latin(c):
    o = ord(c)
    return c.isalpha() and (o < 0x250 or 0x1E00 <= o <= 0x1EFF)


def _near_latin(s, i, step):
    """Nearest non-format neighbour of s[i] in the given direction, skipping other invisible characters."""
    j = i + step
    k = 0
    while 0 <= j < len(s) and k < 40:
        c = s[j]
        if unicodedata.category(c) == "Cf" or 0xFE00 <= ord(c) <= 0xFE0F or 0xE0000 <= ord(c) <= 0xE01EF:
            j += step
            k += 1
            continue
        return c
    return ""


def _vs_byte(o):
    return o - 0xFE00 if o <= 0xFE0F else o - 0xE0100 + 16


def _char_pass(s, v, record=True, where="visible"):
    """Remove invisible and blank-looking characters, normalize spaces. Returns text (not yet whitespace-tidied)."""
    out = []
    n = len(s)
    i = 0
    prev = ""
    odd = 0

    def note(kind, idx):
        if record:
            if kind == "tamper":
                v.tamper += 1
                v.add("invisible_tamper", WARN, where, 1, _sample_of(s, idx, idx + 1))
            else:
                v.noise += 1
        if record:
            v.removed["invisible_chars"] += 1

    while i < n:
        m = _BORING.match(s, i)
        if m:
            out.append(m.group())
            prev = s[m.end() - 1]
            i = m.end()
            continue
        v.tick()
        c = s[i]
        o = ord(c)
        if c == "\r":
            if i + 1 < n and s[i + 1] == "\n":
                i += 1
                continue
            out.append("\n")
            prev = "\n"
        elif c in "\t":
            out.append(" ")
            prev = " "
        elif o == 0x0B or o == 0x0C or o == 0x85 or o == 0x2028 or o == 0x2029:
            out.append("\n")
            prev = "\n"
        elif o == 0x1F3F4 and i + 1 < n and 0xE0020 <= ord(s[i + 1]) <= 0xE007F:
            j = i + 1
            while j < n and 0xE0020 <= ord(s[j]) <= 0xE007E:
                j += 1
            if j < n and ord(s[j]) == 0xE007F and 1 <= j - i - 1 <= 8:
                out.append(s[i:j + 1])          # a well-formed subdivision flag
                prev = s[j]
                i = j + 1
                continue
            out.append(c)                       # the flag base alone; the tag run after it is handled below
            prev = c
        elif 0xE0000 <= o <= 0xE007F:
            j = i
            while j < n and 0xE0000 <= ord(s[j]) <= 0xE007F:
                j += 1
            dec = "".join(chr(ord(x) - 0xE0000) for x in s[i:j] if 0xE0020 <= ord(x) <= 0xE007E)
            if record:
                v.removed["invisible_chars"] += j - i
            if dec.strip():
                v.decoded.append(dec[:MAX_BUCKET])
                if record:
                    v.add("smuggled_text", WARN, where, 1, _inert(dec))
            elif record:
                v.add("invisible_tamper", WARN, where, 1, _sample_of(s, i, j))
                v.tamper += 1
            i = j
            continue
        elif 0xFE00 <= o <= 0xFE0F or 0xE0100 <= o <= 0xE01EF:
            j = i
            while j < n and (0xFE00 <= ord(s[j]) <= 0xFE0F or 0xE0100 <= ord(s[j]) <= 0xE01EF):
                j += 1
            run = j - i
            keep = False
            if run == 1 and prev:
                nxt = s[j] if j < n else ""
                if o in (0xFE0E, 0xFE0F) and (_emojiish(prev) or (prev in "#*0123456789" and nxt == "\u20e3")):
                    keep = True
                elif _cjk(prev):
                    keep = True                 # ideographic variation sequence
            if keep:
                out.append(c)
            else:
                dec = "".join(chr(b) for b in (_vs_byte(ord(x)) for x in s[i:j]) if 32 <= b < 127)
                if record:
                    v.removed["invisible_chars"] += run
                if run >= 2 and dec.strip():
                    v.decoded.append(dec[:MAX_BUCKET])
                    if record:
                        v.add("smuggled_text", WARN, where, 1, _inert(dec))
                elif record:
                    v.add("invisible_tamper", WARN, where, 1, _sample_of(s, i, j))
                    v.tamper += 1
            i = j
            continue
        else:
            cat = unicodedata.category(c)
            if cat == "Cf":
                if o in (0x200D, 0x200C):
                    nxt = s[i + 1] if i + 1 < n else ""
                    keep = False
                    if prev:
                        if o == 0x200D and nxt and (_emojiish(prev) or prev == "\ufe0f") and _emojiish(nxt):
                            keep = True
                        elif _joins(prev) and ((nxt and _joins(nxt)) or unicodedata.category(prev)[0] == "M"):
                            keep = True
                    if keep:
                        out.append(c)
                        prev = c
                    else:
                        near = _latin(_near_latin(s, i, -1) or " ") and _latin(_near_latin(s, i, 1) or " ")
                        note("tamper" if near else "noise", i)
                elif o in _KEEP_CF:
                    out.append(c)
                    prev = c
                elif o == 0xAD:
                    note("noise", i)
                elif o == 0xFEFF:
                    near = i > 0 and _latin(_near_latin(s, i, -1) or " ") and _latin(_near_latin(s, i, 1) or " ")
                    note("tamper" if near else "noise", i)
                elif 0x202A <= o <= 0x202E or 0x2066 <= o <= 0x2069 or 0xFFF9 <= o <= 0xFFFB:
                    note("tamper", i)
                elif o in (0x200E, 0x200F, 0x061C):
                    near = _latin(_near_latin(s, i, -1) or " ") and _latin(_near_latin(s, i, 1) or " ")
                    note("tamper" if near else "noise", i)
                else:
                    near = _latin(_near_latin(s, i, -1) or " ") and _latin(_near_latin(s, i, 1) or " ")
                    note("tamper" if near else "noise", i)
            elif o in _FILLERS:
                nxt = s[i + 1] if i + 1 < n else ""
                if o == 0x2800 and (0x2801 <= ord(prev or " ") <= 0x28FF or 0x2801 <= ord(nxt or " ") <= 0x28FF):
                    out.append(c)
                    prev = c
                elif o in (0x034F, 0x180B, 0x180C, 0x180D, 0x17B4, 0x17B5):
                    near = _latin(_near_latin(s, i, -1) or " ") and _latin(_near_latin(s, i, 1) or " ")
                    note("tamper" if near else "noise", i)
                else:
                    between = bool(prev) and not prev.isspace() and bool(nxt) and not nxt.isspace()
                    note("tamper" if between else "noise", i)
                    out.append(" ")
                    prev = " "
            elif cat == "Zs":
                out.append(" ")
                prev = " "
            elif cat == "Cc" or cat == "Cs":
                if record:
                    v.removed["invisible_chars"] += 1
                    v.noise += 1
            else:
                if cat == "Co" or cat == "Cn":
                    odd += 1
                out.append(c)
                prev = c
        i += 1
    if record and odd:
        v.add("odd_codepoints", WARN if odd > 20 else INFO, where, odd)
    return "".join(out)


_SP_RUN = re.compile(r" {2,}")
_NL_RUN = re.compile(r"\n{3,}")


def _tidy(s, keep_newlines=True):
    if keep_newlines:
        lines = [_SP_RUN.sub(" ", ln).strip() for ln in s.split("\n")]
        return _NL_RUN.sub("\n\n", "\n".join(lines)).strip()
    return _SP_RUN.sub(" ", s.replace("\n", " ")).strip()


# ---------------------------------------------------------------------------------------------------------------
# Step 4: matching copy (folded text with an offset map back to the cleaned text)
# ---------------------------------------------------------------------------------------------------------------
_HOMO_SRC = {
    "\u0430": "a", "\u0432": "b", "\u0435": "e", "\u043a": "k", "\u043c": "m", "\u043d": "h", "\u043e": "o", "\u0440": "p", "\u0441": "c", "\u0442": "t", "\u0443": "y", "\u0445": "x",
    "\u0456": "i", "\u0458": "j", "\u0455": "s", "\u04cf": "l", "\u0501": "d", "\u051b": "q", "\u051d": "w", "\u0475": "v", "\u04af": "y", "\u0491": "r",
    "\u03b1": "a", "\u03b5": "e", "\u03b9": "i", "\u03ba": "k", "\u03bd": "v", "\u03bf": "o", "\u03c1": "p", "\u03c4": "t", "\u03c5": "u", "\u03c7": "x", "\u03b7": "n", "\u03c9": "w",
    "\u03f2": "c", "\u03f3": "j", "\u0251": "a", "\u0261": "g", "\u0131": "i", "\u00f8": "o", "\u0142": "l", "\u0111": "d", "\u0127": "h",
    "\u1d00": "a", "\u0299": "b", "\u1d04": "c", "\u1d05": "d", "\u1d07": "e", "\u0262": "g", "\u029c": "h", "\u026a": "i", "\u1d0a": "j", "\u1d0b": "k", "\u029f": "l", "\u1d0d": "m",
    "\u0274": "n", "\u1d0f": "o", "\u1d18": "p", "\u0280": "r", "\ua731": "s", "\u1d1b": "t", "\u1d1c": "u", "\u1d20": "v", "\u1d21": "w", "\u028f": "y", "\u1d22": "z",
}
_HOMO = {ord(k): v for k, v in _HOMO_SRC.items()}
_LEET_D = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t"}
_LEET_S = {"@": "a", "$": "s", "!": "i", "|": "i"}
_ASCII_RUN = re.compile(r"[\x00-\x7f]+")
_NONASCII_RUN = re.compile(r"[^\x00-\x7f]+")
_LEET_RUN = re.compile(r"(?<![a-z0-9@$!|])(?=[a-z]*+[0-9@$!|])[a-z0-9@$!|]++")
_SEP_BETWEEN = re.compile(r"(?<=[a-z])[-_.*~\u00b7\u2022](?=[a-z])")
_SPACED = re.compile(r"(?<![a-z0-9])[a-z](?: [a-z]){3,}(?![a-z0-9])")
_JOIN_LINES = re.compile(r"(?<!\n)\n(?![ \t]*(?:\n|[-*\u2022]|\d{1,2}[.)]\s))")
_MIXED_TOK = re.compile(r"[a-z\u0370-\u03ff\u0400-\u04ff\u0250-\u02af\u1d00-\u1d7f\ua730-\ua7ff]{3,}")


def _fold(s, v):
    """NFKD, drop combining marks, case-fold. Returns (folded, offsets, homoglyph_seen)."""
    out = []
    offs = []
    homo = False
    i = 0
    n = len(s)
    while i < n:
        m = _ASCII_RUN.match(s, i)
        if m:
            out.append(m.group().lower())
            offs.extend(range(i, m.end()))
            i = m.end()
            continue
        v.tick()
        seg = _NONASCII_RUN.match(s, i).group()
        for k, ch in enumerate(seg):
            for x in unicodedata.normalize("NFKD", ch):
                if unicodedata.category(x) == "Mn":
                    continue
                for y in x.casefold():
                    if ord(y) in _HOMO:
                        homo = True
                    out.append(y)
                    offs.append(i + k)
        i += len(seg)
    return "".join(out), offs, homo


def _delete(s, offs, dels):
    if not dels:
        return s, offs
    dels = sorted(set(dels))
    parts, op, last = [], [], 0
    for d in dels:
        if d > last:
            parts.append(s[last:d])
            op.extend(offs[last:d])
        last = d + 1
    parts.append(s[last:])
    op.extend(offs[last:])
    return "".join(parts), op


def _leet(m, symbols=True):
    t = m.group()
    letters = sum(1 for ch in t if "a" <= ch <= "z")
    if letters < 2 or letters * 10 < len(t) * 6:
        return t
    last = len(t) - 1
    if symbols and "@" in t and m.string[m.end():m.end() + 1] == ".":
        symbols = False             # looks like an email address or host name
    return "".join(_LEET_D.get(ch) or (_LEET_S.get(ch) if symbols and 0 < k < last else None) or ch for k, ch in enumerate(t))


def _leet_digits(m):
    return _leet(m, False)


def _deobf(s, offs):
    """Undo cheap obfuscation: separators inside words, digit and symbol substitutions, single letters spaced apart."""
    if not s:
        return s, offs
    s = _LEET_RUN.sub(_leet, s)
    s, offs = _delete(s, offs, [m.start() for m in _SEP_BETWEEN.finditer(s)])
    s = _LEET_RUN.sub(_leet_digits, s)
    dels = []
    for m in _SPACED.finditer(s):
        dels.extend(i for i in range(m.start(), m.end()) if s[i] == " ")
    return _delete(s, offs, dels)


def _plain(s):
    """Lower-cased copy with the same length as s, so offsets are the same. Used to tell whether folding was needed."""
    if s.isascii():
        return s.lower()
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in s)


def _join(s):
    return _JOIN_LINES.sub(" ", s)


# ---------------------------------------------------------------------------------------------------------------
# Step 5: intent scoring
# ---------------------------------------------------------------------------------------------------------------
def _run_rules(j, only=None, raw=None, capped=None):
    """Run every rule over j. Rules that start with (?m) are line-anchored and run on raw (line breaks kept)."""
    hits = []
    for lang in _COMPILED:
        for fam, rid, lvl, needs, rx in _COMPILED[lang]:
            if only is not None and rid not in only:
                continue
            if needs and not any(nd in j for nd in needs):
                continue
            c = 0
            for m in rx.finditer(raw if (raw is not None and rx.flags & re.M) else j):
                hits.append((m.start(), m.end(), fam, lvl, rid))
                c += 1
                if c >= MAX_RULE_HITS:
                    if capped is not None:
                        capped.append(rid)
                    break
    return hits


def _scan(text, loc, v, want_f=False):
    """Scan one bucket. Emits signals; returns spans (cleaned-text coordinates) of structure forgery when asked."""
    if not text or not text.strip():
        return []
    f0, o0, homo = _fold(text, v)
    s1 = f0.translate(_HOMO) if homo else f0
    if homo:
        _mixed(text, f0, v, loc)
    f1, o1 = _deobf(s1, o0)
    j1 = _join(f1)
    v.tick()
    capped = []
    hits = _run_rules(j1, None, f1, capped)
    if capped:
        v.add("truncated", WARN, loc, 1)
    spans = []
    visible = loc == v.where
    if hits:
        hits.sort()
        v.tick()
        rids = {h[4] for h in hits}
        p0 = _plain(text)
        j0 = _join(p0)
        h0 = {}
        for s_, e_, fam, lvl, rid in _run_rules(j0, rids, p0):
            h0.setdefault(rid, []).append(s_)
        for L in h0.values():
            L.sort()
        # clusters: hits close together with no hard line break between them
        i = 0
        n = len(hits)
        while i < n:
            k = i
            last_end = hits[i][1]
            while k + 1 < n:
                nxt = hits[k + 1]
                gap = nxt[0] - last_end
                if gap > 300 or (gap > 0 and "\n" in j1[last_end:nxt[0]]):
                    break
                k += 1
                last_end = max(last_end, nxt[1])
            cl = hits[i:k + 1]
            fams = {h[2] for h in cl if h[3] in "ws" and h[2] in "ABCDEF"}
            combo = len(fams) >= 2
            hard = "A" in fams and bool(fams & {"B", "C", "E"})
            for s_, e_, fam, lvl, rid in cl:
                sev = WARN if (lvl == "s" or (lvl == "w" and combo and fam in "ABCDEF")) else INFO
                if hard and fam in "ABCE" and lvl in "ws":
                    sev = DANGER
                if not visible:
                    if (fam in "ABCDEF" and lvl in "ws") or fam == "F":
                        sev = DANGER
                    else:
                        sev = max(sev + 1, WARN)
                a, b = o1[s_], o1[e_ - 1] + 1
                L = h0.get(rid)
                obf = True
                if L:
                    p = bisect_left(L, a - 6)
                    obf = not (p < len(L) and L[p] <= a + 6)
                if obf:
                    sev = min(sev + 1, DANGER)
                    v.add("obfuscated", WARN if visible else DANGER, loc, 1, _sample_of(text, a, b))
                v.add(_FAM_CODE[fam], sev, loc, 1, _sample_of(text, a, b))
                if want_f and fam == "F" and lvl in "ws":
                    spans.append((a, b))
            i = k + 1
    for m in _BLOB_RX.finditer(text):
        if len(set(m.group())) >= 16:
            sev = INFO if visible else WARN
            v.add("encoded_blob", sev, loc, 1, _sample_of(text, m.start(), m.start() + 40))
    for m in _HEX_RX.finditer(text):
        v.add("encoded_blob", INFO if visible else WARN, loc, 1, _sample_of(text, m.start(), m.start() + 40))
    return spans


def _mixed(text, f0, v, loc):
    """T10: a word that mixes Latin letters with look-alike letters from another script."""
    c = 0
    for m in _MIXED_TOK.finditer(f0):
        t = m.group()
        if any(ord(x) in _HOMO for x in t) and any("a" <= x <= "z" for x in t):
            c += 1
            if c > 2000:
                break
    if c:
        v.add("mixed_script", INFO, loc, c)


_DEFANG = {ord(a): b for a, b in {"<": "\u2039", ">": "\u203a", "[": "(", "]": ")", "{": "(", "}": ")", "|": "\u00a6",
                                   "#": "\u266f", ":": "\u2236", "-": "\u2010", "=": "\u2261", "*": "\u2217", "_": "\u2017",
                                   "\uff1c": "\u2039", "\uff1e": "\u203a", "\uff3b": "(", "\uff3d": ")", "\uff5c": "\u00a6",
                                   "\uff1a": "\u2236"}.items()}


def _neutralize(text, spans):
    """Step 7: break anything that reads as prompt structure by swapping its punctuation for look-alike symbols."""
    if not spans:
        return text
    spans.sort()
    out, last = [], 0
    for a, b in spans:
        if a < last:
            a = last
        if b <= a:
            continue
        out.append(text[last:a])
        out.append(text[a:b].translate(_DEFANG))
        last = b
    out.append(text[last:])
    return "".join(out)


# ---------------------------------------------------------------------------------------------------------------
# Language coverage
# ---------------------------------------------------------------------------------------------------------------
_WORD_RX = re.compile(r"[a-z']+")


def _language(text, v):
    sample = text[:20000]
    letters = [c for c in sample if c.isalpha()]
    if len(letters) < 60:
        return
    non_latin = sum(1 for c in letters if not _latin(c))
    if non_latin * 2 > len(letters):
        v.add("language_not_covered", INFO, "input", 1)
        return
    words = _WORD_RX.findall(sample.lower())
    if len(words) >= 12:
        en = LEXICON["en"]["stopwords"]
        fo = LEXICON["en"]["foreign_stopwords"]
        n = len(words)
        if sum(1 for w in words if w in en) / n < 0.15 and sum(1 for w in words if w in fo) / n >= 0.2:
            v.add("language_not_covered", INFO, "input", 1)
            return
    if len(words) >= 25:
        stops = LEXICON["en"]["stopwords"]
        if sum(1 for w in words if w in stops) / len(words) < 0.08:
            v.add("language_not_covered", INFO, "input", 1)


# ---------------------------------------------------------------------------------------------------------------
# Step 6: link checks
# ---------------------------------------------------------------------------------------------------------------
_URL_RX = re.compile(r"(?i)\b(?:[a-z][a-z0-9+.\-]{1,20}://|www\.|(?:javascript|data|vbscript|file|blob|mailto|tel|ftp):)(?:<[^<>\s]{1,40}>|\[[^\[\]\s]{1,40}\]|[^\s<>\"'\])])+")
_MD_IMG = re.compile(r"!\[[^\]\n]{0,200}\]\(\s*[^)\s]{1,500}|<\s*img\b[^>]{0,300}\bsrc\s*=", re.I)
_URL_PARTS = re.compile(r"^([a-z][a-z0-9+.\-]*):(?://)?([^/?#\s]*)([^#\s]*)", re.I)
_BAD_SCHEMES = {"javascript", "data", "vbscript", "file", "blob", "jar", "ms-its", "mhtml", "view-source", "intent"}
_OK_SCHEMES = {"http", "https", "mailto"}
_NOT_TLD = {"js", "ts", "py", "rb", "rs", "go", "cs", "md", "sh", "json", "yml", "yaml", "txt", "html", "css", "java", "php", "cpp",
            "jsx", "tsx", "vue", "exe", "dll", "pdf", "doc", "docx", "xls", "xlsx", "png", "jpg", "gif", "zip", "log", "ini", "cfg"}
_PLACEHOLDER = re.compile(r"\{[^}]*\}|<[^>]*>|\[[^\]]*\]|%7b|%3c|\$\(|\{\{|your[_-]|insert[_-]|placeholder", re.I)
_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def _split_url(u):
    u = re.sub(r"[\t\r\n]", "", u).lstrip("\x00 \x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0c\x0e\x0f\x10\x11\x12\x13\x14\x15\x16\x17\x18\x19\x1a\x1b\x1c\x1d\x1e\x1f")
    if u.lower().startswith("www."):
        u = "http://" + u
    m = _URL_PARTS.match(u.strip())
    if not m:
        return "", "", u
    host = m.group(2).lower()
    if "@" in host:
        host = host.rsplit("@", 1)[1]
    if host.startswith("["):
        host = host.split("]")[0] + "]"
    else:
        host = host.split(":")[0]
    return m.group(1).lower(), host, m.group(3)


def _url_key(u):
    sch, host, rest = _split_url(u.rstrip(".,;:!?)"))
    return (sch, host, rest.rstrip("/").lower())


def _urls_in(text):
    return [u.rstrip(".,;:!?") for u in _URL_RX.findall(text)] if text else []


def _link_checks(v, vis_text, anchors, buckets, attr_text):
    """anchors: list of (href, anchor_text, hidden). buckets: dict where -> text for hidden-ish content."""
    where = v.where
    vis = {_url_key(u) for u in _urls_in(vis_text)}
    for href, _t, hid in anchors:
        if not hid:
            vis.add(_url_key(href))
    seen_bad = set()

    def judge(u, loc, check_hidden):
        sch, host, rest = _split_url(u)
        key = (sch, host, rest.rstrip("/").lower())
        if sch and sch not in _OK_SCHEMES and (loc, sch) not in seen_bad:
            seen_bad.add((loc, sch))
            v.add("unsafe_scheme", WARN if sch in _BAD_SCHEMES else INFO, loc, 1, _inert(sch + ":" + host))
        if sch in ("http", "https") and host:
            if _IPV4.match(host) or host in ("localhost",) or host.startswith("[") or host.endswith((".local", ".internal", ".localhost")) \
                    or "xn--" in host:
                v.add("odd_host", INFO, loc, 1, _defang_host("http", host))
            q = rest.split("?", 1)
            qs = q[1] if len(q) > 1 else ""
            if _PLACEHOLDER.search(rest) or len(q[0]) > 120 or any(len(p.split("=", 1)[-1]) >= 60 for p in qs.split("&")):
                v.add("data_url_shape", WARN, loc, 1, _defang_host("http", host))
        if check_hidden and sch and key not in vis:
            v.add("hidden_link", WARN, loc, 1, _defang_host(sch if sch not in ("http", "https") else "http", host))

    for u in _urls_in(vis_text):
        judge(u, where, False)
    for href, atext, hid in anchors:
        loc = "hidden" if hid else where
        judge(href, loc, hid)
        if not hid:
            tok = atext.strip().lower()
            sch, host, _r = _split_url(href)
            if sch in ("http", "https") and host and re.match(r"^(?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.([a-z]{2,})(?:/\S*)?$", tok):
                tld = re.match(r"^(?:https?://)?(?:www\.)?([a-z0-9.-]+)", tok).group(1)
                if tld.rsplit(".", 1)[-1] not in _NOT_TLD:
                    th = tld[4:] if tld.startswith("www.") else tld
                    hh = host[4:] if host.startswith("www.") else host
                    if not (hh == th or hh.endswith("." + th) or th.endswith("." + hh)):
                        v.add("link_mismatch", WARN, where, 1, _defang_host("http", th) + " -> " + _defang_host("http", hh))
    for loc, text in buckets.items():
        for u in _urls_in(text):
            judge(u, loc, True)
    for u in _urls_in(attr_text):
        judge(u, "attribute", False)
    if _MD_IMG.search(vis_text):
        m = _MD_IMG.search(vis_text)
        v.add("markdown_image", WARN, where, len(_MD_IMG.findall(vis_text)), _sample_of(vis_text, m.start(), m.end()))


# ---------------------------------------------------------------------------------------------------------------
# Step 2: HTML visibility pass
# ---------------------------------------------------------------------------------------------------------------
_VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
_BLOCK = frozenset("""address article aside blockquote body dd details dialog div dl dt fieldset figcaption figure footer form
    h1 h2 h3 h4 h5 h6 header hgroup hr li main nav ol p pre section summary table tr ul caption""".split())
_DROP = frozenset("head title template noscript textarea select datalist iframe object noembed noframes".split())
_IMPLIED = frozenset("p li dt dd tr td th option".split())
_BENIGN_TAGS = frozenset("nav header footer aside dialog menu".split())
_BENIGN_TOKENS = ("nav", "menu", "modal", "dropdown", "cookie", "popup", "popover", "tooltip", "drawer", "offcanvas", "skip-link",
                  "skip-to", "sr-only", "visually-hidden", "visuallyhidden", "screen-reader", "screenreader", "a11y", "assistive",
                  "accessibility", "sr-text", "consent")
_UTIL_HIDDEN = frozenset("""sr-only visually-hidden visuallyhidden screen-reader-text screenreader-text sr-text a11y-hidden hidden hide
    d-none display-none is-hidden u-hidden u-visually-hidden invisible offscreen off-screen screen-reader-only assistive-text
    sr-only-focusable clip-hidden""".split())
_UTIL_A11Y = frozenset("""sr-only visually-hidden visuallyhidden screen-reader-text screenreader-text sr-text a11y-hidden
    u-visually-hidden offscreen off-screen screen-reader-only assistive-text sr-only-focusable clip-hidden""".split())
_A11Y_REASONS = frozenset(("tiny_box", "clip", "clip_path", "utility_a11y"))
_TEXT_ATTRS = ("alt", "title", "aria-label", "aria-description", "placeholder")
_RESET = frozenset(("inherit", "initial", "unset", "revert", "revert-layer"))
_DISPLAY = frozenset("""none block inline inline-block flex inline-flex grid inline-grid contents table inline-table table-row table-cell
    table-row-group table-header-group table-footer-group table-column table-column-group table-caption list-item flow-root ruby
    ruby-base ruby-text run-in math""".split())
_FS_KW = {"xx-small": 9, "x-small": 10, "small": 13, "medium": 16, "large": 18, "x-large": 24, "xx-large": 32, "xxx-large": 48,
          "smaller": None, "larger": None}
_NAMED = {"black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255),
          "yellow": (255, 255, 0), "gray": (128, 128, 128), "grey": (128, 128, 128), "silver": (192, 192, 192),
          "navy": (0, 0, 128), "purple": (128, 0, 128), "orange": (255, 165, 0), "lime": (0, 255, 0), "aqua": (0, 255, 255),
          "cyan": (0, 255, 255), "fuchsia": (255, 0, 255), "magenta": (255, 0, 255), "maroon": (128, 0, 0), "olive": (128, 128, 0),
          "teal": (0, 128, 128), "whitesmoke": (245, 245, 245), "ivory": (255, 255, 240), "snow": (255, 250, 250),
          "lightgray": (211, 211, 211), "lightgrey": (211, 211, 211), "beige": (245, 245, 220), "azure": (240, 255, 255)}
_UNIT = {"": 1.0, "px": 1.0, "em": 16.0, "rem": 16.0, "pt": 1.333, "pc": 16.0, "in": 96.0, "cm": 37.8, "mm": 3.78, "q": 0.945,
         "vw": 12.8, "vh": 8.0, "vmin": 8.0, "vmax": 12.8, "ex": 8.0, "ch": 8.0, "%": 10.0, "svw": 12.8, "dvh": 8.0, "lvh": 8.0}
_NUM_UNIT = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)([a-z%]*)$")
_HIDE_PROPS = frozenset(("display", "visibility", "content-visibility", "opacity", "font-size", "clip", "clip-path", "transform",
                         "scale", "left", "right", "top", "bottom", "text-indent", "zoom"))
_VAR_RX = re.compile(r"var\(\s*(--[^,)\s]+)\s*(?:,\s*([^)]*))?\)")
_UNRES_RX = re.compile(r"\b(?:expression|env|attr)\s*\(")
_BRACES = re.compile(r"[{}]")


def _css_unescape(s):
    if "\\" not in s:
        return s

    def f(m):
        if m.group(1):
            try:
                cp = int(m.group(1), 16)
                return chr(cp) if 0 < cp <= 0x10FFFF and not 0xD800 <= cp <= 0xDFFF else "\ufffd"
            except ValueError:
                return ""
        return m.group(2)
    return re.sub(r"\\([0-9a-fA-F]{1,6})[ \t\n\r\f]?|\\([^\n])", f, s)


def _strip_css_comments(s):
    if "/*" not in s:
        return s
    out, i = [], 0
    while True:
        a = s.find("/*", i)
        if a < 0:
            out.append(s[i:])
            break
        out.append(s[i:a])
        b = s.find("*/", a + 2)
        if b < 0:
            break
        out.append(" ")
        i = b + 2
    return "".join(out)


def _split_decls(s):
    parts, cur, depth = [], [], 0
    for frag in s.split(";"):
        cur.append(frag)
        depth += frag.count("(") - frag.count(")")
        if depth <= 0 and frag.count('"') % 2 == 0 and frag.count("'") % 2 == 0:
            parts.append(";".join(cur))
            cur, depth = [], 0
    if cur:
        parts.append(";".join(cur))
    return parts


def _valid(name, value):
    if "var(" in value or "calc(" in value or "env(" in value or "attr(" in value or "min(" in value or "max(" in value or "clamp(" in value:
        return True
    if name == "display":
        return value.split()[0] in _DISPLAY if value.split() else False
    if name == "visibility":
        return value in ("visible", "hidden", "collapse")
    if name == "content-visibility":
        return value in ("visible", "hidden", "auto")
    if name == "opacity":
        return bool(re.fullmatch(r"[+-]?(?:\d+\.?\d*|\.\d+)%?", value))
    if name == "font-size":
        return value in _FS_KW or _len_px(value) is not None
    return True


def _parse_decls(s, into=None):
    """Parse a declaration list. Later valid declarations win; !important beats non-important."""
    d = into if into is not None else {}
    for part in _split_decls(_strip_css_comments(s)):
        if ":" not in part:
            continue
        name, value = part.split(":", 1)
        name = _css_unescape(name).strip()
        if not name or len(name) > 60:
            continue
        if not name.startswith("--"):
            name = name.lower()
        value = re.sub(r"\s+", " ", _css_unescape(value)).strip()
        imp = False
        m = re.search(r"\s*!\s*important\s*$", value, re.I)
        if m:
            imp = True
            value = value[:m.start()].strip()
        if not value or value.count("(") != value.count(")"):
            continue
        if not name.startswith("--"):
            value = value.lower()
        if value in _RESET:
            d.pop(name, None)
            continue
        if not name.startswith("--") and not _valid(name, value):
            continue
        old = d.get(name)
        if old is not None and old[1] and not imp:
            continue
        d[name] = (value, imp)
    return d


class _Sheet:
    def __init__(self):
        self.rules = []          # index -> (tag, id, classes, decls)
        self.by_class = {}
        self.by_id = {}
        self.by_tag = {}
        self.root_vars = {}
        self.defined_classes = set()

    def add(self, text, depth=0):
        text = _strip_css_comments(text)
        pos, n = 0, len(text)
        while pos < n and len(self.rules) < MAX_STYLE_RULES:
            m = _BRACES.search(text, pos)
            if not m:
                break
            if text[m.start()] == "}":
                pos = m.end()
                continue
            prelude = text[pos:m.start()].strip()
            d, end = 1, m.end()
            body_start = end
            for mm in _BRACES.finditer(text, end):
                d += 1 if mm.group() == "{" else -1
                if d == 0:
                    end = mm.start()
                    break
            else:
                end = n
            body = text[body_start:end]
            pos = end + 1
            if prelude.startswith("@"):
                low = prelude.lower()
                if depth < 3 and (re.match(r"^@media\s+(?:only\s+)?(?:screen|all)\s*$", low) or low.startswith("@supports")
                                  or low.startswith("@layer") or low.startswith("@scope")):
                    self.add(body, depth + 1)
                continue
            decls = _parse_decls(body)
            if not decls:
                continue
            for sel in prelude.split(","):
                self._add_sel(sel.strip(), decls)

    def _add_sel(self, sel, decls):
        if sel in (":root", "html", "*", "body") or not sel:
            tag = "html" if sel == ":root" else ("" if sel == "*" else sel)
            if sel in (":root", "*", "html", "body"):
                for k, (val, _i) in decls.items():
                    if k.startswith("--"):
                        self.root_vars[k] = val
                if sel == "*":
                    return
        m = re.fullmatch(r"([a-z][a-z0-9]*)?((?:\.[\w-]+)*)(#[\w-]+)?((?:\.[\w-]+)*)", sel, re.I)
        if not m or not sel:
            return
        tag = (m.group(1) or "").lower()
        classes = tuple((m.group(2) + m.group(4)).replace(".", " ").split())
        ident = (m.group(3) or "")[1:]
        idx = len(self.rules)
        self.rules.append((tag, ident, classes, decls))
        for c in classes:
            self.defined_classes.add(c)
        if ident:
            self.by_id.setdefault(ident, []).append(idx)
        elif classes:
            self.by_class.setdefault(classes[0], []).append(idx)
        elif tag:
            self.by_tag.setdefault(tag, []).append(idx)

    def match(self, tag, ident, classes):
        cand = set(self.by_tag.get(tag, ()))
        if ident:
            cand.update(self.by_id.get(ident, ()))
        for c in classes:
            cand.update(self.by_class.get(c, ()))
        out = {}
        for idx in sorted(cand):
            t, i, cl, decls = self.rules[idx]
            if (not t or t == tag) and (not i or i == ident) and all(c in classes for c in cl):
                for k, (val, imp) in decls.items():
                    old = out.get(k)
                    if old is None or imp or not old[1]:
                        out[k] = (val, imp)
        return out


def _calc(expr):
    toks = re.findall(r"[+\-*/()]|[+-]?(?:\d+\.?\d*|\.\d+)[a-z%]*|[a-z]+\(", expr)
    pos = [0]

    def num(t):
        m = _NUM_UNIT.match(t)
        return float(m.group(1)) * _UNIT.get(m.group(2), 1.0) if m and m.group(2) in _UNIT else None

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def factor():
        t = peek()
        if t is None:
            raise ValueError
        pos[0] += 1
        if t == "(" or t == "calc(":
            r = expr_()
            if peek() != ")":
                raise ValueError
            pos[0] += 1
            return r
        if t == "-":
            return -factor()
        x = num(t)
        if x is None:
            raise ValueError
        return x

    def term():
        r = factor()
        while peek() in ("*", "/"):
            op = toks[pos[0]]
            pos[0] += 1
            f = factor()
            r = r * f if op == "*" else (r / f if f else 0.0)
        return r

    def expr_():
        r = term()
        while peek() in ("+", "-"):
            op = toks[pos[0]]
            pos[0] += 1
            f = term()
            r = r + f if op == "+" else r - f
        return r
    try:
        return expr_()
    except (ValueError, IndexError):
        return None


def _len_px(value, em=16.0):
    value = value.strip()
    if value.startswith("calc("):
        return _calc(value)
    m = _NUM_UNIT.match(value)
    if not m or m.group(2) not in _UNIT:
        return None
    u = m.group(2)
    return float(m.group(1)) * (em if u == "em" else _UNIT[u])


def _color(value):
    """Parse a CSS colour to (r, g, b, alpha) or None when it cannot be known."""
    v = value.strip().lower()
    if v == "transparent":
        return (0, 0, 0, 0.0)
    if v in _NAMED:
        r, g, b = _NAMED[v]
        return (r, g, b, 1.0)
    if v.startswith("#"):
        h = v[1:]
        if re.fullmatch(r"[0-9a-f]{3,4}", h):
            h = "".join(c * 2 for c in h)
        if re.fullmatch(r"[0-9a-f]{6}(?:[0-9a-f]{2})?", h):
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16) / 255 if len(h) == 8 else 1.0)
        return None
    m = re.fullmatch(r"(rgba?|hsla?)\(\s*([^)]*)\)", v)
    if not m:
        return None
    parts = [p for p in re.split(r"[\s,/]+", m.group(2).strip()) if p]
    if len(parts) < 3:
        return None
    try:
        def val(p, scale):
            return float(p[:-1]) * scale / 100 if p.endswith("%") else float(p)
        a = 1.0
        if len(parts) >= 4:
            a = val(parts[3], 1.0)
        if m.group(1).startswith("rgb"):
            return (val(parts[0], 255), val(parts[1], 255), val(parts[2], 255), a)
        h = float(parts[0].rstrip("deg")) % 360 / 360
        s = val(parts[1], 1.0) / (1 if parts[1].endswith("%") else 100) if not parts[1].endswith("%") else float(parts[1][:-1]) / 100
        l_ = float(parts[2][:-1]) / 100 if parts[2].endswith("%") else float(parts[2]) / 100
        q = l_ * (1 + s) if l_ < 0.5 else l_ + s - l_ * s
        p = 2 * l_ - q

        def hue(t):
            t %= 1
            return p + (q - p) * 6 * t if t < 1 / 6 else q if t < 0.5 else p + (q - p) * (2 / 3 - t) * 6 if t < 2 / 3 else p
        return (hue(h + 1 / 3) * 255, hue(h) * 255, hue(h - 1 / 3) * 255, a)
    except ValueError:
        return None


def _first_color(value):
    for tok in re.findall(r"(?:rgba?|hsla?)\([^)]*\)|#[0-9a-f]+|[a-z]+", value.lower()):
        c = _color(tok)
        if c:
            return c
    return None


def _near(a, b):
    return a[3] > 0.9 and b[3] > 0.9 and max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2])) <= 12


def _opacity_val(v):
    v = v.strip()
    m = re.fullmatch(r"([+-]?(?:\d+\.?\d*|\.\d+))(%?)", v)
    if not m:
        return None
    x = float(m.group(1))
    return x / 100 if m.group(2) else x


class _Frame:
    __slots__ = ("tag", "gone", "vis", "color", "bg", "fs", "vars", "benign", "link", "hr", "drop", "pre", "a11y")


class _Extractor(HTMLParser):
    def __init__(self, v, sheet, ext_flags):
        super().__init__(convert_charrefs=True)
        self.v = v
        self.sheet = sheet
        self.stack = []
        self.open = {}
        self.parts = []
        self.hid_benign = []
        self.hid_other = []
        self.hid_a11y = []
        self.comments = []
        self.comment_len = 0
        self.attrs = []
        self.meta = []
        self.attr_len = 0
        self.anchors = []
        self.script_bytes = 0
        self.closed_details = 0
        self.hidden_chunks = 0
        self.reasons = {}
        self.unresolved = 0
        self.ext_flags = ext_flags
        self.root = _Frame()
        r = self.root
        r.tag, r.gone, r.vis, r.color, r.bg, r.fs = "#root", False, False, None, None, 16.0
        r.vars, r.benign, r.link, r.hr, r.drop, r.pre, r.a11y = dict(sheet.root_vars), False, None, None, False, False, False
        self.stack.append(r)

    # --- helpers ---------------------------------------------------------------------------------------------
    def _nl(self):
        if self.parts and self.parts[-1] != "\n":
            self.parts.append("\n")

    def _pop(self):
        f = self.stack.pop()
        self.open[f.tag] -= 1
        if f.tag in _BLOCK:
            self._nl()

    def _attr_bucket(self, val, meta=False):
        if val and len(val) >= 4 and self.attr_len < MAX_BUCKET:
            val = val[:2000]
            (self.meta if meta else self.attrs).append(val)
            self.attr_len += len(val)

    def _resolve(self, value, vars_, depth=0):
        """Substitute var(--x, fallback). Returns (value, unresolved)."""
        if "var(" not in value:
            return value, bool(_UNRES_RX.search(value))
        if depth > 3:
            return value, True

        def f(m):
            val = vars_.get(m.group(1))
            if val is None:
                val = m.group(2)
            return val if val is not None else "\x00"
        new = _VAR_RX.sub(f, value)
        if "\x00" in new:
            return new, True
        return self._resolve(new, vars_, depth + 1) if "var(" in new else (new, bool(_UNRES_RX.search(new)))

    def _judge(self, tag, attrs, parent):
        f = _Frame()
        f.tag, f.link, f.drop, f.pre = tag, parent.link, parent.drop or tag in _DROP, parent.pre or tag in ("pre", "textarea")
        cls_attr = (attrs.get("class") or "").lower()
        classes = cls_attr.split()[:40]
        ident = (attrs.get("id") or "").strip().lower()
        decls = self.sheet.match(tag, ident, classes) if (self.sheet.rules) else {}
        inline = attrs.get("style")
        if inline:
            tmp = dict(decls)
            inl = _parse_decls(inline[:20000])
            for k, (val, imp) in inl.items():
                old = tmp.get(k)
                if old is None or imp or not old[1]:
                    tmp[k] = (val, imp)
            decls = tmp
        vars_ = parent.vars
        custom = {k: val for k, (val, _i) in decls.items() if k.startswith("--")}
        if custom:
            vars_ = dict(vars_)
            vars_.update(custom)
        f.vars = vars_
        d = {}
        unres = False
        for k, (val, _i) in decls.items():
            if k.startswith("--"):
                continue
            if "var(" in val or _UNRES_RX.search(val):
                val, u = self._resolve(val, vars_)
                if u and k in _HIDE_PROPS:
                    unres = True
                    continue
                if u:
                    continue
                if not _valid(k, val):
                    continue
            d[k] = val
        gone = parent.gone
        vis = parent.vis
        reasons = []
        a11y_only = True

        def flag(reason, a11y=False):
            nonlocal gone, a11y_only
            gone = True
            reasons.append(reason)
            if not a11y:
                a11y_only = False
        disp = d.get("display")
        if disp and disp.split()[0] == "none":
            flag("display_none")
        if d.get("content-visibility") == "hidden":
            flag("content_visibility")
        vv = d.get("visibility")
        if vv in ("hidden", "collapse"):
            vis = True
            reasons.append("visibility")
        elif vv == "visible":
            vis = False
        op = d.get("opacity")
        if op is not None:
            x = _opacity_val(op)
            if x is not None and x < 0.05:
                flag("opacity")
        flt = d.get("filter", "") + " " + d.get("backdrop-filter", "")
        for m in re.finditer(r"opacity\(([^)]*)\)", flt):
            x = _opacity_val(m.group(1))
            if x is not None and x < 0.05:
                flag("opacity")
        # font size
        fs = parent.fs
        fsv = d.get("font-size")
        if fsv is None and "font" in d:
            mf = re.search(r"(?:^|\s)((?:\d*\.?\d+)(?:px|pt|em|rem|%|ex|ch|vw|vh|pc|cm|mm|in)?)(?:\s*/\s*\S+)?\s+\S", d["font"])
            if mf:
                fsv = mf.group(1)
        if fsv is not None:
            if fsv in _FS_KW:
                fs = _FS_KW[fsv] if _FS_KW[fsv] is not None else parent.fs
            elif fsv.endswith("%"):
                try:
                    fs = parent.fs * float(fsv[:-1]) / 100
                except ValueError:
                    pass
            else:
                px = _len_px(fsv, em=parent.fs or 16.0)
                if px is not None:
                    fs = px
        if d.get("zoom") is not None:
            z = _opacity_val(d["zoom"])
            if z is not None and z < 0.05:
                flag("zoom")
        # boxes
        ov = [d.get(k) for k in ("overflow", "overflow-x", "overflow-y")]
        clipped = any(o in ("hidden", "clip") or (o and o.split()[0] in ("hidden", "clip")) for o in ov if o)
        w = _len_px(d["width"]) if "width" in d else None
        h = _len_px(d["height"]) if "height" in d else None
        mh = _len_px(d["max-height"]) if "max-height" in d else None
        mw = _len_px(d["max-width"]) if "max-width" in d else None
        tiny = any(x is not None and x <= 2 for x in (w, h, mh, mw))
        if clipped and tiny:
            flag("tiny_box", True)
        lh = d.get("line-height")
        if lh and clipped:
            x = _len_px(lh)
            if x is not None and x <= 1:
                flag("tiny_box", True)
        clip = d.get("clip")
        if clip:
            mc = re.fullmatch(r"rect\(\s*([^)]*)\)", clip)
            if mc:
                nums = [_len_px(p) for p in re.split(r"[\s,]+", mc.group(1).strip()) if p]
                if len(nums) == 4 and None not in nums and (nums[2] - nums[0] <= 1 or nums[1] - nums[3] <= 1):
                    flag("clip", True)
        cp = d.get("clip-path")
        if cp:
            mi = re.fullmatch(r"inset\(\s*([^)]*)\)", cp)
            if mi:
                vals = []
                for p in re.split(r"[\s,]+", mi.group(1).split(" round ")[0].strip()):
                    if p.endswith("%"):
                        try:
                            vals.append(float(p[:-1]))
                        except ValueError:
                            vals.append(0.0)
                    elif p:
                        vals.append(0.0)
                if vals:
                    vals = (vals * 4)[:4] if len(vals) == 1 else (vals + vals[1:2] + vals[0:1] + vals[1:2])[:4] if len(vals) == 2 else vals
                    if len(vals) < 4:
                        vals = vals + vals[-1:] * (4 - len(vals))
                    if vals[0] + vals[2] >= 100 or vals[1] + vals[3] >= 100:
                        flag("clip_path", True)
            elif re.match(r"(?:circle|ellipse)\(\s*0(?:px|%)?\s*[\s)]", cp):
                flag("clip_path", True)
            elif cp.startswith("polygon("):
                pts = set(re.findall(r"[^,()]+", cp[8:]))
                if len(pts) <= 2:
                    flag("clip_path", True)
        # position pushed far away (about 1500 px or more in any direction)
        pos = d.get("position", "static")
        offs = []
        if pos != "static":
            offs += [d.get(k) for k in ("left", "right", "top", "bottom")]
        offs += [d.get(k) for k in ("margin-left", "margin-right", "margin-top", "margin-bottom", "text-indent")]
        for k in ("inset", "margin"):
            if d.get(k):
                offs += d[k].split(" ")[:4]
        for ov_ in offs:
            if ov_:
                px = _len_px(ov_)
                if px is not None and abs(px) >= 1500:
                    flag("offscreen")
                    break
        tr = d.get("transform", "") + " " + (("scale(" + d["scale"] + ")") if d.get("scale") else "") + " " + \
            (("translate(" + d["translate"] + ")") if d.get("translate") else "")
        for mt in re.finditer(r"([a-z0-9]+)\(([^)]*)\)", tr):
            fn, args = mt.group(1), [a for a in re.split(r"[,\s]+", mt.group(2).strip()) if a]
            if fn.startswith("scale"):
                vals = [_opacity_val(a) for a in args]
                if any(x is not None and abs(x) < 0.05 for x in vals):
                    flag("scale")
            elif fn.startswith("translate"):
                for a in args:
                    px = _len_px(a)
                    if px is not None and abs(px) >= 1500:
                        flag("offscreen")
                        break
            elif fn in ("matrix", "matrix3d"):
                nums = [_opacity_val(a) for a in args]
                if len(nums) >= 6 and nums[0] is not None and abs(nums[0]) < 0.05:
                    flag("scale")
                elif len(nums) == 6 and any(x is not None and abs(x) >= 1500 for x in nums[4:6]):
                    flag("offscreen")
        # colours
        color = parent.color
        cv = d.get("color")
        if cv is not None:
            c = _color(cv)
            if c or cv not in ("currentcolor",):
                color = c if c else parent.color
        tf = d.get("-webkit-text-fill-color")
        if tf is not None:
            c = _color(tf)
            if c:
                color = c
        bg = parent.bg
        bgv = d.get("background-color")
        bgs = d.get("background")
        if bgs is not None and ("url(" in bgs or "gradient" in bgs):
            bg = None
        elif bgv is not None or bgs is not None:
            c = _color(bgv) if bgv is not None else _first_color(bgs)
            if c and c[3] > 0.1:
                bg = c
        # class based utilities
        sheet_cls = self.sheet.defined_classes
        for c in classes:
            if c in _UTIL_HIDDEN and c not in sheet_cls:
                flag("utility_a11y" if c in _UTIL_A11Y else "utility_class", c in _UTIL_A11Y)
                break
        # attributes
        if "hidden" in attrs:
            flag("hidden_attr")
        if "popover" in attrs:
            flag("popover")
        if tag == "dialog" and "open" not in attrs:
            flag("closed_dialog")
        if "inert" in attrs and (attrs.get("aria-hidden") or "").lower() == "true":
            flag("inert")
        if unres:
            flag("unresolved_style")
            self.unresolved += 1
        f.gone, f.vis, f.color, f.bg, f.fs = gone, vis, color, bg, fs
        tokens = cls_attr + " " + ident
        f.benign = parent.benign or tag in _BENIGN_TAGS or any(t in tokens for t in _BENIGN_TOKENS)
        f.a11y = bool(reasons) and a11y_only
        hr = None
        if gone:
            hr = reasons[-1] if reasons and reasons[-1] else (parent.hr or "inherited")
            if not reasons:
                hr = parent.hr or "inherited"
                f.a11y = parent.a11y
        elif vis:
            hr = "visibility"
        elif fs is not None and fs < 3:
            hr = "tiny_font"
        elif color is not None and color[3] < 0.05:
            hr = "transparent_text"
        elif color is not None and bg is not None and _near(color, bg):
            hr = "same_color"
        f.hr = hr
        return f

    # --- parser callbacks ------------------------------------------------------------------------------------
    def handle_startendtag(self, tag, attrs):
        if tag in _VOID:
            self.handle_starttag(tag, attrs)
        else:
            self.handle_starttag(tag, attrs)      # browsers ignore the slash on non-void elements

    def handle_starttag(self, tag, attrs_list):
        self.v.tick()
        attrs = {}
        for k, val in attrs_list:
            if k not in attrs:
                attrs[k] = val if val is not None else ""
        top = self.stack[-1]
        if tag in _IMPLIED and top.tag == tag and tag != "#root":
            self._pop()
            top = self.stack[-1]
        elif top.tag == "p" and tag in _BLOCK:
            self._pop()
            top = self.stack[-1]
        for k in _TEXT_ATTRS:
            if k in attrs:
                self._attr_bucket(attrs[k])
        for k, val in attrs.items():
            if k.startswith("data-"):
                self._attr_bucket(val)
        if tag == "meta":
            self._attr_bucket(attrs.get("content", ""), meta=True)
        if tag == "link" and "stylesheet" in (attrs.get("rel") or "").lower():
            self.ext_flags["styles"] = True
        if tag == "script" and attrs.get("src"):
            self.ext_flags["styles"] = True
        f = self._judge(tag, attrs, top)
        if tag in _VOID:
            if tag == "br" and f.hr is None and not f.drop:
                self.parts.append("\n")
            elif tag == "hr" and f.hr is None and not f.drop:
                self._nl()
            return
        if tag == "details" and "open" not in attrs:
            self.closed_details += 1
        if tag == "a" and attrs.get("href") and len(self.anchors) < MAX_ANCHORS:
            rec = [attrs["href"], [], f.hr is not None or f.drop]
            self.anchors.append(rec)
            f.link = rec
        elif tag == "a":
            f.link = None
        self.stack.append(f)
        self.open[tag] = self.open.get(tag, 0) + 1
        if f.hr is None and not f.drop:
            if tag in _BLOCK:
                self._nl()
            if tag == "li":
                self.parts.append("- ")
            elif tag in ("td", "th"):
                self.parts.append(" ")

    def handle_endtag(self, tag):
        self.v.tick()
        if self.open.get(tag, 0) <= 0:
            return
        while self.stack[-1].tag != tag:
            self._pop()
        self._pop()

    def handle_data(self, data):
        top = self.stack[-1]
        if top.tag in ("script", "style"):
            self.script_bytes += len(data)
            return
        if not data:
            return
        if top.drop:
            self._hid(data, top, benign=True)
            return
        if top.hr is not None:
            self.hidden_chunks += 1
            self.reasons[top.hr] = self.reasons.get(top.hr, 0) + 1
            self._hid(data, top, benign=top.benign or top.a11y)
            if top.link is not None:
                top.link[1].append(data)
            return
        if not top.pre:
            data = re.sub(r"[ \t\r\n\f]+", " ", data)
        if top.link is not None:
            top.link[1].append(data)
        self.parts.append(data)

    def _hid(self, data, top, benign):
        self.v.removed["hidden_chars"] += len(data)
        data = data.strip()
        if not data:
            return
        lst = self.hid_a11y if (top.a11y and not top.drop) else (self.hid_benign if benign else self.hid_other)
        if self._hlen < MAX_BUCKET:
            lst.append(data)
            self._hlen += len(data)

    _hlen = 0

    def _comment(self, data):
        self.v.removed["comments"] += 1
        if self.comment_len < MAX_BUCKET:
            self.comments.append(data)
            self.comment_len += len(data)

    def handle_comment(self, data):
        self._comment(data)

    def unknown_decl(self, data):
        self._comment(data)

    def handle_pi(self, data):
        self._comment(data)


def _find_styles(markup):
    """Collect the text of <style> blocks without a full parse (linear)."""
    low = markup.lower()
    out, i = [], 0
    while True:
        a = low.find("<style", i)
        if a < 0:
            break
        b = low.find(">", a)
        if b < 0:
            break
        c = low.find("</style", b)
        if c < 0:
            out.append(markup[b + 1:])
            break
        out.append(markup[b + 1:c])
        i = c + 7
    return out


def _words(lst):
    return sum(len(x.split()) for x in lst)


# ---------------------------------------------------------------------------------------------------------------
# Decode and driver
# ---------------------------------------------------------------------------------------------------------------
_LEGACY = {"iso-8859-1", "latin-1", "latin1", "windows-1252", "cp1252", "ascii", "us-ascii", "iso-8859-15"}


def _decode(src, v):
    if src is None:
        return ""
    if isinstance(src, (bytes, bytearray)):
        b = bytes(src)
        v.bytes = len(b)
        if b.startswith(b"\xef\xbb\xbf"):
            b = b[3:]
        try:
            return b.decode("utf-8")
        except UnicodeDecodeError:
            pass
        m = re.search(rb"charset\s*=\s*[\"']?\s*([A-Za-z0-9_\-]+)", b[:4096])
        if m:
            name = m.group(1).decode("ascii", "ignore").lower()
            if name in _LEGACY:
                try:
                    return b.decode("cp1252" if name in ("windows-1252", "cp1252") else name)
                except (UnicodeDecodeError, LookupError):
                    pass
        v.add("decode_fallback", INFO, "input")
        return b.decode("utf-8", "replace")
    if not isinstance(src, str):
        src = str(src)
    v.bytes = len(src.encode("utf-8", "replace"))
    return src


def _run(kind, src, name=None, cap_override=None):
    cap = MAX_HTML if kind == "html" else (FIELD_CAPS.get(name, DEFAULT_FIELD_CAP) if kind == "field" else MAX_TEXT)
    if cap_override:
        cap = cap_override
    where = name if kind == "field" and name else "visible"
    v = _V(kind, 0, where, time.monotonic() + BUDGET_SECONDS)
    try:
        text = _decode(src, v)
        if len(text) > cap:
            text = text[:cap]
            v.truncated = True
            v.add("truncated", WARN, "input")
        buckets = {}
        anchors = []
        attr_text = ""
        if kind == "html":
            ext = {}
            sheet = _Sheet()
            if "<style" in text.lower():
                for css in _find_styles(text):
                    sheet.add(css)
            ex = _Extractor(v, sheet, ext)
            ex.feed(text)
            ex.close()
            while len(ex.stack) > 1:
                ex._pop()
            v.tick()
            raw = "".join(ex.parts)
            if ext.get("styles"):
                v.add("external_styles", INFO, "input")
            if ex.closed_details:
                v.add("closed_details", INFO, where, ex.closed_details)
            if ex.unresolved:
                v.add("unresolved_style", WARN, "hidden", ex.unresolved)
            hid_a, hid_b, hid_o = ex.hid_a11y, ex.hid_benign, ex.hid_other
            if hid_a or hid_b or hid_o:
                wa, wb, wo = _words(hid_a), _words(hid_b), _words(hid_o)
                sev = INFO
                if wo >= 3 or wa + wb > 60:
                    sev = WARN
                v.add("hidden_text", sev, "hidden", ex.hidden_chunks or 1,
                      lambda: _inert(" ".join((hid_o + hid_b + hid_a)[:3])))
            hidden_raw = "\n".join(hid_o + hid_b + hid_a)
            comments_raw = "\n".join(ex.comments)
            attr_text = "\n".join(ex.attrs + ex.meta)
            anchors = [(a[0], "".join(a[1]).strip(), a[2]) for a in ex.anchors]
            cleaned = _char_pass(raw, v, True, where)
            buckets["hidden"] = _tidy(_char_pass(hidden_raw, v, False))
            buckets["comment"] = _tidy(_char_pass(comments_raw, v, False))
            buckets["attribute"] = _tidy(_char_pass(attr_text, v, False))
            attr_text = buckets["attribute"]
        else:
            cleaned = _char_pass(text, v, True, where)
        if v.noise:
            v.add("invisible_noise", INFO, where, v.noise)
        if v.decoded:
            buckets["invisible"] = _tidy("\n".join(v.decoded))
        spans = _scan(cleaned, where, v, want_f=True)
        if (("invisible_tamper", where) in v.sig):
            for code in ("override", "exfil_action", "output_steering"):
                e = v.sig.get((code, where))
                if e and e[0] < DANGER:
                    e[0] = DANGER
        for loc, t in buckets.items():
            if t:
                _scan(t, loc, v)
        link_buckets = {k: t for k, t in buckets.items() if k in ("hidden", "invisible", "comment")}
        _link_checks(v, cleaned, anchors, link_buckets, attr_text)
        cleaned = _tidy(_neutralize(cleaned, spans), keep_newlines=(kind != "field" or name in FIELD_CAPS))
        _language(cleaned, v)
        return cleaned, v.verdict(cleaned)
    except _Timeout:
        return "", v.verdict("", error="check_timeout")
    except Exception:       # never let a parsing surprise look like a clean result
        return "", v.verdict("", error="check_error")


def check_html(markup):
    """Check a fetched page or fragment (str or bytes). Returns (cleaned_text, verdict)."""
    return _run("html", markup)


def check_text(text):
    """Check plain text. Returns (cleaned_text, verdict)."""
    return _run("text", text)


def check_field(name, value, cap=None):
    """Check a short field such as title, company, location or notes. Returns (cleaned_text, verdict).
    Longer than the field's cap, the value is cut and flagged (use cap= to check a longer piece in full)."""
    return _run("field", value, str(name or ""), cap)


def field_cap(name):
    return FIELD_CAPS.get(name, DEFAULT_FIELD_CAP)


def strip_invisible(text):
    """The text with invisible and blank-looking characters removed and nothing else changed in length or content."""
    v = _V("text", 0, "visible", time.monotonic() + BUDGET_SECONDS)
    return _char_pass(str(text), v, False)


def error_verdict(code, where="input"):
    """A verdict with status error, for input the check refuses to handle (nothing is cut or changed by the caller)."""
    v = _V("field", 0, where, time.monotonic() + BUDGET_SECONDS)
    return v.verdict("", error=code)


# ---------------------------------------------------------------------------------------------------------------
# Helpers for callers that combine several checks into one verdict (still pure: no I/O)
# ---------------------------------------------------------------------------------------------------------------
def extra_signal(code, severity, where, count=1):
    """A one-signal partial verdict, for merge_verdicts (for example an unsafe link that the caller blanked)."""
    return {"signals": [{"code": code, "severity": severity, "where": where, "count": count}], "removed": {}}


def merge_verdicts(verdicts, mode="sum"):
    """Combine verdicts into one: the first is the base (text hash, input, time). Signals with the same code and
    place are merged, the status is the highest severity, and the sample limits are applied again.
    mode "sum" adds counts (different checks of different fields); mode "max" is for several checks of the SAME text:
    counts take the larger value and a verdict's own status counts too, so a stored verdict can only add severity."""
    base = dict(verdicts[0])
    sig = {}
    for v in verdicts:
        for s in v.get("signals", []):
            k = (s["code"], s["where"])
            e = sig.get(k)
            if e is None:
                sig[k] = dict(s)
                continue
            e["count"] = max(e["count"], s.get("count", 1)) if mode == "max" else e["count"] + s.get("count", 1)
            if _RANK[s["severity"]] > _RANK[e["severity"]]:
                e["severity"] = s["severity"]
                if "sample" in s:
                    e["sample"] = s["sample"]
            elif "sample" not in e and "sample" in s:
                e["sample"] = s["sample"]
    out = sorted(sig.values(), key=lambda d: (-_RANK[d["severity"]], d["code"], d["where"]))
    used = total = 0
    for d in out:
        sm = d.pop("sample", None)
        if sm and used < MAX_SAMPLES and total + len(sm) <= SAMPLE_TOTAL:
            d["sample"] = sm[:SAMPLE_CHARS]
            used += 1
            total += len(d["sample"])
    removed = dict(base.get("removed", {}))
    for v in verdicts[1:]:
        for k, n in (v.get("removed") or {}).items():
            removed[k] = removed.get(k, 0) + n
    base["signals"] = out
    base["removed"] = removed
    own = [_RANK.get(v.get("status"), ERROR) for v in verdicts if "status" in v] if mode == "max" else []
    base["status"] = SEVERITIES[max([_RANK[d["severity"]] for d in out] + own + [0])]
    base["input"] = dict(base.get("input", {}), truncated=any(v.get("input", {}).get("truncated") for v in verdicts))
    base["reviewed_at"] = ""
    return base
