"""The weekly consensus email: the top of the snapshot page, as HTML an inbox will render.

consensus.bluemagicai.com is the snapshot (consensus_page). This is the short version that
goes to the consensus mailing list once a week, when a new week goes live: the bottom line,
the call on each asset, what is driving the story and the herd as one trader, then a link to
the full page for the rest. The detail sections (agreement charts, camp by camp, every
score) stay on the page; an email that tried to carry them would be a long scroll that
renders differently in every client.

What is shown comes from the same week file the page renders, read with the page's own
helpers (`consensus_page.load`, `weeks`, `week_label`, `_tone`), so the two cannot
disagree about which week is newest or how a call is coloured. What is decided here is only
what an inbox forces, the same rules as crowd_email:

* **Inline styles and bgcolor attributes,** both, because Gmail strips <style> blocks and
  some clients honour only one of the two.
* **Solid colours only.** Outlook on Windows drops rgba(), so the page's translucent rule
  lines are composited onto the background here.
* **Dark, like the page.** A client in dark mode leaves an already-dark design alone.
* **Coloured text, not drawn dots,** for the page's 🟢 🔴 markers: the page swaps them for
  small CSS dots, which no inbox renders, and the bare emoji are the brightest thing in a
  dark email. The marker is dropped and the cell is coloured green or red instead.
* **No images,** so nothing waits behind a "display images" click.

Sending lives in `subscribers` (the list, its tokens, the fan-out) and
`scripts/send_consensus_email.py` (once per week, after the publish cron).
"""
from __future__ import annotations

import dataclasses
import html
import re
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import consensus_page as cp

#: The public site. Each email links to its own week's file (consensus_page writes a
#: week-<date>.html for the newest week too), so an old email still opens the week it
#: describes after newer weeks have taken index.html.
SITE_URL = "https://consensus.bluemagicai.com"

PAGE, SURFACE = "#0d1013", "#151a1e"
INK, INK_2, MUTED = "#eef2f5", "#b6bfc8", "#7f8993"
#: The page's rgba(255,255,255,0.09) line, composited onto SURFACE.
LINE = "#2b2f33"
#: The page's ticker blue (sentiment_static.TICKER_COLOR, the Solarized blue).
ACCENT = "#268bd2"
POS, NEG = cp.POS, cp.NEG

FONT = "-apple-system, 'Segoe UI', Roboto, Arial, Helvetica, sans-serif"

#: Markers the page draws as dots or icons; dropped from the email's cells (see above).
_MARKERS = re.compile(r"[\U0001F534\U0001F7E0-\U0001F7EB\u2696\uFE0F]")


@dataclasses.dataclass(frozen=True)
class Edition:
    """One week's email, built once and sent to every recipient (only the unsubscribe
    link differs per person, and build_message adds it)."""
    week: str
    subject: str
    url: str
    preheader: str
    body_html: str
    body_text: str


def week_url(week):
    return f"{SITE_URL}/week-{week}.html"


def _e(text):
    return html.escape(str(text), quote=True)


def _clean(text):
    """A cell without the page's dot markers and the ⚖️ split icon."""
    return re.sub(r"\s{2,}", " ", _MARKERS.sub("", str(text))).strip()


def _colour(text):
    tone = cp._tone(text)
    if not tone:
        low = str(text).lower()
        tone = "pos" if "bullish" in low else "neg" if "bearish" in low else ""
        if "split" in low:
            tone = ""
    return POS if tone == "pos" else NEG if tone == "neg" else INK_2


def _h2(text):
    return (f'<h2 style="margin:0 0 8px;font-family:{FONT};font-size:16px;font-weight:600;'
            f'color:{INK};">{_e(text)}</h2>')


def _sub(text):
    return (f'<p style="margin:0 0 10px;font-family:{FONT};font-size:13px;line-height:1.45;'
            f'color:{INK_2};">{_e(text)}</p>') if text else ""


def _card(inner, accent=None):
    border = f"border-left:3px solid {accent};" if accent else ""
    return (f'<tr><td style="padding:0 0 12px;">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'bgcolor="{SURFACE}" style="background:{SURFACE};border:1px solid {LINE};'
            f'border-radius:8px;{border}"><tr><td style="padding:14px 16px;">{inner}'
            f'</td></tr></table></td></tr>')


def _table(columns, rows, coloured=(), strong=(0,)):
    """A plain table: muted uppercase heads, rule lines, the `coloured` columns tinted by
    their call and the `strong` columns in bright ink."""
    th = "".join(
        f'<th align="left" style="padding:5px 8px 5px 0;border-bottom:1px solid {LINE};'
        f'font-family:{FONT};font-size:11px;font-weight:600;letter-spacing:.04em;'
        f'text-transform:uppercase;color:{MUTED};">{_e(c)}</th>' for c in columns)
    body = []
    for row in rows:
        tds = []
        for i, cell in enumerate(row):
            text = _clean(cell)
            colour = _colour(cell) if i in coloured else INK if i in strong else INK_2
            weight = "600" if i in strong else "400"
            tds.append(f'<td valign="top" style="padding:6px 8px 6px 0;border-bottom:1px solid '
                       f'{LINE};font-family:{FONT};font-size:13px;line-height:1.4;'
                       f'font-weight:{weight};color:{colour};">{_e(text)}</td>')
        body.append(f"<tr>{''.join(tds)}</tr>")
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="border-collapse:collapse;"><tr>{th}</tr>{"".join(body)}</table>')


def _pick(table, wanted):
    """(columns, rows) with only the `wanted` columns that the table has, in that order."""
    cols = table.get("columns", [])
    idx = [cols.index(c) for c in wanted if c in cols]
    return ([cols[i] for i in idx],
            [[r[i] if i < len(r) else "" for i in idx] for r in table.get("rows", [])])


def _calls(doc):
    sb = doc.get("scoreboard")
    if not sb:
        return "", []
    cols, rows = _pick(sb, ("Asset", "Consensus call", "Agreement"))
    html_ = _card(_h2("The call on each asset")
                  + _sub("Agreement is the share of voices on the majority side: High, "
                         "Medium, or Low when the crowd is split.")
                  + _table(cols, rows, coloured=(1,)))
    text = ["THE CALL ON EACH ASSET"] + [f"  {_clean(r[0])}: {_clean(r[1])}"
                                         + (f" ({_clean(r[2])} agreement)" if len(r) > 2 else "")
                                         for r in rows]
    return html_, text


def _drivers(doc):
    d = doc.get("drivers")
    if not d or not d.get("table"):
        return "", []
    cols, rows = _pick(d["table"], ("Driver", "How the crowd is reacting"))
    html_ = _card(_h2("What's driving the story") + _table(cols, rows))
    text = ["WHAT'S DRIVING THE STORY"] + [f"  {_clean(r[0])}: {_clean(r[1])}" for r in rows]
    return html_, text


def _herd(doc):
    h = doc.get("herd_trader")
    if not h or not h.get("table"):
        return "", []
    cols, rows = _pick(h["table"], ("Position", "Size", "Conviction"))
    html_ = _card(_h2("If the herd were one trader") + _sub(h.get("summary"))
                  + _table(cols, rows, coloured=(0,)))
    text = ["IF THE HERD WERE ONE TRADER"] + ([f"  {h['summary']}"] if h.get("summary") else [])
    text += [f"  {_clean(r[0])}" + (f" ({', '.join(_clean(c) for c in r[1:] if c)})"
                                    if len(r) > 1 else "") for r in rows]
    return html_, text


def _catalysts(doc):
    items = doc.get("catalysts") or []
    if not items:
        return "", []
    lis = "".join(f'<li style="margin:0 0 4px;">{_e(i)}</li>' for i in items)
    html_ = _card(_h2("Catalysts ahead")
                  + f'<ul style="margin:0;padding-left:18px;font-family:{FONT};font-size:13px;'
                    f'line-height:1.45;color:{INK_2};">{lis}</ul>')
    return html_, ["CATALYSTS AHEAD"] + [f"  - {i}" for i in items]


def _preheader(text, limit=140):
    """The inbox preview line: the bottom line's first sentence, cut at a word."""
    first = re.split(r"(?<=[.!?])\s", str(text).strip(), maxsplit=1)[0]
    if len(first) <= limit:
        return first
    return first[:limit].rsplit(" ", 1)[0] + "…"


def edition(week=None):
    """The email for `week` (default the newest in consensus/). Raises LookupError when
    there is no such week, so a caller never mails an empty edition."""
    all_weeks = cp.weeks()
    week = week or (all_weeks[0] if all_weeks else None)
    if not week or week not in all_weeks:
        raise LookupError(f"consensus email: no week {week!r} in {cp.data_dir()}")
    doc = cp.load(week)
    label = cp.week_label(week).split(" – ")[0]  # "Week 51"
    period = doc.get("period") or cp._pretty(week)
    url = week_url(week)

    sections = [_calls(doc), _drivers(doc), _herd(doc), _catalysts(doc)]
    button = (f'<tr><td align="center" style="padding:6px 0 18px;">'
              f'<a href="{_e(url)}" style="display:inline-block;padding:11px 22px;'
              f'background:{ACCENT};border-radius:6px;font-family:{FONT};font-size:14px;'
              f'font-weight:600;color:#ffffff;text-decoration:none;">'
              f'Read the full snapshot &rarr;</a></td></tr>')
    header = (f'<tr><td style="padding:4px 0 14px;">'
              f'<div style="font-family:{FONT};font-size:11px;letter-spacing:.06em;'
              f'text-transform:uppercase;color:{MUTED};">{_e(label)} · {_e(period)}</div>'
              f'<div style="margin-top:4px;font-family:{FONT};font-size:22px;font-weight:700;'
              f'color:{INK};"><span style="color:{ACCENT};">Consensus</span> what the herd '
              f'thinks</div></td></tr>')
    bottom = _card(_h2("Bottom line")
                   + f'<p style="margin:0;font-family:{FONT};font-size:15px;line-height:1.55;'
                     f'color:{INK};">{_e(doc["bottom_line"])}</p>', accent=ACCENT)
    body_html = (header + bottom + "".join(h for h, _ in sections) + button)

    text = [f"Consensus: what the herd thinks", f"{label} · {period}", "",
            "BOTTOM LINE", doc["bottom_line"], ""]
    for _, lines in sections:
        if lines:
            text += lines + [""]
    text += [f"Read the full snapshot: {url}"]
    return Edition(week=week, subject=f"Consensus snapshot: {label} ({period})", url=url,
                   preheader=_preheader(doc["bottom_line"]), body_html=body_html,
                   body_text="\n".join(text))


def _footer(unsubscribe_url):
    unsub = (f' · <a href="{_e(unsubscribe_url)}" style="color:{INK_2};">Unsubscribe</a>'
             if unsubscribe_url else "")
    return (f'<tr><td style="padding:4px 0 0;border-top:1px solid {LINE};font-family:{FONT};'
            f'font-size:11px;line-height:1.5;color:{MUTED};">'
            f'<p style="margin:8px 0 0;">Stances are scored by Claude from what each source said '
            f'this week. This email describes what others think; it is not advice.</p>'
            f'<p style="margin:6px 0 0;"><a href="{SITE_URL}/" style="color:{INK_2};">'
            f'consensus.bluemagicai.com</a> · <a href="{cp.SUBSCRIBE_URL}" '
            f'style="color:{INK_2};">Forwarded this? Subscribe</a>{unsub}</p></td></tr>')


def render_html(ed, unsubscribe_url=None):
    """The whole HTML document for one recipient."""
    pre = (f'<div style="display:none;max-height:0;overflow:hidden;mso-hide:all;">'
           f'{_e(ed.preheader)}</div>')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="color-scheme" content="dark"><title>{_e(ed.subject)}</title></head>'
            f'<body style="margin:0;padding:0;background:{PAGE};" bgcolor="{PAGE}">{pre}'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'bgcolor="{PAGE}" style="background:{PAGE};"><tr><td align="center" '
            f'style="padding:20px 12px;"><table role="presentation" width="100%" '
            f'cellpadding="0" cellspacing="0" style="max-width:640px;">'
            f'{ed.body_html}{_footer(unsubscribe_url)}</table></td></tr></table></body></html>')


def build_message(ed, sender, to, unsubscribe_url=None):
    """The MIME message for one recipient: text and HTML alternatives, and a
    List-Unsubscribe header when there is a link (Gmail and Apple Mail show it as a
    button beside the sender)."""
    msg = MIMEMultipart("alternative")
    msg["Subject"] = ed.subject
    msg["From"] = sender
    msg["To"] = to
    text = ed.body_text + (f"\n\nUnsubscribe: {unsubscribe_url}" if unsubscribe_url else "")
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(render_html(ed, unsubscribe_url), "html", "utf-8"))
    if unsubscribe_url:
        msg["List-Unsubscribe"] = f"<{unsubscribe_url}>"
    return msg
