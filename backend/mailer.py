# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
mailer.py - branded invitation / password-reset e-mails (University of Layyah look, logo embedded in the mail).
SMTP settings come from Settings -> E-mail (the same ones the daily report uses); UGV_SMTP_* variables are the fallback.
If no SMTP server is configured nothing is sent: send() says so and the caller shows the link to the administrator.
"""
import html
import os
import smtplib
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

import config
import database

LOGO = os.path.join(config.BASE_DIR, "frontend", "assets", "brand", "ul-logo-256.png")
ROLE_LABEL = {"Admin": "Administrator", "Guard": "Security Guard"}


def smtp_settings() -> dict:
    s = database.get_settings()
    host = s.get("smtp_host") or config.SMTP_HOST
    return {"host": host, "port": int(s.get("smtp_port") or config.SMTP_PORT or 587),
            "user": s.get("smtp_user") or config.SMTP_USER, "password": s.get("smtp_pass") or config.SMTP_PASS,
            "from": s.get("smtp_from") or config.SMTP_FROM or s.get("smtp_user") or config.SMTP_USER}


def is_configured() -> bool:
    c = smtp_settings()
    return bool(c["host"] and c["from"])


def _frame(title: str, lead: str, rows, button_text: str, link: str, footer: str) -> str:
    e = html.escape
    rows_html = "".join(f'<tr><td style="padding:6px 0;color:#6B6B6B;font-size:13px;width:110px">{e(k)}</td>'
                        f'<td style="padding:6px 0;color:#242424;font-size:14px;font-weight:bold">{e(v)}</td></tr>' for k, v in rows)
    return f"""<!doctype html><html><body style="margin:0;background:#242424;padding:24px 12px;font-family:Arial,Helvetica,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center">
<table role="presentation" width="520" cellspacing="0" cellpadding="0" style="max-width:520px;width:100%">
<tr><td align="center" style="padding-bottom:14px"><table role="presentation"><tr>
<td style="background:#fff;border-radius:10px;padding:6px"><img src="cid:ullogo" width="56" height="56" alt="University of Layyah" style="display:block"></td>
<td style="padding-left:12px;color:#fff;font-size:20px;font-weight:bold;line-height:1.1">NPRS<br><span style="font-size:12px;font-weight:normal;color:#d9d9d9">Vehicle Access Logging</span></td></tr></table></td></tr>
<tr><td style="background:#fff;border-radius:14px;padding:28px 28px 22px;border-top:5px solid #FC9414">
<h1 style="margin:0 0 6px;font-family:Georgia,serif;font-size:26px;color:#242424">{e(title)}</h1>
<p style="margin:0 0 18px;font-size:14px;line-height:1.5;color:#4A4A4A">{lead}</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-top:1px solid #D9D9D9;border-bottom:1px solid #D9D9D9;margin-bottom:22px">{rows_html}</table>
<p style="margin:0 0 20px;text-align:center"><a href="{e(link)}" style="display:inline-block;background:#0C9454;color:#fff;text-decoration:none;font-weight:bold;font-size:15px;padding:13px 30px;border-radius:10px">{e(button_text)}</a></p>
<p style="margin:0 0 6px;font-size:12px;color:#6B6B6B">If the button does not work, copy this address into your browser:</p>
<p style="margin:0 0 18px;font-size:12px;color:#0C9454;word-break:break-all">{e(link)}</p>
<p style="margin:0;font-size:12px;line-height:1.5;color:#6B6B6B;background:#EFEFEF;border-radius:8px;padding:10px 12px">{footer}</p>
</td></tr>
<tr><td align="center" style="padding-top:14px;color:#b5b5b5;font-size:11px">University of Layyah &middot; Number Plate Recognition System</td></tr>
</table></td></tr></table></body></html>"""


def invite_message(name, role, link, hours, inviter):
    label = ROLE_LABEL.get(role, role)
    text = (f"University of Layyah - NPRS\n\nHello {name},\n\n{inviter} has invited you to the University Gate Number Plate "
            f"Recognition System as {label}.\n\nActivate your account and choose your password here:\n{link}\n\n"
            f"The link works once and expires in {hours} hours. If you did not expect this invitation, ignore this e-mail.\n")
    body = _frame("You are invited", f"Hello {html.escape(name)}, {html.escape(inviter)} has invited you to the University Gate "
                  "Number Plate Recognition System (NPRS).",
                  [("Role", label), ("Invited by", inviter), ("Valid for", f"{hours} hours, one use")],
                  "Activate my account", link,
                  "The link can be used once. Your role is set by the administrator and cannot be changed by signing in. "
                  "If you did not expect this invitation, ignore this e-mail.")
    return "You are invited to the University of Layyah NPRS", text, body


def reset_message(name, link, minutes):
    text = (f"University of Layyah - NPRS\n\nHello {name},\n\nUse this link to choose a new password:\n{link}\n\n"
            f"It works once and expires in {minutes} minutes. If you did not ask for it, ignore this e-mail.\n")
    body = _frame("Reset your password", f"Hello {html.escape(name)}, we received a request to reset your NPRS password.",
                  [("Valid for", f"{minutes} minutes, one use")], "Choose a new password", link,
                  "If you did not ask for this, ignore the e-mail: your password stays the same.")
    return "Reset your NPRS password", text, body


def send(to: str, subject: str, text: str, html_body: str):
    """-> (True, "") or (False, reason). Never raises."""
    c = smtp_settings()
    if not (c["host"] and c["from"]):
        return False, "E-mail (SMTP) is not configured: set it in Settings -> E-mail or in ugv.env"
    try:
        root = MIMEMultipart("related")
        root["Subject"], root["To"] = subject, to
        root["From"] = formataddr(("University of Layyah NPRS", c["from"])) if "<" not in c["from"] else c["from"]
        alt = MIMEMultipart("alternative")
        alt.attach(MIMEText(text, "plain", "utf-8"))
        alt.attach(MIMEText(html_body, "html", "utf-8"))
        root.attach(alt)
        if os.path.isfile(LOGO):
            with open(LOGO, "rb") as f:
                img = MIMEImage(f.read(), "png")
            img.add_header("Content-ID", "<ullogo>")
            img.add_header("Content-Disposition", "inline", filename="ul-logo.png")
            root.attach(img)
        port = c["port"]
        server = smtplib.SMTP_SSL(c["host"], port, timeout=15) if port == 465 else smtplib.SMTP(c["host"], port, timeout=15)
        with server as s:
            if port != 465:
                s.starttls()
            if c["user"]:
                s.login(c["user"], c["password"])
            s.sendmail(c["from"], [to], root.as_string())
        return True, ""
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:160]}"
