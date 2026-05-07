from flask import current_app


def send_email(to_email, subject, html_body):
    # In local mode we print email content to console, production can swap this service.
    if not current_app.config.get('MAIL_USERNAME'):
        print('\n=== Tayno Email (dev mode) ===')
        print(f'To: {to_email}')
        print(f'Subject: {subject}')
        print(html_body)
        print('=== End Email ===\n')
        return

    # Placeholder for real SMTP integration.
    # In production you can wire Flask-Mail / SMTP provider here.
    print(f'SMTP configured for {to_email}, implement provider adapter if needed.')

