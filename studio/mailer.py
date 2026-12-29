"""Envoi d'e-mails par SMTP (n'importe quel fournisseur). STUDIO_MAIL=console : affiche au lieu d'envoyer, pour les essais."""
from __future__ import annotations
import os, smtplib, ssl, threading
from email.message import EmailMessage

NAME = "Gbedidi"


def ready(): return os.environ.get("STUDIO_MAIL") == "console" or bool(os.environ.get("SMTP_HOST") and os.environ.get("MAIL_FROM"))


def _send(m):
    try:
        port = int(os.environ.get("SMTP_PORT", 587)); ctx = ssl.create_default_context()
        with (smtplib.SMTP_SSL(os.environ["SMTP_HOST"], port, context=ctx, timeout=20) if port == 465 else smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=20)) as s:
            if port != 465: s.starttls(context=ctx)
            if os.environ.get("SMTP_USER"): s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            s.send_message(m)
    except Exception as e: print(f'{{"securite": "email_echec", "erreur": "{type(e).__name__}"}}', flush=True)


def send(to, subject, text):
    m = EmailMessage(); m["To"], m["From"], m["Subject"] = to, os.environ.get("MAIL_FROM", "studio@localhost"), f"{NAME} : {subject}"; m.set_content(text + f"\n\n{NAME}, studio vocal\n")
    if os.environ.get("STUDIO_MAIL") == "console": print(f"--- e-mail à {to}\n{text}\n---", flush=True); OUTBOX.append((to, subject, text)); del OUTBOX[:-50]; return
    threading.Thread(target=_send, args=(m,), daemon=False).start()          # la durée d'envoi ne doit pas révéler si un compte existe


OUTBOX = []
