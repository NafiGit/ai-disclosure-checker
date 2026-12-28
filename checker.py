#!/usr/bin/env python3
"""Heuristic check for an AI chatbot disclosure in static web page HTML.

This is not legal advice and not a compliance certification.
"""
import argparse
import json
import re
import sys
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urlsplit

DISCLAIMER = ("Heuristic check of static HTML only. Not legal advice and not a "
              "compliance certification.")

EXIT_VISIBLE, EXIT_ERROR, EXIT_WIDGET_ONLY, EXIT_NOTHING = 0, 1, 2, 3
MAX_BYTES = 5 * 1024 * 1024

# (hosts matched against script src/href and link href, regex for inline scripts)
WIDGETS = {
    "Intercom": (["widget.intercom.io", "js.intercomcdn.com"],
                 r"widget\.intercom\.io|js\.intercomcdn\.com|\bintercomSettings\b|\bIntercom\s*\("),
    "Drift": (["js.driftt.com", "js.drift.com"],
              r"js\.driftt?\.com|\bdrift\.load\s*\("),
    "Crisp": (["client.crisp.chat"],
              r"client\.crisp\.chat|\$crisp\b|\bCRISP_WEBSITE_ID\b"),
    "Tawk.to": (["embed.tawk.to"], r"embed\.tawk\.to|\bTawk_API\b"),
    "Zendesk": (["static.zdassets.com", "v2.zopim.com"],
                r"static\.zdassets\.com|v2\.zopim\.com|\bzE\s*\("),
    "Chatwoot": (["app.chatwoot.com"],
                 r"app\.chatwoot\.com|\bchatwootSDK\b|\bchatwootSettings\b"),
    "Tidio": (["code.tidio.co"], r"code\.tidio\.co|\btidioChatApi\b"),
    "HubSpot": (["js.usemessages.com", "js.hs-scripts.com"],
                r"js\.usemessages\.com|js\.hs-scripts\.com|\bHubSpotConversations\b|\bhsConversationsSettings\b"),
    "LiveChat": (["cdn.livechatinc.com"],
                 r"cdn\.livechatinc\.com|\bLiveChatWidget\b|\b__lc\.license\b"),
    "Freshchat": (["wchat.freshchat.com"],
                  r"wchat\.freshchat\.com|\bfcWidget\b"),
}

# The "acr" group, when it takes part in a match, must be upper case:
# lower-case "ai" is an ordinary Italian preposition.
PATTERNS = [
    # English
    r"\b(?:you are|you're|you may be) (?:now )?(?:chatting|talking|speaking|interacting) (?:with|to) (?:an? |our )?(?:ai|a\.i\.|artificial intelligence|automated|virtual (?:assistant|agent)|chat ?bot|bot)(?!\w)",
    r"\b(?:this|our) (?:chat|chatbot|assistant) (?:is|uses) (?:powered by )?(?:an? )?(?:ai|artificial intelligence|automated)(?!\w)",
    r"\b(?:ai|a\.i\.)[- ](?:powered |based )?(?:virtual |chat )?(?:assistant|chat ?bot)\b",
    r"\bautomated (?:chat )?(?:assistant|chat ?bot)\b",
    r"\bartificial intelligence (?:assistant|chat ?bot)\b",
    # Italian
    r"\b(?:stai|sta) (?:parlando|chattando|conversando|interagendo) con (?:un |una |un'|il nostro )?(?:assistente (?:virtuale|automatico|automatizzato)|chat ?bot|bot\b|intelligenza artificiale)",
    r"\b(?:stai|sta) (?:parlando|chattando|conversando|interagendo) con (?:un |una |un'|il nostro )?(?:assistente )?(?P<acr>ai|ia)\b",
    r"\bassistente (?:virtuale )?(?P<acr>ai|ia)\b(?! (?:clienti|utenti)\b)",
    r"\bassistente (?:automatico|automatizzato)\b",
    r"\bassistente (?:virtuale )?(?:(?:basato su(?:ll'|lla )?|di |con )\s?)intelligenza artificiale\b",
    r"\bchat ?bot (?:(?P<acr>ai|ia)\b|basato sull'intelligenza artificiale\b)",
]
COMPILED = [re.compile(p, re.I) for p in PATTERNS]

NEGATION = re.compile(r"(?:\b(?:not|no|non|without|senza)|n't)(?: (?:an?|the|un|uno|una))? ?$", re.I)
POLICY = re.compile(r"privacy|terms|polic(?:y|ies)|\btos\b|legal|cookie|termini|condizioni|informativa", re.I)
HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)

VOID = set("area base br col embed hr img input link meta source track wbr".split())
SKIP = set("script style noscript template title svg".split())
BLOCK = set(("address article aside blockquote body dd div dl dt fieldset figure footer form "
             "h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section table tbody td th thead "
             "tr ul button option label summary details dialog textarea select iframe").split())
JS_TYPES = {"", "module", "text/javascript", "application/javascript"}


def host_of(url):
    url = url.strip()
    if url.startswith("//"):
        url = "https:" + url
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []        # (tag, hidden_or_skipped, link_id)
        self.chunks = []       # (text, link_id or None)
        self.links = []        # {"href", "text"}
        self.attributes = []   # (attribute name, value)
        self.widgets = []
        self.script = None     # collected inline JavaScript

    def _pop_to(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def _add_widget(self, name, where, evidence):
        item = {"widget": name, "where": where, "evidence": evidence[:200]}
        if item not in self.widgets:
            self.widgets.append(item)

    def _match_url(self, url, where):
        host = host_of(url)
        for name, (hosts, _) in WIDGETS.items():
            if host in hosts:
                self._add_widget(name, where, url)

    def handle_starttag(self, tag, attrs):
        a = {}
        for key, value in attrs:
            a.setdefault(key, value or "")
        for key in ("aria-label", "title"):
            if a.get(key):
                self.attributes.append((key, a[key]))
        if tag == "script":
            for key in ("src", "href"):
                if a.get(key):
                    self._match_url(a[key], "script " + key)
            is_js = a.get("type", "").strip().lower() in JS_TYPES
            self.script = [] if is_js else None
        elif tag == "link" and a.get("href"):
            self._match_url(a["href"], "link href")

        # HTML lets these close implicitly.
        if tag in BLOCK and self.stack and self.stack[-1][0] == "p":
            self.stack.pop()
        if tag == "li" and self.stack and self.stack[-1][0] == "li":
            self.stack.pop()
        if tag == "a":
            self._pop_to("a")

        if tag in BLOCK:
            self.chunks.append(("\n", None))
        elif tag == "br":
            self.chunks.append((" ", None))
        if tag in VOID:
            return
        hidden = tag in SKIP or "hidden" in a or bool(HIDDEN_STYLE.search(a.get("style", "")))
        link_id = None
        if tag == "a":
            link_id = len(self.links)
            self.links.append({"href": a.get("href", ""), "text": ""})
        self.stack.append((tag, hidden, link_id))

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            self._inline("".join(self.script))
            self.script = None
        self._pop_to(tag)
        if tag in BLOCK:
            self.chunks.append(("\n", None))

    def _inline(self, code):
        for name, (_, pattern) in WIDGETS.items():
            found = re.search(pattern, code)
            if found:
                self._add_widget(name, "inline script", found.group(0))

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
            return
        if any(hidden for _, hidden, _ in self.stack):
            return
        link_id = next((l for _, _, l in reversed(self.stack) if l is not None), None)
        if link_id is not None:
            self.links[link_id]["text"] += data
        self.chunks.append((re.sub(r"\s+", " ", data), link_id))

    def close(self):
        super().close()
        if self.script is not None:  # unterminated <script>
            self._inline("".join(self.script) + self.rawdata)
            self.script = None


def normalize(chunks):
    """Join chunks, collapsing whitespace. "\\n" marks a block boundary."""
    chars, owners = [], []
    for text, owner in chunks:
        for ch in text.replace("\u2019", "'"):
            if ch != "\n" and ch.isspace():
                ch = " "
            if ch in " \n" and chars and chars[-1] in " \n":
                if ch == "\n":
                    chars[-1] = "\n"
                continue
            chars.append(ch)
            owners.append(owner)
    return "".join(chars), owners


def find_phrases(text):
    """Return merged (start, end) spans of disclosure phrases."""
    spans = []
    for regex in COMPILED:
        for m in regex.finditer(text):
            acr = m.groupdict().get("acr")
            if acr and acr != acr.upper():
                continue
            if NEGATION.search(text[max(0, m.start() - 20):m.start()]):
                continue
            spans.append(m.span())
    merged = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def is_policy_link(link):
    try:
        parts = urlsplit(link["href"])
        target = " ".join((parts.path, parts.query, parts.fragment))
    except ValueError:
        target = link["href"]
    return bool(POLICY.search(target) or POLICY.search(link["text"]))


def snippet(text, start, end):
    return text[max(0, start - 40):end + 40].replace("\n", " ").strip()


def analyze(html):
    parser = PageParser()
    parser.feed(html)
    parser.close()

    text, owners = normalize(parser.chunks)
    policy_ids = {i for i, link in enumerate(parser.links) if is_policy_link(link)}
    disclosures = []
    for start, end in find_phrases(text):
        only_policy = all(owners[i] in policy_ids
                          for i in range(start, end) if text[i] not in " \n")
        disclosures.append({"location": "policy_link" if only_policy else "visible_text",
                            "phrase": text[start:end], "context": snippet(text, start, end)})
    for attr, value in parser.attributes:
        value_text, _ = normalize([(value, None)])
        for start, end in find_phrases(value_text):
            disclosures.append({"location": "attribute", "attribute": attr,
                                "phrase": value_text[start:end],
                                "context": snippet(value_text, start, end)})

    locations = {d["location"] for d in disclosures}
    location = next((l for l in ("visible_text", "policy_link", "attribute") if l in locations), "none")
    if location == "visible_text":
        verdict, code = "visible_disclosure", EXIT_VISIBLE
    elif parser.widgets:
        verdict, code = "widget_without_visible_disclosure", EXIT_WIDGET_ONLY
    else:
        verdict, code = "no_widget_no_visible_disclosure", EXIT_NOTHING
    return {"verdict": verdict, "exit_code": code, "disclosure_location": location,
            "widgets": parser.widgets, "disclosures": disclosures, "disclaimer": DISCLAIMER}


def decode(data, charset=None):
    for encoding in (charset, "utf-8-sig"):
        if encoding:
            try:
                return data.decode(encoding)
            except (LookupError, UnicodeError):
                pass
    return data.decode("cp1252", errors="replace")


def read_limited(stream):
    data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("page is larger than 5 MB")
    return data


def fetch(url):
    if urlsplit(url).scheme.lower() not in ("http", "https"):
        raise ValueError("only http and https URLs are supported")
    request = urllib.request.Request(url, headers={"User-Agent": "ai-disclosure-checker/1.0",
                                                   "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=15) as response:
        kind = response.headers.get_content_type()
        if kind not in ("text/html", "application/xhtml+xml"):
            raise ValueError("not an HTML page (Content-Type: %s)" % kind)
        return decode(read_limited(response), response.headers.get_content_charset())


def printable(value):
    """Strip control characters so page content cannot drive the terminal."""
    return "".join(c if c.isprintable() else " " for c in value)


def report(result):
    lines = ["Verdict: " + result["verdict"].replace("_", " "),
             "Disclosure location: " + result["disclosure_location"].replace("_", " "),
             "Widgets found: " + (str(len(result["widgets"])) if result["widgets"] else "none")]
    for w in result["widgets"]:
        lines.append("  - %s (%s): %s" % (w["widget"], w["where"], printable(w["evidence"])))
    if result["disclosures"]:
        lines.append("Disclosure matches:")
        for d in result["disclosures"]:
            where = d["location"].replace("_", " ")
            if "attribute" in d:
                where += " " + d["attribute"]
            lines.append('  - [%s] "%s"' % (where, printable(d["context"])))
    lines.append(result["disclaimer"])
    return "\n".join(lines)


class Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse defaults to 2, which means something else here
        self.print_usage(sys.stderr)
        self.exit(EXIT_ERROR, "%s: error: %s\n" % (self.prog, message))


def main(argv=None):
    ap = Parser(description="Check a page for a visible AI chatbot disclosure.",
                epilog="Exit codes: 0 visible disclosure, 2 widget but no visible disclosure, "
                       "3 neither, 1 usage or fetch error. " + DISCLAIMER)
    ap.add_argument("file", nargs="?", help="HTML file to check")
    ap.add_argument("--url", help="fetch and check this http(s) URL")
    ap.add_argument("--json", action="store_true", help="print JSON")
    args = ap.parse_args(argv)
    if (args.file is None) == (args.url is None):
        ap.error("give exactly one of FILE or --url")
    try:
        if args.url is not None:
            html = fetch(args.url)
        else:
            with open(args.file, "rb") as handle:
                html = decode(read_limited(handle))
        result = analyze(html)
    except Exception as exc:  # any failure must exit 1, never look like a verdict
        print("error: %s" % printable(str(exc)), file=sys.stderr)
        return EXIT_ERROR
    print(json.dumps(result, indent=2) if args.json else report(result))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
