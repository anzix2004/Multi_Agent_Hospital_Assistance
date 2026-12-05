import os
import uuid
import random
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from flask import * 
from database import * 
public=Blueprint('public',__name__)

@public.route('/') 
@public.route('/index.html')
def home():
    return render_template("home.html")

@public.route('/login',methods=['get','post'])
def login():
    if request.method == 'POST' or 'submit' in request.form:
        username = (request.form.get('uname') or request.form.get('username') or '').strip()
        password = (request.form.get('psw') or request.form.get('password') or '').strip()

        if username and password:
            session.clear()
            qry1="select * from login where username = '%s' and password = '%s'"%(username,password)
            res=select(qry1)


        if res:
            session['lid']=res[0]['login_id']

            if res[0]['user_type']=='user':
                u="SELECT * FROM users WHERE login_id='%s'"%( session['lid'])
                r=select(u)
                if r:
                    session['uid']=r[0]['user_id']
                return redirect(url_for('api.user_home'))

            if res[0]['user_type']=='admin':
                return redirect(url_for('admin.admin_home'))
            if res[0]['user_type']=='Laboratory':
                a="SELECT * FROM laboratory WHERE login_id='%s'"%(session['lid'])
                ree=select(a)
                print("ssssssssssssssssss",a)
                if ree:
                    session['llid']=ree[0]['laboratory_id']
                return redirect(url_for('laboratory.laboratoryhome'))

            if res[0]['user_type']=='Doctor':
                a="SELECT * FROM doctors WHERE login_id='%s'"%( session['lid'])
                re=select(a)
                if re:
                    session['did']=re[0]['doctor_id']
                return redirect(url_for('doctor.doctor_home'))
           
            if res[0]['user_type'] in ['Suspended', 'suspended']:
                d = select("SELECT * FROM doctors WHERE login_id='%s'" % res[0]['login_id'])
                if d:
                    return '''<script>alert("Your Doctor account has been suspended by hospital administration. Clinical access is revoked. Please contact administration.");window.location='/login'</script>'''
                l = select("SELECT * FROM laboratory WHERE login_id='%s'" % res[0]['login_id'])
                if l:
                    return '''<script>alert("Your Laboratory account has been suspended by hospital administration. Access is denied. Please contact support.");window.location='/login'</script>'''
                return '''<script>alert("Your account has been suspended by hospital administration. Access is denied.");window.location='/login'</script>'''

            if res[0]['user_type'] in ['Rejected', 'rejected']:
                return '''<script>alert("Your account registration was rejected by administration.");window.location='/login'</script>'''

            if res[0]['user_type'] in ['pending', 'Pending']:
                return '''<script>alert("You are not approved yet. Your registration is currently pending admin review.");window.location='/login'</script>'''
        else:
            return '''<script>alert("Invalid username or password");window.location='/login'</script>'''
    response = make_response(render_template('login.html'))
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache' 
    response.headers['Expires'] = '0' 
    return response

@public.route('/doctorreg', methods=['get', 'post']) 
@public.route('/doctor_register', methods=['get', 'post']) 
def doctorreg():
    if request.method == 'POST' or 'submit' in request.form:
        username = (request.form.get('uname') or request.form.get('username') or '').strip()
        password = (request.form.get('psw') or request.form.get('password') or '').strip()
        first_name = (request.form.get('fname') or request.form.get('first_name') or '').strip()
        last_name = (request.form.get('lname') or request.form.get('last_name') or '').strip()
        house_name = (request.form.get('hname') or request.form.get('house_name') or '').strip()
        place = (request.form.get('place') or '').strip()
        landmark = (request.form.get('lmark') or request.form.get('landmark') or '').strip()
        qualification = (request.form.get('qualification') or '').strip()
        phone = (request.form.get('phone') or '').strip()
        email = (request.form.get('email') or '').strip()

        if username and password:
            existing = select("SELECT * FROM login WHERE username='%s'" % username)
            if existing:
                return '''<script>alert("Username already taken! Please choose a different username.");window.location='/doctorreg'</script>'''
            
            # Profile photo
            image = request.files.get('image') or request.files.get('photo')
            path = "static/assets/img/doctors/doctors-1.jpg"
            if image and image.filename:
                path = "static/images/" + str(uuid.uuid4()) + image.filename
                image.save(path)

            # Medical License / Degree Certificate
            certificate = request.files.get('certificate') or request.files.get('license_cert')
            cert_path = path
            if certificate and certificate.filename:
                cert_path = "static/images/" + str(uuid.uuid4()) + certificate.filename
                certificate.save(cert_path)

            qry3 = "insert into login values(null,'%s','%s','pending')" % (username, password)
            res3 = insert(qry3)
            qry4 = "insert into doctors values(null,'%s','%s','%s','%s','%s','%s','%s','%s','%s','pending','%s','%s')" % (
                res3, first_name, last_name, house_name, place, landmark, qualification, phone, email, path, cert_path
            )
            res4 = insert(qry4) 
            if res4:
                return '''<script>alert("Registered Successfully! Your profile and medical license have been submitted for admin verification.");window.location='/login'</script>'''
    return render_template("doctors.html")

 
@public.route('/logout')
def logout():
    session.clear()
    return redirect('/')

def send_email(to_email, otp, subject="Confirm Your Registration"):
    print("\n" + "="*60)
    print(f"🔐 [OTP GENERATED] To: {to_email}")
    print(f"🔐 [OTP CODE]      --> {otp} <--")
    print("="*60 + "\n")

    try:
        mail_user = os.environ.get('MAIL_USERNAME', '')
        mail_pass = os.environ.get('MAIL_PASSWORD', '')
        if not mail_user or not mail_pass:
            print("Notice: MAIL_USERNAME/MAIL_PASSWORD not configured. OTP is available via console/screen.")
            return

        # Connect to Gmail SMTP server (short timeout so page doesn't hang if ISP blocks SMTP)
        gmail = smtplib.SMTP('smtp.gmail.com', 587, timeout=3)
        gmail.ehlo()
        gmail.starttls()
        gmail.login(mail_user, mail_pass)

        msg = MIMEMultipart()
        msg['From'] = mail_user
        msg['To'] = to_email
        msg['Subject'] = subject

        body = f'''
        Welcome to Our Platform!

        Thank you for your request. To complete your verification, please enter the following OTP:

        🔐 Your OTP: {otp}

        This code will expire in 5 minutes. If you didn’t request this, please ignore this email.

        Best regards,  
        The Hospital Team
        '''
        msg.attach(MIMEText(body, 'plain'))

        gmail.send_message(msg)
        gmail.quit()
        print(f"Confirmation email sent successfully to {to_email}.")

    except Exception as e:
        print(f"Notice: SMTP delivery failed (ISP/firewall blocking port 587). OTP is available via console/screen: {e}")


@public.route('/resend_otp')
def resend_otp():
    email = session.get('email')
    if not email:
        flash("Session expired. Please try registering or resetting again.")
        return redirect(url_for('public.user_reg'))
    
    new_otp = str(random.randint(100000, 999999))
    session['otp'] = new_otp
    try:
        send_email(email, new_otp, subject="Your Resent Verification OTP")
    except Exception as e:
        print(f"Notice: {e}")
    
    flash(f"A new OTP has been generated! (Code: {new_otp})")
    return redirect(url_for('public.verify_otp'))



@public.route('/user_reg', methods=['get', 'post']) 
@public.route('/user_register', methods=['get', 'post']) 
def user_reg():
    data = {}
    if 'submit' in request.form:
        username = request.form['uname']
        password = request.form['psw']
        first_name = request.form['fname']
        last_name = request.form['lname']
        house_name = request.form['hname']
        place = request.form['place']
        phone = request.form['phone']
        email = request.form['email']
        
        path = ""
        if 'image' in request.files and request.files['image'].filename:
            image = request.files['image']
            path = "static/images/" + str(uuid.uuid4()) + image.filename
            image.save(path)

        # Generate and store OTP in session
        otp = str(random.randint(100000, 999999))
        session['otp'] = otp
        session['email'] = email
        session['otp_purpose'] = 'registration'
        session['pending_user_reg'] = {
            'username': username,
            'password': password,
            'first_name': first_name,
            'last_name': last_name,
            'house_name': house_name,
            'place': place,
            'phone': phone,
            'email': email,
            'path': path
        }

        print(f"[OTP Registration] Generated OTP {otp} for {email}")

        try:
            send_email(email, otp, subject="Confirm Your Registration")
        except Exception as e:
            print(f"[OTP Registration] Email notice: {e}")

        return redirect(url_for('public.verify_otp'))

    return render_template('user_register.html')


@public.route('/forgot', methods=['GET', 'POST'])
def forgot():
    if request.method == 'POST':
        username = (request.form.get('uname') or request.form.get('email') or request.form.get('username') or '').strip()
        password = (request.form.get('password') or request.form.get('psw') or '').strip()
        
        if username and password:
            # Fetch login ID using provided email
            i = "SELECT login_id FROM users WHERE email='%s'" % (username)
            log = select(i)
            
            if log:
                loginid = log[0]['login_id']
                # Update the password
                i = "UPDATE login SET password='%s' WHERE login_id='%s'" % (password, loginid)
                res2 = update(i)
                
                if res2:
                    # Generate and send OTP
                    otp = str(random.randint(100000, 999999))
                    session['otp'] = otp
                    session['email'] = username  # Store email for verification step
                    session['otp_purpose'] = 'forgot'

                    print(f"[OTP Forgot] Generated OTP {otp} for {username}")

                    try:
                        send_email(username, otp, subject="Confirm Your Password Reset")
                    except Exception as e:
                        print(f"[OTP Forgot] Email notice: {e}")
                    
                    return redirect(url_for('public.verify_otp'))

            return render_template('forgot.html', error="Invalid email or update failed")
    
    return render_template('forgot.html')


@public.route('/verify_otp', methods=['GET', 'POST'])
def verify_otp():
    if request.method == 'POST':
        entered_otp = request.form.get('otp', '').strip()
        actual_otp = str(session.get('otp', '')).strip()

        if entered_otp and entered_otp == actual_otp:
            # Check if this was registration
            if session.get('otp_purpose') == 'registration':
                reg_data = session.get('pending_user_reg')
                if reg_data:
                    qry = "INSERT INTO login VALUES(null, '%s', '%s', 'user')" % (reg_data['username'], reg_data['password'])
                    res = insert(qry)
                    qry2 = "INSERT INTO users VALUES(null, '%s', '%s', '%s', '%s', '%s', '%s', '%s', '%s')" % (
                        res, reg_data['first_name'], reg_data['last_name'], reg_data['house_name'],
                        reg_data['place'], reg_data['phone'], reg_data['email'], reg_data['path']
                    )
                    insert(qry2)
                    session.pop('pending_user_reg', None)
                    session.pop('otp', None)
                    session.pop('otp_purpose', None)
                    return '''<script>alert("Registration Successful!");window.location='/login'</script>'''

            # If forgot password or general verify
            session.pop('otp', None)
            session.pop('otp_purpose', None)
            return '''<script>alert("Successfully");window.location='/login'</script>'''

        else:
            flash("Invalid OTP. Please try again.")
            return redirect(url_for('public.verify_otp'))  # Reload OTP page

    return render_template('verify_otp.html')

@public.route('/Laboratory_reg', methods=['get', 'post']) 
@public.route('/lab_register', methods=['get', 'post']) 
def Laboratory_reg():
    data = {}
    if request.method == 'POST':
        username = (request.form.get('username') or request.form.get('uname') or '').strip()
        password = (request.form.get('password') or request.form.get('psw') or '').strip()
        name = (request.form.get('name') or '').strip()
        place = (request.form.get('place') or '').strip()
        phone = (request.form.get('phone') or '').strip()
        email = (request.form.get('email') or '').strip()

        # Facility image/logo
        image = request.files.get('image') or request.files.get('photo')
        path = "static/assets/img/gallery/gallery-1.jpg"
        if image and image.filename:
            path = "static/images/" + str(uuid.uuid4()) + image.filename
            image.save(path)

        # Accreditation / License Certificate
        certificate = request.files.get('certificate') or request.files.get('license_cert')
        cert_path = path
        if certificate and certificate.filename:
            cert_path = "static/images/" + str(uuid.uuid4()) + certificate.filename
            certificate.save(cert_path)

        if username and password and name:
            qry = "insert into login values(null,'%s','%s','pending')" % (username, password)
            res = insert(qry)
            qry2 = "insert into laboratory values(null,'%s','%s','%s','%s','%s','%s','%s')" % (
                res, name, place, phone, email, path, cert_path
            )
            res2 = insert(qry2)
            if res2:
                return '''<script>alert("Laboratory registered successfully! Your accreditation certificate has been submitted for admin verification.");window.location='/login'</script>'''

    return render_template('Laboratory.html') 