import os
import sys

# Ensure Anaconda DLLs and site-packages are available for numerical and image processing libraries
for _d in [r'D:\anoconda\Library\bin', r'D:\anoconda\Scripts', r'D:\anoconda\bin']:
    if os.path.exists(_d) and hasattr(os, 'add_dll_directory'):
        try:
            os.add_dll_directory(_d)
        except Exception:
            pass

_conda_site = r'D:\anoconda\Lib\site-packages'
if os.path.exists(_conda_site) and _conda_site not in sys.path:
    sys.path.append(_conda_site)

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))

from flask import * 
from public import public
from api import api
from doctor import doctor
from admin import admin
from laboratory import laboratory


import smtplib
from email.mime.text import MIMEText
from flask_mail import Mail

app=Flask(__name__) 
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'dev-secret-key')
app.config['MAIL_SERVER']='smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME', '')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD', '')
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USE_SSL'] = False

mail=Mail(app)

app.register_blueprint(public)
app.register_blueprint(api)
app.register_blueprint(doctor)
app.register_blueprint(admin)
app.register_blueprint(laboratory)

if __name__ == '__main__':
    print("Starting Flask application on http://localhost:5009 ...")
    app.run(debug=True, host='0.0.0.0', port=5009)

