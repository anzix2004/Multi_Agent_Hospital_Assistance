import uuid
import json
import logging as py_logging
from flask import Blueprint, render_template, request, redirect, session, url_for, flash
from database import * 
from lab_ocr_agent import (
    analyze_lab_report, 
    find_prescribing_doctor_for_patient, 
    dispatch_lab_report_to_doctor,
    safe_json_loads
)

logger = py_logging.getLogger(__name__)
laboratory = Blueprint('laboratory', __name__) 

@laboratory.route('/laboratoryhome', methods=['GET', 'POST'])
def laboratoryhome():
    if 'llid' not in session:
        return redirect('/login')

    llid = session['llid']

    # Fetch current lab info
    lab_rows = select("SELECT * FROM laboratory WHERE laboratory_id='%s'" % llid)
    lab = lab_rows[0] if lab_rows else {}

    # Laboratory Analytics KPIs
    all_reqs = select("SELECT * FROM request WHERE laboratory_id='%s'" % llid)
    total_requests = len(all_reqs)
    pending_uploads = len([r for r in all_reqs if r.get('file') in ['pending', '', None]])
    analyzed_count = len([r for r in all_reqs if r.get('ocr_text') or r.get('ai_analysis')])
    critical_count = len([r for r in all_reqs if r.get('critical_alert') in ['Critical', 'Urgent']])

    # Recent requests
    recent_requests = select("""
        SELECT r.*, u.first_name, u.last_name, u.phone, u.place,
               d.first_name AS doc_fname, d.last_name AS doc_lname, d.qualification AS doc_qual
        FROM request r
        INNER JOIN users u ON r.user_id = u.user_id
        LEFT JOIN doctors d ON r.doctor_id = d.doctor_id
        WHERE r.laboratory_id = '%s'
        ORDER BY r.request_id DESC
        LIMIT 5
    """ % llid)

    stats = {
        'total_requests': total_requests,
        'pending_uploads': pending_uploads,
        'analyzed_count': analyzed_count,
        'critical_count': critical_count,
        'recent_requests': recent_requests
    }

    return render_template("laboratoryhome.html", lab=lab, stats=stats)


@laboratory.route('/lab_view_request', methods=['GET', 'POST'])
def lab_view_request():
    if 'llid' not in session:
        return redirect('/login')

    data = {}
    u = """
    SELECT r.*, 
           u.first_name, u.last_name, u.phone, u.email, u.place,
           d.first_name AS doc_fname, d.last_name AS doc_lname, d.qualification AS doc_qual, d.path AS doc_photo
    FROM request r 
    INNER JOIN users u ON r.user_id = u.user_id
    LEFT JOIN doctors d ON r.doctor_id = d.doctor_id
    WHERE r.laboratory_id='%s'
    ORDER BY r.request_id DESC
    """ % (session['llid'])
    
    data['view_requests'] = select(u)
    return render_template("lab_view_request.html", data=data)


@laboratory.route('/lab_add_amount', methods=['GET', 'POST'])
def lab_add_amount():
    if 'llid' not in session:
        return redirect('/login')

    data = {}
    request_id = request.args.get('request_id') or request.form.get('request_id')
    if 'submit' in request.form and request_id:
        amount = request.form['amount']
        qry = "UPDATE request SET amount='%s' WHERE request_id='%s'" % (amount, request_id)
        update(qry)
        flash("Fee amount set successfully", "success")
        return redirect(url_for('laboratory.lab_view_request'))
    
    return render_template("lab_add_amount.html", data=data, request_id=request_id)


@laboratory.route('/lab_add_file', methods=['GET', 'POST'])
def lab_add_file():
    if 'llid' not in session:
        return redirect('/login')

    request_id = request.args.get('request_id')
    if not request_id:
        return redirect(url_for('laboratory.lab_view_request'))

    # Fetch request and patient data
    req_rows = select("""
        SELECT r.*, u.first_name, u.last_name, u.phone, u.place, u.user_id 
        FROM request r 
        INNER JOIN users u ON r.user_id = u.user_id 
        WHERE r.request_id='%s' AND r.laboratory_id='%s'
    """ % (request_id, session['llid']))

    if not req_rows:
        flash("Lab request not found", "danger")
        return redirect(url_for('laboratory.lab_view_request'))

    req_data = req_rows[0]
    user_id = req_data['user_id']

    # Fetch all active doctors
    all_doctors = select("""
        SELECT d.*, l.user_type 
        FROM doctors d 
        INNER JOIN login l USING(login_id) 
        WHERE l.user_type='Doctor' AND d.status='Accepted'
        ORDER BY d.first_name ASC
    """)

    # Auto-detect prescribing doctor
    suggested_doc = find_prescribing_doctor_for_patient(user_id)
    suggested_doc_id = suggested_doc['doctor_id'] if suggested_doc else (all_doctors[0]['doctor_id'] if all_doctors else None)

    if request.method == 'POST' and 'submit' in request.form:
        f = request.files.get('file')
        selected_doctor_id = request.form.get('doctor_id') or suggested_doc_id

        if not f or f.filename == '':
            flash("Please choose a valid lab report file (image or PDF)", "warning")
            return redirect(url_for('laboratory.lab_add_file', request_id=request_id))

        ext = f.filename.split('.')[-1].lower() if '.' in f.filename else 'jpg'
        saved_name = f"{uuid.uuid4()}.{ext}"
        path = f"static/images/{saved_name}"
        f.save(path)

        # Update initial file
        qry = "UPDATE request SET file='%s', doctor_id='%s' WHERE request_id='%s'" % (path, selected_doctor_id, request_id)
        update(qry)

        # Check if automated OCR & AI analysis is requested (default yes)
        run_ai = request.form.get('run_ocr_agent', '1') == '1'
        if run_ai and selected_doctor_id:
            try:
                # Fetch full doctor info
                doc_info = select("SELECT * FROM doctors WHERE doctor_id='%s'" % selected_doctor_id)
                doctor_obj = doc_info[0] if doc_info else {}

                # Execute OCR and Clinical Analysis Agent
                analysis_result = analyze_lab_report(path, patient_info=req_data, doctor_info=doctor_obj)

                # Dispatch analysis and report to the doctor
                dispatch_lab_report_to_doctor(request_id, selected_doctor_id, analysis_result, session['llid'])

                flash(f"Report uploaded successfully! OCR Agent analyzed findings and dispatched report to Dr. {doctor_obj.get('first_name', '')} {doctor_obj.get('last_name', '')}.", "success")
                return redirect(url_for('laboratory.lab_view_analysis', request_id=request_id))
            except Exception as e:
                logger.error(f"Error during OCR analysis dispatch: {e}")
                flash(f"Report file saved, but OCR agent encountered an issue: {e}", "warning")
                return redirect(url_for('laboratory.lab_view_request'))

        flash("File uploaded successfully!", "success")
        return redirect(url_for('laboratory.lab_view_request'))

    return render_template(
        "lab_add_file.html", 
        request_id=request_id, 
        req_data=req_data, 
        doctors=all_doctors, 
        suggested_doc=suggested_doc,
        suggested_doc_id=suggested_doc_id
    )


@laboratory.route('/lab_analyze_report/<int:request_id>', methods=['GET', 'POST'])
def lab_analyze_report(request_id):
    """
    On-Demand OCR Analysis Agent:
    Re-runs or initiates OCR and Clinical Diagnostic analysis on an existing uploaded file,
    allowing the lab to select or switch the prescribed doctor and dispatch findings.
    """
    if 'llid' not in session:
        return redirect('/login')

    req_rows = select("""
        SELECT r.*, u.first_name, u.last_name, u.phone, u.place, u.user_id 
        FROM request r 
        INNER JOIN users u ON r.user_id = u.user_id 
        WHERE r.request_id='%s' AND r.laboratory_id='%s'
    """ % (request_id, session['llid']))

    if not req_rows:
        flash("Lab request not found", "danger")
        return redirect(url_for('laboratory.lab_view_request'))

    req_data = req_rows[0]
    file_path = req_data.get('file')

    if not file_path or file_path in ['pending', '']:
        flash("No report document uploaded for this request yet. Please upload a file first.", "warning")
        return redirect(url_for('laboratory.lab_add_file', request_id=request_id))

    # Fetch active doctors
    all_doctors = select("""
        SELECT d.*, l.user_type 
        FROM doctors d 
        INNER JOIN login l USING(login_id) 
        WHERE l.user_type='Doctor' AND d.status='Accepted'
        ORDER BY d.first_name ASC
    """)

    # Current or suggested doctor
    curr_doc_id = req_data.get('doctor_id')
    if not curr_doc_id:
        s_doc = find_prescribing_doctor_for_patient(req_data['user_id'])
        curr_doc_id = s_doc['doctor_id'] if s_doc else (all_doctors[0]['doctor_id'] if all_doctors else None)

    if request.method == 'POST':
        selected_doctor_id = request.form.get('doctor_id') or curr_doc_id
        doc_info = select("SELECT * FROM doctors WHERE doctor_id='%s'" % selected_doctor_id)
        doctor_obj = doc_info[0] if doc_info else {}

        # Run OCR Agent Analysis
        analysis_result = analyze_lab_report(file_path, patient_info=req_data, doctor_info=doctor_obj)

        # Dispatch to prescribed doctor
        dispatch_lab_report_to_doctor(request_id, selected_doctor_id, analysis_result, session['llid'])

        flash(f"OCR Agent analyzed report and dispatched diagnostic findings directly to Dr. {doctor_obj.get('first_name', '')} {doctor_obj.get('last_name', '')}!", "success")
        return redirect(url_for('laboratory.lab_view_analysis', request_id=request_id))

    return render_template(
        "lab_trigger_analysis.html", 
        request_id=request_id, 
        req_data=req_data, 
        doctors=all_doctors, 
        curr_doc_id=curr_doc_id
    )


@laboratory.route('/lab_view_analysis/<int:request_id>', methods=['GET'])
def lab_view_analysis(request_id):
    """
    Displays the complete OCR extraction, analyzed biomarkers table,
    diagnostic interpretation, and physician transmission confirmation.
    """
    if 'llid' not in session:
        return redirect('/login')

    req_rows = select("""
        SELECT r.*, 
               u.first_name, u.last_name, u.phone, u.email, u.place,
               d.first_name AS doc_fname, d.last_name AS doc_lname, d.qualification AS doc_qual, 
               d.phone AS doc_phone, d.path AS doc_photo,
               l.name AS lab_name
        FROM request r
        INNER JOIN users u ON r.user_id = u.user_id
        LEFT JOIN doctors d ON r.doctor_id = d.doctor_id
        LEFT JOIN laboratory l ON r.laboratory_id = l.laboratory_id
        WHERE r.request_id='%s' AND r.laboratory_id='%s'
    """ % (request_id, session['llid']))

    if not req_rows:
        flash("Lab report not found", "danger")
        return redirect(url_for('laboratory.lab_view_request'))

    report = req_rows[0]

    # Parse AI analysis JSON
    analysis = safe_json_loads(report.get('ai_analysis'))

    return render_template("lab_view_analysis.html", report=report, analysis=analysis)


@laboratory.route('/lab_profile_update', methods=['GET', 'POST']) 
def lab_profile_update():
    if 'llid' not in session:
        return redirect('/login')

    data = {}
    qry = "SELECT * FROM laboratory WHERE laboratory_id='%s'" % (session['llid'])
    data['up'] = select(qry)

    if 'submit' in request.form:
        name = request.form['name']
        place = request.form['place']
        phone = request.form['phone']
        email = request.form['email']

        if 'image' in request.files and request.files['image'].filename:
            image = request.files['image']
            path = "static/images/" + str(uuid.uuid4()) + image.filename
            image.save(path)
        else:
            path = data['up'][0]['path']

        qry2 = """UPDATE laboratory 
                  SET name='%s', place='%s', phone='%s', email='%s', path='%s' 
                  WHERE laboratory_id='%s'""" % (name, place, phone, email, path, session['llid'])
        update(qry2)

        flash("Profile updated successfully!", "success")
        return redirect(url_for('laboratory.lab_profile_update'))

    return render_template('lab_profile_update.html', data=data)
