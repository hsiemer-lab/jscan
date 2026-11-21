"""Premium HTML frame for single-purpose system mails (invitations, password links, approvals).

Table layout with inline styles, so Outlook, Gmail and Apple Mail show the same design as the Monday
mail: dark green header, a personal text, one clear button, a small facts box. Every mail also has a
plain-text part (built by the caller).
"""
from html import escape

INK, MUTED, LINE, PAPER, ACCENT = "#1f2a24", "#6b7268", "#e6e3d9", "#f6f4ee", "#9d2a1e"
FONT = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;"


def premium(eyebrow: str, headline: str, paragraphs: list[str], button: str, link: str,
            facts: list[tuple[str, str]] = (), note: str = "", footer: str = "") -> str:
    body = "".join(f'<p style="margin:0 0 14px;font-size:15px;line-height:1.55;color:{INK}">{escape(p)}</p>' for p in paragraphs)
    facts_html = ""
    if facts:
        rows = "".join(
            f'<tr><td style="padding:8px 0;border-top:1px solid {LINE};{FONT}font-size:12px;color:{MUTED};text-transform:uppercase;'
            f'letter-spacing:.06em;width:38%" valign="top">{escape(label)}</td>'
            f'<td style="padding:8px 0;border-top:1px solid {LINE};{FONT}font-size:14px;color:{INK};font-weight:600">{escape(value)}</td></tr>'
            for label, value in facts if value)
        facts_html = (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER};'
                      f'border-radius:12px;margin:8px 0 6px"><tr><td style="padding:6px 18px 8px">'
                      f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows}</table></td></tr></table>')
    return (
        '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        f'<body style="margin:0;padding:0;background:{PAPER}">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER}"><tr><td align="center" style="padding:28px 12px">'
        '<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%">'
        '<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background:#202c26;background-image:linear-gradient(130deg,#202c26,#354435);border-radius:16px 16px 0 0">'
        f'<tr><td style="padding:28px 30px 26px;{FONT}">'
        f'<div style="font-size:12px;letter-spacing:.18em;color:#cfd8c9;font-weight:700">{escape(eyebrow)}</div>'
        f'<div style="font-size:26px;line-height:1.25;font-weight:800;color:#ffffff;margin-top:12px">{escape(headline)}</div>'
        '</td></tr></table></td></tr>'
        f'<tr><td style="background:#ffffff;border:1px solid {LINE};border-top:0;border-radius:0 0 16px 16px;padding:28px 30px 30px;{FONT}">'
        + body +
        f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:22px 0 22px"><tr><td style="background:{ACCENT};border-radius:10px">'
        f'<a href="{escape(link)}" style="display:inline-block;padding:14px 26px;{FONT}font-size:15px;font-weight:700;color:#ffffff;'
        f'text-decoration:none">{escape(button)} →</a></td></tr></table>'
        + facts_html
        + (f'<p style="margin:16px 0 0;font-size:12px;line-height:1.5;color:{MUTED}">{escape(note)}</p>' if note else "")
        + (f'<p style="margin:8px 0 0;font-size:12px;line-height:1.5;color:{MUTED};word-break:break-all">{escape(link)}</p>')
        + '</td></tr>'
        + (f'<tr><td style="padding:18px 30px 0;{FONT}font-size:12px;line-height:1.5;color:{MUTED};text-align:center">{escape(footer)}</td></tr>'
           if footer else "")
        + '</table></td></tr></table></body></html>')
