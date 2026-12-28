import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import checker

ROOT = Path(__file__).resolve().parent
SAMPLES = {"none": "widget-no-disclosure", "visible": "widget-visible-disclosure",
           "policy": "policy-link-only"}
CHAT = '<script src="https://client.crisp.chat/l.js"></script>'

# html, verdict, disclosure location
CASES = [
    (CHAT + "<p>You are chatting with an <b>AI</b></p>", "visible_disclosure", "visible_text"),
    ("<p>You&rsquo;re talking<br>to a bot.</p>", "visible_disclosure", "visible_text"),
    ("<p>Stai chattando con un&#8217;intelligenza artificiale</p>", "visible_disclosure", "visible_text"),
    ("<p>Assistente IA</p>", "visible_disclosure", "visible_text"),
    ("<p>Un assistente ai clienti e un assistente ai nostri corsi</p>", "no_widget_no_visible_disclosure", "none"),
    ("<p>This is not an AI assistant.</p>", "no_widget_no_visible_disclosure", "none"),
    ("<div>Meet our AI</div><div>Assistant manager wanted</div>", "no_widget_no_visible_disclosure", "none"),
    ('<div hidden>AI assistant</div><p style="display: none">AI chatbot</p>' + CHAT,
     "widget_without_visible_disclosure", "none"),
    ("<p hidden>x<div>AI assistant</div>", "visible_disclosure", "visible_text"),
    ("<!-- AI assistant --><title>AI assistant</title><style>.a{content:'AI assistant'}</style>",
     "no_widget_no_visible_disclosure", "none"),
    ('<a href="/help">AI assistant</a>', "visible_disclosure", "visible_text"),
    ('<a href="/x">AI assistant privacy notice</a>' + CHAT,
     "widget_without_visible_disclosure", "policy_link"),
    ('<a href="/privacy">AI assistant</a><p>AI assistant</p>', "visible_disclosure", "visible_text"),
]


class CoreCases(unittest.TestCase):
    def check(self, name):
        return checker.analyze((ROOT / "examples" / (name + ".html")).read_text("utf-8"))

    def test_widget_without_disclosure(self):
        result = self.check("widget-no-disclosure")
        self.assertEqual(result["exit_code"], 2)
        self.assertEqual(result["disclosure_location"], "none")
        self.assertEqual([w["widget"] for w in result["widgets"]], ["Intercom"])

    def test_widget_with_visible_disclosure(self):
        result = self.check("widget-visible-disclosure")
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual([w["widget"] for w in result["widgets"]], ["Crisp"])
        self.assertEqual(len(result["disclosures"]), 2)

    def test_policy_link_only(self):
        result = self.check("policy-link-only")
        self.assertEqual(result["exit_code"], 2)
        self.assertEqual(result["disclosure_location"], "policy_link")

    def test_aria_and_title_only_do_not_count(self):
        result = checker.analyze(CHAT + '<button aria-label="Chat with our AI assistant" '
                                        'title="Automated assistant">?</button>')
        self.assertEqual(result["exit_code"], 2)
        self.assertEqual(result["disclosure_location"], "attribute")
        self.assertEqual([d["attribute"] for d in result["disclosures"]], ["aria-label", "title"])


class Behaviour(unittest.TestCase):
    def test_cases(self):
        for html, verdict, location in CASES:
            with self.subTest(html=html):
                result = checker.analyze(html)
                self.assertEqual((result["verdict"], result["disclosure_location"]), (verdict, location))

    def test_every_widget_by_url_and_nothing_by_plain_link(self):
        for name, (hosts, _) in checker.WIDGETS.items():
            for host in hosts:
                with self.subTest(host=host):
                    found = checker.analyze('<script src="//%s/x.js"></script>' % host)["widgets"]
                    self.assertIn(name, [w["widget"] for w in found])
                    link = '<a href="https://%s/">vendor</a>' % host
                    self.assertEqual(checker.analyze(link)["widgets"], [])

    def test_lookalike_url_and_json_script_ignored(self):
        html = ('<script src="https://example.com/?u=embed.tawk.to"></script>'
                '<script type="application/ld+json">{"x":"Tawk_API"}</script>')
        self.assertEqual(checker.analyze(html)["widgets"], [])


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "checker.py"), *args],
                              capture_output=True, text=True, cwd=ROOT)

    def test_exit_codes(self):
        expected = {"widget-no-disclosure": 2, "widget-visible-disclosure": 0, "policy-link-only": 2}
        for name, code in expected.items():
            self.assertEqual(self.run_cli("examples/%s.html" % name).returncode, code, name)
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "plain.html"
            page.write_text("<p>Opening hours</p>", "utf-8")
            self.assertEqual(self.run_cli(str(page)).returncode, 3)

    def test_json(self):
        done = self.run_cli("examples/policy-link-only.html", "--json")
        self.assertEqual(json.loads(done.stdout)["disclosure_location"], "policy_link")

    def test_errors_exit_1(self):
        for args in ([], ["missing.html"], ["--bogus"], ["--url", "file:///etc/hostname"],
                     ["--url", "not a url"], ["a.html", "--url", "http://localhost"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_cli(*args).returncode, 1)


class BrowserPage(unittest.TestCase):
    page = (ROOT / "index.html").read_text("utf-8")

    def test_samples_match_examples(self):
        for key, name in SAMPLES.items():
            body = re.search(r'id="sample-%s">(.*?)</script>' % key, self.page, re.S).group(1)
            self.assertEqual(body.replace("<\\/script>", "</script>"),
                             (ROOT / "examples" / (name + ".html")).read_text("utf-8"), key)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_javascript_agrees_with_python(self):
        source = re.search(r'<script id="analyzer">(.*?)</script>', self.page, re.S)
        inputs = [case[0] for case in CASES]
        inputs += [p.read_text("utf-8") for p in sorted((ROOT / "examples").glob("*.html"))]
        inputs.append(CHAT + '<img title="AI assistant"><script>Intercom("boot")</script>')
        program = source.group(1) + (
            "\nconst input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
            "\nconsole.log(JSON.stringify(input.map(analyze)));")
        done = subprocess.run(["node", "-e", program], input=json.dumps(inputs),
                              capture_output=True, text=True, check=True)
        for html, from_js in zip(inputs, json.loads(done.stdout)):
            with self.subTest(html=html):
                from_py = checker.analyze(html)
                self.assertEqual(from_js, {k: from_py[k] for k in from_js})


if __name__ == "__main__":
    unittest.main()
