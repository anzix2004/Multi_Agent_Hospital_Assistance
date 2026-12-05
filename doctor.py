import os
import datetime
import uuid
import smtplib
import json
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from flask import * 
from database import * 
from collections import Counter
from lab_ocr_agent import safe_json_loads
doctor=Blueprint('doctor',__name__) 

@doctor.route('/doctor')
def doctor_home():
    if 'did' in session:
        did = session['did']

        # 1. Fetch Doctor Profile
        doc_info = select("""
            SELECT doctors.*, login.username, login.user_type 
            FROM doctors 
            INNER JOIN login USING(login_id) 
            WHERE doctor_id='%s'
        """ % did)
        doctor_data = doc_info[0] if doc_info else {}

        # 2. Clinical Intakes & Acuity Analysis
        all_reports = select("""
            SELECT cr.*, 
                   u.first_name AS u_fname, u.last_name AS u_lname, u.phone AS u_phone,
                   p.prescription_id
            FROM clinical_reports cr
            LEFT JOIN users u ON cr.user_id = u.user_id
            LEFT JOIN prescriptions p ON cr.report_id = p.report_id
            WHERE cr.doctor_id = '%s' OR cr.doctor_id IS NULL
            ORDER BY cr.report_id DESC
        """ % did)

        total_intakes = len(all_reports)
        critical_count = 0
        urgent_count = 0
        routine_count = 0
        low_count = 0

        pending_reviews = 0
        prescriptions_issued = 0

        disease_counter = Counter()
        pending_cases = []

        for r in all_reports:
            sev = (r.get('severity') or '').upper()
            stat = (r.get('status') or '').upper()
            is_emergency = ('EMERGENCY' in sev) or ('CRITICAL' in sev) or ('EMERGENCY' in stat)
            
            if is_emergency:
                critical_count += 1
            elif 'URGENT' in sev:
                urgent_count += 1
            elif 'ROUTINE' in sev or 'SEMI' in sev:
                routine_count += 1
            else:
                low_count += 1

            if 'PRESCRIBED' in stat or r.get('prescription_id'):
                prescriptions_issued += 1
            else:
                pending_reviews += 1
                if len(pending_cases) < 5:
                    disease_name = "Clinical Symptom Evaluation"
                    findings = r.get('ai_findings') or ''
                    for f in findings.split('\n'):
                        if 'Multi-Agent Primary Impression:' in f:
                            disease_name = f.split('Multi-Agent Primary Impression:')[1].strip()
                            break
                        elif 'Primary Impression:' in f:
                            disease_name = f.split('Primary Impression:')[1].strip()
                            break
                    clean_dis = disease_name.split(' (')[0].strip()
                    pending_cases.append({
                        'report_id': r.get('report_id'),
                        'patient_name': f"{r.get('u_fname', '')} {r.get('u_lname', '')}".strip() or "Patient Intake",
                        'patient_phone': r.get('u_phone') or 'N/A',
                        'chief_complaint': r.get('chief_complaint') or 'General intake',
                        'severity': r.get('severity') or 'Routine',
                        'is_emergency': is_emergency,
                        'clean_disease': clean_dis,
                        'created_at': str(r.get('created_at', ''))[:16]
                    })

            # Tally disease distributions
            findings = r.get('ai_findings') or ''
            for f in findings.split('\n'):
                if 'Multi-Agent Primary Impression:' in f:
                    d_name = f.split('Multi-Agent Primary Impression:')[1].strip().split(' (')[0].strip()
                    if d_name:
                        disease_counter[d_name] += 1
                    break
                elif 'Primary Impression:' in f:
                    d_name = f.split('Primary Impression:')[1].strip().split(' (')[0].strip()
                    if d_name:
                        disease_counter[d_name] += 1
                    break

        # Check total prescriptions created by this doctor
        my_prescriptions = select("SELECT COUNT(*) AS c FROM prescriptions WHERE doctor_id='%s'" % did)
        presc_count = my_prescriptions[0]['c'] if my_prescriptions else prescriptions_issued

        # 3. Scheduled Consultations / Patient Appointments
        bookings = select("""
            SELECT b.*, u.first_name, u.last_name, u.phone, u.place, u.login_id AS user_login_id, ct.day, ct.start_time, ct.end_time
            FROM bookings b
            INNER JOIN consulting_times ct USING(consulting_id)
            INNER JOIN users u ON b.user_id = u.user_id
            WHERE ct.doctor_id = '%s'
            ORDER BY b.booking_id DESC
        """ % did)
        total_bookings = len(bookings)
        upcoming_bookings = bookings[:5]

        # 4. Ratings and Clinical Reviews
        ratings = select("SELECT IFNULL(ROUND(AVG(rate), 1), 5.0) AS avg_rate, COUNT(*) AS count_rate FROM ratings WHERE doctor_id='%s'" % did)
        avg_rating = ratings[0]['avg_rate'] if ratings and ratings[0]['count_rate'] > 0 else 5.0
        total_ratings = ratings[0]['count_rate'] if ratings else 0

        # Acuity Chart data
        acuity_labels = ['Critical Emergency', 'Urgent Acuity', 'Routine / Semi-Urgent', 'Low Acuity']
        acuity_values = [critical_count, urgent_count, routine_count, low_count]

        # Top Diseases Chart data
        top_d = disease_counter.most_common(5)
        if top_d:
            disease_labels = [item[0] for item in top_d]
            disease_values = [item[1] for item in top_d]
        else:
            disease_labels = ['General Intake', 'Neurological Evaluation', 'Cardiovascular Screen', 'Respiratory Care']
            disease_values = [3, 2, 1, 1]

        # Workflow Chart data
        workflow_labels = ['Prescriptions Issued', 'Pending Review', 'Scheduled Consults']
        workflow_values = [presc_count, pending_reviews, total_bookings]

        completion_rate = round((presc_count / total_intakes * 100), 1) if total_intakes > 0 else 100.0

        # Check lab reports assigned to this doctor
        my_lab_reports = select("SELECT COUNT(*) AS c FROM request WHERE doctor_id='%s' AND file != 'pending' AND file != ''" % did)
        lab_reports_count = my_lab_reports[0]['c'] if my_lab_reports else 0

        analytics = {
            'total_intakes': total_intakes,
            'prescriptions_count': presc_count,
            'pending_reviews': pending_reviews,
            'emergency_count': critical_count,
            'total_bookings': total_bookings,
            'lab_reports_count': lab_reports_count,
            'avg_rating': avg_rating,
            'total_ratings': total_ratings,
            'completion_rate': completion_rate,
            'acuity_labels': acuity_labels,
            'acuity_values': acuity_values,
            'disease_labels': disease_labels,
            'disease_values': disease_values,
            'workflow_labels': workflow_labels,
            'workflow_values': workflow_values,
            'pending_cases': pending_cases,
            'upcoming_bookings': upcoming_bookings
        }

        response = make_response(render_template("doctorhome.html", doctor=doctor_data, analytics=analytics)) 
    else: 
        response = make_response(""" 
    <script> 
        alert('Session Timeout...Login Again'); window.location.href = '/'; 
    </script> 
    """) 
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache' 
    response.headers['Expires'] = '0' 
    return response


@doctor.route('/fees', methods=['get', 'post'])
def fees():
    if 'did' not in session:
        return redirect('/login')

    id = request.args.get('id')
    if not id:
        # Check if doctor has any consulting time to configure
        ct = select("SELECT consulting_id FROM consulting_times WHERE doctor_id='%s' ORDER BY consulting_id DESC LIMIT 1" % session['did'])
        if ct:
            id = ct[0]['consulting_id']
        else:
            flash("Please add a consulting schedule first before configuring consultation fees.", "info")
            return redirect('/consulting_time')

    if request.method == 'POST' or 'submit' in request.form:
        amount = request.form.get('amount') or request.form.get('fee') or '500'
        zz = "select * from fee where consulting_id='%s'" % id
        xx = select(zz)
        if not xx:
            qry = "insert into fee values(null,'%s','%s',now())" % (id, amount)
            insert(qry)
            flash("Consultation fee submitted successfully", "success")
            return redirect('/consulting_time')
        else:
            c = "update fee set amount='%s' where consulting_id='%s'" % (amount, id)
            update(c)
            flash("Consultation fee updated successfully", "success")
            return redirect('/consulting_time')

    data = {}
    qry1 = "select * from fee where consulting_id='%s'" % id
    res = select(qry1)
    data['fees'] = res
    data['consulting_id'] = id
    return render_template("doctor_fees.html", data=data)

@doctor.route('/consulting_time',methods=['get','post'])
def consulting_time():
    if 'did' in session: 
        if 'action' in request.args:
            action=request.args['action']
            id=request.args['id']
        else:
            action=None
        if action=='delete':
            u="delete from consulting_times where consulting_id='%s'"%(id)
            delete(u)
        
        if 'submit' in request.form:
            day=request.form['day']
            start_time=request.form['start_time']
            end_time=request.form['end_time']
            qry="insert into consulting_times values(null,'%s','%s','%s','%s',now())"%(session['did'],day,start_time,end_time)
            res=insert(qry)
        data={}
        qry2="select * from consulting_times where doctor_id='%s'"%(session['did'])
        res2=select(qry2)
        data['consulting_times']=res2
        response = make_response(render_template("doctor_consulting_time.html",data=data)) 
    else: 
        response = make_response(""" 
    <script> 
        alert('Session Timeout...Login Again'); window.location.href = '/'; 
    </script> 
    """) 
    # Set headers to prevent caching 
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache' 
    response.headers['Expires'] = '0' 
    return response
    # if 'submit' in request.form:
    #     day=request.form['day']
    #     start_time=request.form['start_time']
    #     end_time=request.form['end_time']
    #     qry="insert into consulting_times values(null,'%s','%s','%s','%s',now())"%(session['did'],day,start_time,end_time)
    #     res=insert(qry)
    # data={}
    # qry2="select * from consulting_times where doctor_id='%s'"%(session['did'])
    # res2=select(qry2)
    # data['consulting_times']=res2
    # return render_template("doctor_consulting_time.html",data=data)

# @doctor.route('/view_booking',methods=['get','post'])
# def view_booking():
#     if 'did' in session: 
#         data={}
#         qry3="SELECT * FROM bookings INNER JOIN users USING(user_id)inner join consulting_times where status!='Rejected' and doctor_id='%s'"%(session['did'])
#         res3=select(qry3)
#         data['view_booking']=res3

#         if 'action' in request.args:
#             act=request.args['action']
#             ids=request.args['id']
#         else:
#             act=None

#         if act == "accept":
#             q="UPDATE `bookings` SET `status`='Accepted' WHERE user_id='%s'"%(ids)
#             update(q)
#             return redirect(url_for("doctor.view_booking"))
        
#         if act == "reject":
#             qq="UPDATE `bookings` SET `status`='Rejected' WHERE user_id='%s'"%(ids)
#             update(qq)
#         response = make_response(render_template("doctor_view_booking.html",data=data)) 
#     else: 
#         response = make_response(""" 
#     <script> 
#         alert('Session Timeout...Login Again'); window.location.href = '/'; 
#     </script> 
#     """) 
        

    # Set headers to prevent caching 
    # response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    # response.headers['Pragma'] = 'no-cache' 
    # response.headers['Expires'] = '0' 
    # return response


    # data={}
    # qry3="SELECT * FROM bookings INNER JOIN users USING(user_id)inner join consulting_times where status!='Rejected' and doctor_id='%s'"%(session['did'])
    # res3=select(qry3)
    # data['view_booking']=res3

    # if 'action' in request.args:
    #     act=request.args['action']
    #     ids=request.args['id']
    # else:
    #     act=None

    # if act == "accept":
    #     q="UPDATE `bookings` SET `status`='Accepted' WHERE user_id='%s'"%(ids)
    #     update(q)
    #     return redirect(url_for("doctor.view_booking"))
    
    # if act == "reject":
    #     qq="UPDATE `bookings` SET `status`='Rejected' WHERE user_id='%s'"%(ids)
    #     update(qq)
    # return render_template("doctor_view_booking.html",data=data)

# import smtplib
# Legacy email helper removed; see send_email / reject_email below (uses environment variables).


from flask import render_template, redirect, url_for, request, make_response, session
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from flask_mail import Mail, Message

# Assuming you have a select and update function that interacts with your database

@doctor.route('/view_booking', methods=['get', 'post'])
def view_booking():
    if 'did' in session: 
        data = {}
        qry3 = """SELECT * 
FROM bookings 
INNER JOIN users USING(user_id) 
INNER JOIN consulting_times ON bookings.consulting_id = consulting_times.consulting_id
WHERE bookings.status != 'Rejected' 
AND consulting_times.doctor_id = '%s';
""" % (session['did'])
        res3 = select(qry3)
        print(res3)
        print("Booking Data:", res3)  
        data['view_booking'] = res3

        if 'action' in request.args:
            act = request.args['action']
            ids = request.args['id']
            b_id= request.args['booking_id']
        else:
            act = None

        if act == "accept" and ids and b_id:
            # Update the status to 'Accepted'
            q = "UPDATE `bookings` SET `status`='Accepted' WHERE user_id='%s' and booking_id='%s'" % (ids,b_id)
            update(q)
            
            # Get the user's email (assuming you have user details like email in the response)
            qry_email = "SELECT email FROM users WHERE user_id='%s'" % (ids)
            res_email = select(qry_email)
            print(res_email,"+++++++++++++++++++++++++++")
            if res_email:
                to_email = res_email[0]['email']  # Extract the user's email
                send_email(to_email)
            
            return redirect(url_for("doctor.view_booking"))
        
        if act == "reject":
            qq = "UPDATE `bookings` SET `status`='Rejected' WHERE user_id='%s' and booking_id='%s'" % (ids,b_id)
            update(qq)
            qry_email = "SELECT email FROM users WHERE user_id='%s'" % (ids)
            res_email = select(qry_email)
            print(res_email,"+++++++++++++++++++++++++++")
            if res_email:
                to_email = res_email[0]['email']  # Extract the user's email
                reject_email(to_email)
            
            return redirect(url_for("doctor.view_booking"))
        response = make_response(render_template("doctor_view_booking.html", data=data))
    else: 
        response = make_response(""" 
        <script> 
            alert('Session Timeout...Login Again'); window.location.href = '/'; 
        </script> 
        """) 
    
    # Set headers to prevent caching 
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache' 
    response.headers['Expires'] = '0' 
    
    return response
@doctor.route('/delete_consulting_time/<int:consulting_id>', methods=['GET'])
def delete_consulting_time(consulting_id):
    try:
        qry = f"DELETE FROM consulting_times WHERE consulting_id = {consulting_id}"
        delete(qry)  # Assuming you have a delete function

        flash("Consulting time deleted successfully!", "success")
    except Exception as e:
        flash(f"Error deleting consulting time: {str(e)}", "danger")

    return redirect(url_for('doctor.consulting_time'))

def reject_email(to_email):
    try:
        mail_user = os.environ.get('DOCTOR_MAIL_USERNAME') or os.environ.get('MAIL_USERNAME', '')
        mail_pass = os.environ.get('DOCTOR_MAIL_PASSWORD') or os.environ.get('MAIL_PASSWORD', '')
        if not mail_user or not mail_pass:
            print("Notice: Email credentials not configured; skipping rejection email.")
            return

        # Set up the email server (Gmail in this case)
        gmail = smtplib.SMTP('smtp.gmail.com', 587)
        gmail.ehlo()
        gmail.starttls()
        gmail.login(mail_user, mail_pass)

        # Create the email message
        msg = MIMEMultipart()
        msg['From'] = mail_user
        msg['To'] = to_email
        msg['Subject'] = 'Booking Status'

        # Body of the email
        body = 'We regret to inform you that your booking with the doctor has been rejected. As a result, your payment will be fully refunded. The refund will be processed within 10-15 business days.'
        msg.attach(MIMEText(body, 'plain'))

        # Send the email
        gmail.send_message(msg)
        gmail.quit()
        print("Email sent successfully")

    except Exception as e:
        print(f"Failed to send email: {e}")

def send_email(to_email):
    try:
        mail_user = os.environ.get('DOCTOR_MAIL_USERNAME') or os.environ.get('MAIL_USERNAME', '')
        mail_pass = os.environ.get('DOCTOR_MAIL_PASSWORD') or os.environ.get('MAIL_PASSWORD', '')
        if not mail_user or not mail_pass:
            print("Notice: Email credentials not configured; skipping acceptance email.")
            return

        # Set up the email server (Gmail in this case)
        gmail = smtplib.SMTP('smtp.gmail.com', 587)
        gmail.ehlo()
        gmail.starttls()
        gmail.login(mail_user, mail_pass)

        # Create the email message
        msg = MIMEMultipart()
        msg['From'] = mail_user
        msg['To'] = to_email
        msg['Subject'] = 'Booking Status'

        # Body of the email
        body = 'Your booking has been accepted by the doctor. We look forward to seeing you!'
        msg.attach(MIMEText(body, 'plain'))

        # Send the email
        gmail.send_message(msg)
        gmail.quit()
        print("Email sent successfully")

    except Exception as e:
        print(f"Failed to send email: {e}")


@doctor.route('/view_payment',methods=['get','post'])
def view_payment():
    if 'did' in session: 
        data={}
        qry4="SELECT * FROM payments"
        res4=select(qry4)
        data['view_payment']=res4
        response = make_response(render_template("doctor_view_payment.html",data=data)) 
    else: 
        response = make_response(""" 
    <script> 
        alert('Session Timeout...Login Again'); window.location.href = '/'; 
    </script> 
    """) 
    # Set headers to prevent caching 
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache' 
    response.headers['Expires'] = '0' 
    return response
    # data={}
    # qry4="SELECT * FROM payments"
    # res4=select(qry4)
    # data['view_payment']=res4
    # return render_template("doctor_view_payment.html",data=data)

@doctor.route('/view_rating',methods=['get','post'])
def view_rating():
    if 'did' in session: 
        data={}
        qry5="SELECT * FROM ratings INNER JOIN users USING(user_id) WHERE doctor_id='%s'"%(session['did'])
        res5=select(qry5)
        data['view_rating']=res5
        response = make_response(render_template("doctor_view_rating.html",data=data)) 
    else: 
        response = make_response(""" 
    <script> 
        alert('Session Timeout...Login Again'); window.location.href = '/'; 
    </script> 
    """) 
    # Set headers to prevent caching 
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache' 
    response.headers['Expires'] = '0' 
    return response
    # data={}
    # qry5="SELECT * FROM ratings INNER JOIN users USING(user_id) WHERE doctor_id='%s'"%(session['did'])
    # res5=select(qry5)
    # data['view_rating']=res5
    # return render_template("doctor_view_rating.html",data=data)

@doctor.route('/view_msg', methods=['GET'])
@doctor.route('/doctor_msg', methods=['GET'])
def view_msg():
    if 'did' not in session or 'lid' not in session:
        return redirect('/login')

    # All conversations involving this doctor
    conv_query = """
    SELECT 
        u.user_id,
        u.login_id AS user_login_id,
        u.first_name,
        u.last_name,
        u.phone,
        u.place,
        u.path AS user_photo,
        MAX(c.date_time) AS last_message_time,
        (SELECT message FROM chat 
         WHERE (sender_id = u.login_id AND receiver_id = '%s') 
            OR (sender_id = '%s' AND receiver_id = u.login_id) 
         ORDER BY chat_id DESC LIMIT 1) AS last_message,
        (SELECT COUNT(*) FROM chat 
         WHERE sender_id = u.login_id AND receiver_id = '%s' AND message != '') AS message_count
    FROM users u
    INNER JOIN chat c ON (c.sender_id = u.login_id AND c.receiver_id = '%s') 
                      OR (c.sender_id = '%s' AND c.receiver_id = u.login_id)
    GROUP BY u.user_id, u.login_id, u.first_name, u.last_name, u.phone, u.place, u.path
    ORDER BY last_message_time DESC
    """ % (session['lid'], session['lid'], session['lid'], session['lid'], session['lid'])
    conversations = select(conv_query)

    # Also list patients who booked appointments with this doctor
    booked_patients = select("""
        SELECT DISTINCT u.user_id, u.login_id AS user_login_id, u.first_name, u.last_name, u.phone, u.place, u.path AS user_photo
        FROM bookings b
        INNER JOIN consulting_times ct USING(consulting_id)
        INNER JOIN users u ON b.user_id = u.user_id
        WHERE ct.doctor_id = '%s'
    """ % session['did'])

    data = {
        'view_msg': conversations,
        'booked_patients': booked_patients
    }
    return render_template("doctor_msg.html", data=data)


@doctor.route('/view_chat/<int:sender_id>', methods=['GET', 'POST'])
def view_chat(sender_id):
    if 'did' in session and 'lid' not in session:
        d = select("SELECT login_id FROM doctors WHERE doctor_id='%s'" % session['did'])
        if d:
            session['lid'] = d[0]['login_id']
    if 'lid' in session and 'did' not in session:
        d = select("SELECT doctor_id FROM doctors WHERE login_id='%s'" % session['lid'])
        if d:
            session['did'] = d[0]['doctor_id']

    if 'did' not in session or 'lid' not in session:
        return redirect('/login')

    # sender_id is either patient's login_id or user_id
    user_rows = select("SELECT users.*, login.username FROM users INNER JOIN login USING(login_id) WHERE login.login_id='%s'" % sender_id)
    if not user_rows:
        user_rows = select("SELECT users.*, login.username FROM users INNER JOIN login USING(login_id) WHERE users.user_id='%s'" % sender_id)
        if user_rows:
            sender_id = user_rows[0]['login_id']
        else:
            flash("Patient not found", "danger")
            return redirect(url_for('doctor.view_msg'))
    patient = user_rows[0]

    # Doctor info
    doc_rows = select("SELECT * FROM doctors WHERE doctor_id='%s'" % session['did'])
    doctor = doc_rows[0] if doc_rows else {}

    if request.method == 'POST':
        msg = request.form.get('msg', '').strip()
        if msg:
            clean_msg = msg.replace("'", "''")
            insert("INSERT INTO chat VALUES(null, '%s', 'doctor', '%s', 'user', '%s', NOW())" % (session['lid'], sender_id, clean_msg))

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.args.get('ajax') == '1':
            return jsonify({'status': 'success'})
        return redirect(url_for('doctor.view_chat', sender_id=sender_id))

    qry7 = """
    SELECT * FROM chat 
    WHERE (sender_id='%s' AND receiver_id='%s') 
       OR (sender_id='%s' AND receiver_id='%s') 
    ORDER BY date_time ASC
    """ % (sender_id, session['lid'], session['lid'], sender_id)
    chat_rows = select(qry7)

    formatted_chat = []
    for c in chat_rows:
        dt_str = str(c.get('date_time', ''))
        formatted_chat.append({
            'chat_id': c.get('chat_id'),
            'sender_id': c.get('sender_id'),
            'sender_type': c.get('sender_type'),
            'receiver_id': c.get('receiver_id'),
            'receiver_type': c.get('receiver_type'),
            'message': c.get('message', ''),
            'date_time': dt_str[11:16] if len(dt_str) >= 16 else dt_str,
            'full_time': dt_str
        })

    cht = {
        'view_chat': formatted_chat,
        'patient': patient,
        'doctor': doctor
    }
    return render_template("doctor_uchat.html", cht=cht, sender_id=sender_id)


@doctor.route('/api_get_doctor_chat/<int:sender_id>', methods=['GET'])
def api_get_doctor_chat(sender_id):
    if 'did' in session and 'lid' not in session:
        d = select("SELECT login_id FROM doctors WHERE doctor_id='%s'" % session['did'])
        if d:
            session['lid'] = d[0]['login_id']
    if 'lid' in session and 'did' not in session:
        d = select("SELECT doctor_id FROM doctors WHERE login_id='%s'" % session['lid'])
        if d:
            session['did'] = d[0]['doctor_id']

    if 'did' not in session or 'lid' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

    # Check if sender_id was user_id
    u = select("SELECT login_id FROM users WHERE user_id='%s'" % sender_id)
    target_lid = sender_id
    if u:
        target_lid = u[0]['login_id']

    chat_rows = select("""
        SELECT * FROM chat 
        WHERE (sender_id='%s' AND receiver_id='%s') 
           OR (sender_id='%s' AND receiver_id='%s') 
        ORDER BY date_time ASC
    """ % (target_lid, session['lid'], session['lid'], target_lid))

    messages = []
    for c in chat_rows:
        dt_str = str(c.get('date_time', ''))
        messages.append({
            'chat_id': c.get('chat_id'),
            'sender_type': c.get('sender_type'),
            'message': c.get('message', ''),
            'time': dt_str[11:16] if len(dt_str) >= 16 else dt_str
        })
    return jsonify({'status': 'success', 'messages': messages})

from datetime import datetime, timedelta

def expire(sid):
    qrye = """SELECT bookings.book_date 
    FROM bookings 
    INNER JOIN consulting_times
    ON bookings.consulting_id = consulting_times.consulting_id
    INNER JOIN users ON bookings.user_id = users.user_id
    WHERE users.login_id = '%s' 
    AND consulting_times.doctor_id = '%s' AND bookings.status='Accepted'
    ORDER BY book_date DESC
    LIMIT 1;""" % (sid, session['did'])

    rese = select(qrye)
    print(rese)

    if rese:
        latest_date_str = rese[0]['book_date']
        print(f"Latest Booking Date (String): {latest_date_str}")

        # Convert string to datetime object
        try:
            latest_date = datetime.strptime(latest_date_str, "%Y-%m-%d")  
        except ValueError as e:
            print(f"Error converting date: {e}")
            return False

        expiration_date = latest_date + timedelta(days=14)
        print(f"Expiration Date: {expiration_date}")
        
        current_time = datetime.utcnow()
        print(f"Current UTC Time: {current_time}")

        return current_time > expiration_date

    return False




@doctor.route('/doctor_update_profile', methods=['GET', 'POST']) 
def doctor_update_profile():
    data = {}

    # Fetch current doctor details
    qry = "SELECT * FROM doctors WHERE doctor_id='%s'" % (session['did'])
    data['up'] = select(qry)

    if 'submit' in request.form:
        first_name = request.form['fname']
        last_name = request.form['lname']
        house_name = request.form['hname']
        place = request.form['place']
        landmark = request.form['lmark']
        qualification = request.form['qualification']
        phone = request.form['phone']
        email = request.form['email']

        # Check if a new image is uploaded
        if 'image' in request.files and request.files['image'].filename:
            image = request.files['image']
            path = "static/images/" + str(uuid.uuid4()) + image.filename
            image.save(path)
        else:
            path = data['up'][0]['path']  # Keep the existing image if no new image is uploaded

        # Update doctor profile
        qry4 = """UPDATE doctors 
                  SET first_name='%s', last_name='%s', house_name='%s', place='%s', 
                      landmark='%s', qualification='%s', phone='%s', email='%s', path='%s' 
                  WHERE doctor_id='%s'""" % (first_name, last_name, house_name, place, landmark, qualification, phone, email, path, session['did'])
        res4 = update(qry4) 

        flash("Profile updated successfully!", "success")
        return redirect(url_for('doctor.doctor_update_profile'))

    return render_template("doctor_update_profile.html", data=data)

@doctor.route('/doctor_view_clinical_reports')
def doctor_view_clinical_reports():
    if 'did' not in session:
        return redirect('/login')
    
    qry = """
    SELECT clinical_reports.*, users.first_name, users.last_name, users.phone, users.email, users.place
    FROM clinical_reports
    INNER JOIN users ON clinical_reports.user_id = users.user_id
    WHERE clinical_reports.doctor_id = '%s'
    ORDER BY clinical_reports.created_at DESC
    """ % session['did']
    reports = select(qry)
    
    return render_template('doctor_view_clinical_reports.html', reports=reports)

@doctor.route('/doctor_review_report', defaults={'report_id': None})
@doctor.route('/doctor_review_report/<int:report_id>')
def doctor_review_report(report_id):
    if 'did' not in session:
        return redirect('/login')
    
    if report_id is None:
        report_id = request.args.get('report_id')
    if not report_id:
        return redirect('/doctor_view_clinical_reports')
    
    # Fetch report
    r_qry = "SELECT * FROM clinical_reports WHERE report_id='%s' AND doctor_id='%s'" % (report_id, session['did'])
    r_res = select(r_qry)
    if not r_res:
        flash("Report not found or not assigned to you.", "warning")
        return redirect('/doctor_view_clinical_reports')
    
    report = r_res[0]

    # Fetch patient
    p_qry = "SELECT * FROM users WHERE user_id='%s'" % report['user_id']
    p_res = select(p_qry)
    patient = p_res[0] if p_res else {}

    # Parse clinical summary JSON
    try:
        summary_doc = json.loads(report['clinical_summary'])
    except Exception:
        summary_doc = {
            "chief_complaint": report['chief_complaint'],
            "ai_findings": [report['ai_findings']] if report['ai_findings'] else []
        }

    # Fetch existing prescription if already created
    pr_qry = "SELECT * FROM prescriptions WHERE report_id='%s'" % report_id
    pr_res = select(pr_qry)
    existing_presc = pr_res[0] if pr_res else None
    existing_meds_json = existing_presc['medicines'] if existing_presc else '[]'

    return render_template('doctor_review_report.html', report=report, patient=patient, summary_doc=summary_doc, existing_presc=existing_presc, existing_meds_json=existing_meds_json)

@doctor.route('/doctor_submit_prescription', methods=['POST'])
def doctor_submit_prescription():
    if 'did' not in session:
        return redirect('/login')
    
    report_id = request.form.get('report_id')
    user_id = request.form.get('user_id')
    if report_id:
        r_chk = select("SELECT user_id FROM clinical_reports WHERE report_id='%s'" % report_id)
        if r_chk and r_chk[0]['user_id']:
            user_id = r_chk[0]['user_id']
    diagnosis = request.form.get('diagnosis', '').replace("'", "''")
    advice_notes = request.form.get('advice_notes', '').replace("'", "''")

    med_names = request.form.getlist('med_name[]')
    med_dosages = request.form.getlist('med_dosage[]')
    med_freqs = request.form.getlist('med_freq[]')
    med_durs = request.form.getlist('med_dur[]')
    med_insts = request.form.getlist('med_inst[]')

    med_list = []
    for i in range(len(med_names)):
        name = med_names[i].strip()
        if name:
            med_list.append({
                "name": name,
                "dosage": med_dosages[i].strip() if i < len(med_dosages) else '',
                "frequency": med_freqs[i].strip() if i < len(med_freqs) else '1-0-1',
                "duration": med_durs[i].strip() if i < len(med_durs) else '5 days',
                "instructions": med_insts[i].strip() if i < len(med_insts) else 'After food'
            })

    meds_json = json.dumps(med_list).replace("'", "''")

    # Check if prescription exists for this report
    chk = "SELECT prescription_id FROM prescriptions WHERE report_id='%s'" % report_id
    chk_res = select(chk)
    if chk_res:
        pid = chk_res[0]['prescription_id']
        up_sql = """
        UPDATE prescriptions 
        SET diagnosis='%s', medicines='%s', advice_notes='%s', created_at=NOW()
        WHERE prescription_id='%s'
        """ % (diagnosis, meds_json, advice_notes, pid)
        update(up_sql)
    else:
        ins_sql = """
        INSERT INTO prescriptions (report_id, doctor_id, user_id, diagnosis, medicines, advice_notes, created_at)
        VALUES ('%s', '%s', '%s', '%s', '%s', '%s', NOW())
        """ % (report_id, session['did'], user_id, diagnosis, meds_json, advice_notes)
        insert(ins_sql)

    # Update report status to 'Prescribed'
    up_rep = "UPDATE clinical_reports SET status='Prescribed' WHERE report_id='%s'" % report_id
    update(up_rep)

    flash("Prescription successfully issued to patient!", "success")
    return redirect('/doctor_view_clinical_reports')


@doctor.route('/doctor_view_lab_reports')
def doctor_view_lab_reports():
    if 'did' not in session:
        return redirect('/login')

    qry = """
    SELECT r.*, 
           u.first_name, u.last_name, u.phone, u.email, u.place, u.path AS user_photo,
           u.login_id AS user_login_id,
           l.name AS lab_name, l.phone AS lab_phone, l.place AS lab_place
    FROM request r
    INNER JOIN users u ON r.user_id = u.user_id
    INNER JOIN laboratory l ON r.laboratory_id = l.laboratory_id
    WHERE r.doctor_id = '%s' AND r.file != 'pending' AND r.file != ''
    ORDER BY r.sent_to_doctor_at DESC, r.request_id DESC
    """ % session['did']
    lab_reports = select(qry)

    return render_template('doctor_view_lab_reports.html', lab_reports=lab_reports)


@doctor.route('/doctor_review_lab_report/<int:request_id>')
def doctor_review_lab_report(request_id):
    if 'did' not in session:
        return redirect('/login')

    # Fetch request assigned to this doctor
    qry = """
    SELECT r.*, 
           u.first_name, u.last_name, u.phone, u.email, u.place, u.path AS user_photo,
           u.login_id AS user_login_id,
           l.name AS lab_name, l.phone AS lab_phone, l.place AS lab_place, l.email AS lab_email
    FROM request r
    INNER JOIN users u ON r.user_id = u.user_id
    INNER JOIN laboratory l ON r.laboratory_id = l.laboratory_id
    WHERE r.request_id = '%s' AND r.doctor_id = '%s'
    """ % (request_id, session['did'])
    r_res = select(qry)

    if not r_res:
        flash("Laboratory report not found or not assigned to your clinical account.", "warning")
        return redirect('/doctor_view_lab_reports')

    report = r_res[0]

    # Parse AI analysis
    analysis = safe_json_loads(report.get('ai_analysis'))

    # Fetch patient's active or recent clinical reports to link a prescription if needed
    p_reports = select("""
        SELECT report_id, chief_complaint, severity, status 
        FROM clinical_reports 
        WHERE user_id = '%s'
        ORDER BY report_id DESC LIMIT 5
    """ % report['user_id'])

    return render_template('doctor_review_lab_report.html', report=report, analysis=analysis, p_reports=p_reports)


