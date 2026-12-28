# ai-disclosure-checker

A page can load a chat widget and never tell the visitor that a machine may be answering, or mention it only inside a terms link or a screen-reader label. This tool checks a page's HTML and reports which of these it sees.

> **Heuristic only. This is not legal advice and not a compliance certification.** A passing result does not mean a page meets any law, and a failing result does not mean it breaks one.

## Usage

Requires Python 3, standard library only.

```sh
python3 checker.py examples/widget-no-disclosure.html
python3 checker.py page.html --json
python3 checker.py --url https://example.com/
```

| Exit code | Meaning |
|---|---|
| 0 | Disclosure found in visible text (with or without a known widget) |
| 2 | Known widget found, no visible disclosure |
| 3 | No known widget and no visible disclosure |
| 1 | Usage, file or fetch error |

The disclosure location is one of:

- `visible_text`: in page text, including ordinary (non-policy) links.
- `policy_link`: only in the text of links that look like privacy, terms, policy, cookie or legal links. Does not count as visible.
- `attribute`: only in `aria-label` or `title`. Does not count as visible.
- `none`: no phrase matched.

The location shows the strongest match in the order above. Every match is listed separately in the output.

Widgets detected: Intercom, Drift, Crisp, Tawk.to, Zendesk, Chatwoot, Tidio, HubSpot, LiveChat, Freshchat. They are matched by hostname in `script src`/`href` and `link href`, and by signature in inline scripts.

Phrases are matched in English and Italian, for example "you are chatting with an AI", "AI assistant", "automated assistant" and "stai parlando con un assistente AI". The full list is `PATTERNS` in `checker.py`.

## Browser version

Open `index.html`, paste HTML or load one of the three demo data samples, and press **Check**. It is a single file with no external requests. It has its own JavaScript port of the rules; the tests compare it with the Python version when Node is installed. The two parsers can still differ on malformed HTML.

## Limits

- **Static HTML only.** No JavaScript is run. Widgets injected by a tag manager or bundle, and greetings shown inside the chat window, are not seen. To check what a browser renders, save the rendered DOM and check that file.
- **"Visible" is approximate.** Only `hidden`, inline `display:none` / `visibility:hidden`, and non-rendered elements are excluded. CSS classes, stylesheets, colour, size and position are not evaluated.
- **Phrases are not meaning.** "We are hiring an AI assistant developer" matches. An unusual wording of a real disclosure does not. Only simple negations ("not an AI assistant") are skipped.
- **A widget is not necessarily an AI chatbot.** It may be staffed by people. HubSpot's `hs-scripts.com` loader is also used for analytics without chat.
- **Signatures are incomplete.** Self-hosted, proxied or renamed scripts can be missed, and a signature in a script comment or string still counts.
- **One page at a time.** Timing and placement of a disclosure are not assessed.
- `--url` fetches whatever address you give it, including local network addresses, and follows redirects. Do not expose it to untrusted input.

## Screenshots

![Widget found without a visible disclosure](docs/screenshot-no-disclosure.png)

![Visible disclosure found](docs/screenshot-disclosure.png)

## Tests

```sh
python3 -m unittest -v
```
