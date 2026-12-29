"""Two invented Atlas pages for both the disposable web view and the offline sample."""

from base64 import b64encode
from hashlib import sha256

_SCRIPT = 'console.log("Atlas ready");console.warn("Sample dataset")'
SCRIPT_HASH = b64encode(sha256(_SCRIPT.encode()).digest()).decode("ascii")

HOME = "http://localhost:4173/"
REPORTS = HOME + "reports"

# No interpolation of client data. The offline frame gets the script-free document only.
_STYLE = """
*{box-sizing:border-box}
:root{color-scheme:light dark;--paper:#fbfcff;--fg:#151b2a;--sub:#637188;--line:#dde2ee;--ink:#5356da;--soft:#eceefd;--green:#12815c}
@media(prefers-color-scheme:dark){
:root{--paper:#101115;--fg:#ebedf5;--sub:#979eb1;--line:#262832;--ink:#a2a3ff;--soft:#22243c;--green:#6dd9af}}
body{margin:0 auto;overflow:hidden;font:14px/1.4 system-ui,sans-serif;color:var(--fg);background:var(--paper);font-variant-numeric:tabular-nums}
nav{display:flex;align-items:center;height:52px;padding:0 20px;border-bottom:1px solid var(--line);gap:10px}
nav strong{font-size:17px;letter-spacing:-.7px}nav i{width:18px;height:18px;background:var(--ink);border-radius:5px;transform:rotate(15deg);box-shadow:inset 4px -4px 0 #0002}
nav span{margin-left:auto;color:var(--ink);font-weight:550;font-size:12px;background:var(--soft);border-radius:8px;padding:5px 10px}
main{padding:20px}
h1,h2,p{margin:0}h1{font-size:23px;line-height:32px;letter-spacing:-.8px}
p{font-size:12px;color:var(--sub);line-height:22px}
section{margin-top:20px;border:1px solid var(--line);border-radius:12px;padding:16px;height:232px}
h2{font-size:13px;font-weight:550}b{display:inline-block;font-size:26px;letter-spacing:-.9px;line-height:40px}
small{margin-left:10px;color:var(--green);font-size:13px}
svg{display:block;width:100%;height:118px;pointer-events:none;color:var(--ink);background:repeating-linear-gradient(0deg,var(--line),var(--line) 1px,transparent 1px,transparent 39px)}
aside{display:flex;justify-content:space-between;font-size:11px;color:var(--sub);padding-top:6px}
article{margin-top:24px}article h2{height:30px}
div{display:flex;align-items:center;gap:10px;height:46px;font-size:13px;border-top:1px solid var(--line)}
div em{margin-left:auto;font-style:normal;color:var(--sub)}
div i{width:8px;height:8px;border-radius:50%;background:var(--ink)}div:nth-child(3) i{background:var(--green)}div:nth-child(4) i{background:#e7ad55}
"""


def document(url: str) -> str:
    if url not in (HOME, REPORTS):
        raise ValueError("Unknown Atlas page")
    reports = url == REPORTS
    title, metric, total, change, next_page = (
        ("Reports", "Completed tasks", "128", "12%", "Overview") if reports
        else ("Project overview", "Active users", "2,486", "18%", "Reports")
    )
    path = ("M0 104L55 103L55 82L140 82L140 60L210 60L210 45L328 45L328 15L420 15" if reports
            else "M0 99L24 94L40 95L70 70L92 76L120 55L148 60L171 82L196 79L220 62L235 64L262 40L281 43L300 22L330 38L360 34L395 9L420 12")
    entries = ([("Design", "54"), ("Development", "43"), ("Research", "31")] if reports
               else [("Direct", "1,158"), ("Search", "856"), ("Referrals", "472")])
    rows = "".join(f'<div id="row-{i}"><i></i>{name}<em>{count}</em></div>' for i, (name, count) in enumerate(entries))
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Atlas</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{_STYLE}</style>
<nav id="menu"><i></i><strong>Atlas</strong><span>{next_page} &#8594;</span></nav>
<main><h1 id="summary">{title}</h1><p id="period">June 1 – 30, 2026</p>
<section id="trend"><h2>{metric}</h2><b>{total}</b><small>+{change}</small>
<svg viewBox="0 0 420 118" preserveAspectRatio="none" aria-hidden="true">
<defs><linearGradient id="tint" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".28"/>
<stop offset="1" stop-color="currentColor" stop-opacity=".01"/></linearGradient></defs>
<path d="{path}V118H0Z" fill="url(#tint)"/>
<path d="{path}" stroke="currentColor" vector-effect="non-scaling-stroke" stroke-linejoin="round" stroke-width="2.5" fill="none"/></svg>
<aside><span>Jun 1</span><span>Jun 10</span><span>Jun 20</span><span>Jun 30</span></aside></section>
<article id="breakdown"><h2>{'By team' if reports else 'Top sources'}</h2>{rows}</article></main></html>"""


def page(url: str) -> str:
    """The isolated browser alone runs these two fixed messages."""
    script = f"<script>{_SCRIPT}</script>"
    return document(url).replace("</html>", script + "</html>")
