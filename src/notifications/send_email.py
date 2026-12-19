import os
import smtplib
from email.message import EmailMessage

from dotenv import load_dotenv

load_dotenv()


def send_email(
    subject: str,
    body: str,
    recipient: str | None = None,
) -> None:
    """Send an email using Gmail SMTP.

    If recipient is omitted, use ALERT_EMAIL_TO for the existing
    global job digest.
    """
    sender = os.getenv("GMAIL_ADDRESS")
    password = os.getenv("GMAIL_APP_PASSWORD")
    recipient = recipient or os.getenv("ALERT_EMAIL_TO")

    if not sender or not password or not recipient:
        raise ValueError(
            "Missing GMAIL_ADDRESS, GMAIL_APP_PASSWORD, "
            "or email recipient."
        )

    message = EmailMessage()
    message["From"] = f"Job Alert Bot <{sender}>"
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(sender, password)
        smtp.send_message(message)

    print(f"Email sent successfully to {recipient}!")