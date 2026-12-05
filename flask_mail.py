# Lightweight Flask-Mail compatibility module
class Mail:
    def __init__(self, app=None):
        self.app = app
        if app is not None:
            self.init_app(app)

    def init_app(self, app):
        pass

    def send(self, message):
        pass

class Message:
    def __init__(self, subject="", recipients=None, body="", html=None, sender=None):
        self.subject = subject
        self.recipients = recipients or []
        self.body = body
        self.html = html
        self.sender = sender

