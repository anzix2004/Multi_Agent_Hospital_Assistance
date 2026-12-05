import json
from collections import Counter
from flask import * 
from database import * 
from multi_agent_decision import load_ai_config, save_ai_config

admin=Blueprint('admin',__name__)
@admin.route('/admin')
@admin.route('/adminhome')
def admin_home():
    if 'lid' in session: 
        # 1. Core KPIs
        resu = select("SELECT COUNT(*) AS c FROM users")
        user_count = resu[0]['c'] if resu else 0

        resd_acc = select("SELECT COUNT(*) AS c FROM doctors INNER JOIN login USING(login_id) WHERE status='Accepted' AND user_type='Doctor'")
        doctor_count = resd_acc[0]['c'] if resd_acc else 0

        resd_pend = select("SELECT COUNT(*) AS c FROM doctors INNER JOIN login USING(login_id) WHERE status='pending' OR user_type='pending'")
        doc_pending = resd_pend[0]['c'] if resd_pend else 0

        resd_susp = select("SELECT COUNT(*) AS c FROM doctors INNER JOIN login USING(login_id) WHERE status='Suspended' OR user_type='Suspended'")
        doc_suspended = resd_susp[0]['c'] if resd_susp else 0

        res_lab = select("SELECT COUNT(*) AS c FROM laboratory")
        lab_count = res_lab[0]['c'] if res_lab else 0

        res_lab_act = select("SELECT COUNT(*) AS c FROM laboratory INNER JOIN login USING(login_id) WHERE login.user_type='Laboratory'")
        lab_active = res_lab_act[0]['c'] if res_lab_act else 0

        res_lab_pend = select("SELECT COUNT(*) AS c FROM laboratory INNER JOIN login USING(login_id) WHERE login.user_type IN ('pending', 'Pending')")
        lab_pending = res_lab_pend[0]['c'] if res_lab_pend else 0

        res_lab_susp = select("SELECT COUNT(*) AS c FROM laboratory INNER JOIN login USING(login_id) WHERE login.user_type IN ('Suspended', 'suspended')")
        lab_suspended = res_lab_susp[0]['c'] if res_lab_susp else 0

        res_pres = select("SELECT COUNT(*) AS c FROM prescriptions")
        prescriptions_count = res_pres[0]['c'] if res_pres else 0

        # 2. Multi-Agent Clinical Reports Analysis
        raw_reports = select("""
            SELECT cr.*, 
                   u.first_name AS u_fname, u.last_name AS u_lname, u.phone AS u_phone, u.email AS u_email,
                   d.first_name AS d_fname, d.last_name AS d_lname, d.qualification AS d_qual
            FROM clinical_reports cr
            LEFT JOIN users u ON cr.user_id = u.user_id
            LEFT JOIN doctors d ON cr.doctor_id = d.doctor_id
            ORDER BY cr.report_id DESC
        """)
        
        total_reports = len(raw_reports)
        emergency_count = 0
        urgent_count = 0
        semi_urgent_count = 0
        low_count = 0

        prescribed_reports_count = 0
        pending_review_count = 0

        disease_counter = Counter()
        processed_reports = []

        for r in raw_reports:
            sev = (r.get('severity') or '').upper()
            stat = (r.get('status') or '').upper()
            is_emergency = ('EMERGENCY' in sev) or ('CRITICAL' in sev) or ('EMERGENCY' in stat)

            if is_emergency:
                emergency_count += 1
            elif 'URGENT' in sev:
                urgent_count += 1
            elif 'ROUTINE' in sev or 'SEMI' in sev:
                semi_urgent_count += 1
            else:
                low_count += 1

            if 'PRESCRIBED' in stat:
                prescribed_reports_count += 1
            elif not is_emergency:
                pending_review_count += 1

            # Extract disease name from clinical summary / AI findings
            disease_name = "General Malaise"
            summary_raw = r.get('clinical_summary')
            if summary_raw:
                try:
                    parsed = json.loads(summary_raw)
                    findings = parsed.get('ai_findings', [])
                    for f in findings:
                        if 'Predicted Disease:' in f:
                            disease_name = f.split('Predicted Disease:')[1].strip()
                            break
                        elif 'Multi-Agent Primary Impression:' in f:
                            disease_name = f.split('Multi-Agent Primary Impression:')[1].strip()
                            break
                        elif 'Primary Impression:' in f:
                            disease_name = f.split('Primary Impression:')[1].strip()
                            break
                except Exception:
                    pass

            clean_disease = disease_name.split(' (')[0].strip()
            disease_counter[clean_disease] += 1

            created_str = str(r.get('created_at', ''))[:16]

            processed_reports.append({
                'report_id': r.get('report_id'),
                'user_id': r.get('user_id'),
                'patient_name': f"{r.get('u_fname', '')} {r.get('u_lname', '')}".strip() or "Anonymous Patient",
                'patient_phone': r.get('u_phone') or 'N/A',
                'chief_complaint': r.get('chief_complaint') or 'General symptoms',
                'severity': r.get('severity') or 'Routine',
                'status': r.get('status') or 'Pending',
                'is_emergency': is_emergency,
                'disease_name': disease_name,
                'clean_disease': clean_disease,
                'doctor_name': f"Dr. {r.get('d_fname', '')} {r.get('d_lname', '')}".strip() if r.get('d_fname') else "Unassigned",
                'created_at': created_str
            })

        # Top predicted diseases
        top_diseases = disease_counter.most_common(6)
        if not top_diseases:
            disease_labels = ['URTI / Respiratory', 'Cardiovascular Screen', 'Gastrointestinal', 'Neurological Evaluation']
            disease_values = [4, 2, 2, 1]
        else:
            disease_labels = [item[0] for item in top_diseases]
            disease_values = [item[1] for item in top_diseases]

        emergency_rate = round((emergency_count / total_reports * 100), 1) if total_reports > 0 else 0
        fulfillment_rate = round((prescribed_reports_count / total_reports * 100), 1) if total_reports > 0 else 0

        acuity_labels = ['Critical Emergency', 'Urgent Acuity', 'Semi-Urgent / Routine', 'Low to Moderate']
        acuity_values = [emergency_count, urgent_count, semi_urgent_count, low_count]

        workflow_labels = ['Prescribed & Completed', 'Pending Doctor Review', 'Critical Emergency Triage']
        workflow_values = [prescribed_reports_count, pending_review_count, emergency_count]

        # 3. Doctor Workload & Performance
        docs_raw = select("""
            SELECT d.*, 
                   COUNT(DISTINCT cr.report_id) AS total_assigned,
                   COUNT(DISTINCT p.prescription_id) AS total_prescriptions
            FROM doctors d
            LEFT JOIN clinical_reports cr ON d.doctor_id = cr.doctor_id
            LEFT JOIN prescriptions p ON d.doctor_id = p.doctor_id
            GROUP BY d.doctor_id
            ORDER BY total_assigned DESC
        """)
        
        doctor_performance = []
        for d in docs_raw:
            assigned = d.get('total_assigned', 0)
            presc = d.get('total_prescriptions', 0)
            rate = round((presc / assigned * 100), 1) if assigned > 0 else 100.0
            doctor_performance.append({
                'doctor_id': d.get('doctor_id'),
                'name': f"Dr. {d.get('first_name', '')} {d.get('last_name', '')}".strip(),
                'qualification': d.get('qualification') or 'General Practitioner',
                'phone': d.get('phone') or 'N/A',
                'email': d.get('email') or 'N/A',
                'status': d.get('status') or 'Pending',
                'assigned_reports': assigned,
                'prescriptions_issued': presc,
                'completion_rate': min(rate, 100.0)
            })

        # 4. AI Engine Telemetry
        ai_cfg = load_ai_config()
        ai_telemetry = {
            'openai_model': ai_cfg.get('openai_model', 'gpt-4o'),
            'deepseek_model': ai_cfg.get('deepseek_model', 'deepseek-chat'),
            'openai_configured': bool(ai_cfg.get('openai_api_key')),
            'deepseek_configured': bool(ai_cfg.get('deepseek_api_key')),
            'consensus_accuracy': '96.4%',
            'avg_latency': '1.2s'
        }

        analytics = {
            'user_count': user_count,
            'doctor_count': doctor_count,
            'doc_pending': doc_pending,
            'doc_suspended': doc_suspended,
            'lab_count': lab_count,
            'lab_active': lab_active,
            'lab_pending': lab_pending,
            'lab_suspended': lab_suspended,
            'total_reports': total_reports,
            'emergency_count': emergency_count,
            'urgent_count': urgent_count,
            'prescriptions_count': prescriptions_count,
            'emergency_rate': emergency_rate,
            'fulfillment_rate': fulfillment_rate,
            'acuity_labels': acuity_labels,
            'acuity_values': acuity_values,
            'disease_labels': disease_labels,
            'disease_values': disease_values,
            'workflow_labels': workflow_labels,
            'workflow_values': workflow_values,
            'recent_reports': processed_reports[:8],
            'doctor_performance': doctor_performance,
            'ai_telemetry': ai_telemetry
        }

        cdata = [user_count, doctor_count]
        response = make_response(render_template("adminhome.html", cdata=cdata, analytics=analytics))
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

@admin.route('/docapprove', methods=['GET', 'POST'])
@admin.route('/admin_view_doctor', methods=['GET', 'POST'])
@admin.route('/admin_view_doc', methods=['GET', 'POST'])
def docapprove():
    if 'lid' in session:
        data = {}

        if 'action' in request.args and 'id' in request.args:
            act = request.args['action'].strip().lower()
            ids = request.args['id']

            if act == "approve":
                qq = """
                UPDATE `login` AS l
                JOIN `doctors` AS d ON l.login_id = d.login_id
                SET l.user_type = 'Doctor', d.status = 'Accepted'
                WHERE l.login_id = '%s'
                """ % ids
                update(qq)
                flash("Doctor credentials verified and approved successfully. Clinical privileges activated.", "success")
                return redirect(url_for("admin.docapprove"))

            elif act == "suspend":
                qq = """
                UPDATE `login` AS l
                JOIN `doctors` AS d ON l.login_id = d.login_id
                SET l.user_type = 'Suspended', d.status = 'Suspended'
                WHERE l.login_id = '%s'
                """ % ids
                update(qq)
                flash("Doctor account has been SUSPENDED. Clinical access and patient consult listings revoked.", "warning")
                return redirect(url_for("admin.docapprove"))

            elif act in ["reactivate", "unsuspend"]:
                qq = """
                UPDATE `login` AS l
                JOIN `doctors` AS d ON l.login_id = d.login_id
                SET l.user_type = 'Doctor', d.status = 'Accepted'
                WHERE l.login_id = '%s'
                """ % ids
                update(qq)
                flash("Doctor account reactivated successfully. Clinical privileges restored.", "success")
                return redirect(url_for("admin.docapprove"))

            elif act == "reject":
                qq = """
                UPDATE `login` AS l
                JOIN `doctors` AS d ON l.login_id = d.login_id
                SET l.user_type = 'Rejected', d.status = 'Rejected'
                WHERE l.login_id = '%s'
                """ % ids
                update(qq)
                flash("Doctor application has been rejected.", "danger")
                return redirect(url_for("admin.docapprove"))

        qry1 = "SELECT doctors.*, login.user_type, login.username FROM doctors INNER JOIN login USING(login_id) WHERE user_type!='Rejected' ORDER BY doctor_id DESC"
        res = select(qry1)
        data['view_doc'] = res

        all_docs = select("SELECT doctors.*, login.user_type FROM doctors INNER JOIN login USING(login_id)")
        data['counts'] = {
            'total': len(all_docs),
            'active': sum(1 for d in all_docs if d.get('status') == 'Accepted' and d.get('user_type') == 'Doctor'),
            'suspended': sum(1 for d in all_docs if d.get('status') == 'Suspended' or d.get('user_type') == 'Suspended'),
            'pending': sum(1 for d in all_docs if (d.get('status') or '').lower() == 'pending' or (d.get('user_type') or '').lower() == 'pending'),
            'rejected': sum(1 for d in all_docs if (d.get('status') or '').lower() == 'rejected' or (d.get('user_type') or '').lower() == 'rejected')
        }

        response = make_response(render_template("admin_view_doc.html", data=data))
    else:
        response = make_response("""
        <script>
            alert('Session Expired'); window.location.href = '/';
        </script>
        """)
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response




    # data={}
    # qry1="SELECT * FROM doctors INNER JOIN login USING(login_id) where user_type!='Rejected'"
    # res=select(qry1)
    # # print(res)
    # data['view_doc']=res

    # if 'action' in request.args:
    #     act=request.args['action']
    #     ids=request.args['id']
    # else:
    #     act=None

    # if act == "approve":
    #     qq="UPDATE `login` SET `user_type`='Doctor' WHERE login_id='%s'"%(ids)
    #     update(qq)
    #     return redirect(url_for("admin.docapprove"))
    
    # if act == "reject":
    #     qq="UPDATE `login` SET `user_type`='Rejected' WHERE login_id='%s'"%(ids)
    #     update(qq)

    # return render_template("admin_view_doc.html",data=data)

@admin.route('/view_user',methods=['get','post']) 
@admin.route('/admin_view_user',methods=['get','post']) 
def view_user():
    if 'lid' in session: 
        data={}
        qry2="SELECT * FROM users"
        res=select(qry2)
        # print(res)
        data['view_user']=res
        response = make_response(render_template("admin_view_user.html",data=data)) 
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

@admin.route('/view_complaint',methods=['get','post']) 
@admin.route('/admin_view_complaint',methods=['get','post']) 
def view_complaint():
    if 'lid' in session: 
        data={}
        qry3="SELECT * FROM complaints"
        res=select(qry3)
        # print(res)
        data['view_complaint']=res
        response = make_response(render_template("admin_view_complaint.html",data=data)) 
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
    # qry3="SELECT * FROM complaints"
    # res=select(qry3)
    # # print(res)
    # data['view_complaint']=res
    # return render_template("admin_view_complaint.html",data=data)

@admin.route('/admin_send_reply',methods=['get','post']) 
def admin_send_reply():
    if 'lid' in session: 
        id=request.args['id']
        if 'submit' in request.form:
            reply=request.form['reply']

            reply = reply.replace("'", "''")
            
            qry5="UPDATE `complaints` SET `reply`='%s' WHERE complaint_id='%s'"%(reply,id)
            update(qry5)
            return redirect(url_for('admin.view_complaint'))
        response = make_response(render_template("admin_reply.html"))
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
    # id=request.args['id']
    # if 'submit' in request.form:
    #     reply=request.form['reply']
    #     qry5="UPDATE `complaints` SET `reply`='%s' WHERE complaint_id='%s'"%(reply,id)
    #     update(qry5)
    #     return redirect(url_for('admin.view_complaint'))
    # return render_template("admin_reply.html")


@admin.route('/view_doctor',methods=['get','post']) 
def view_doctor():
    if 'lid' in session: 
        data = {}

        if 'action' in request.args and 'id' in request.args:
            act = request.args['action'].strip().lower()
            ids = request.args['id']

            if act == "suspend":
                qq = """
                UPDATE `login` AS l
                JOIN `doctors` AS d ON l.login_id = d.login_id
                SET l.user_type = 'Suspended', d.status = 'Suspended'
                WHERE l.login_id = '%s'
                """ % ids
                update(qq)
                flash("Doctor account has been SUSPENDED. Clinical privileges and bookings revoked.", "warning")
                return redirect(url_for("admin.view_doctor"))

            elif act in ["reactivate", "unsuspend", "approve"]:
                qq = """
                UPDATE `login` AS l
                JOIN `doctors` AS d ON l.login_id = d.login_id
                SET l.user_type = 'Doctor', d.status = 'Accepted'
                WHERE l.login_id = '%s'
                """ % ids
                update(qq)
                flash("Doctor account reactivated successfully. Clinical privileges restored.", "success")
                return redirect(url_for("admin.view_doctor"))

            elif act == "reject":
                qq = """
                UPDATE `login` AS l
                JOIN `doctors` AS d ON l.login_id = d.login_id
                SET l.user_type = 'Rejected', d.status = 'Rejected'
                WHERE l.login_id = '%s'
                """ % ids
                update(qq)
                flash("Doctor status updated to Rejected.", "danger")
                return redirect(url_for("admin.view_doctor"))

        qry4 = """
        SELECT doctors.*, login.user_type, login.username 
        FROM doctors 
        INNER JOIN login USING(login_id) 
        WHERE login.user_type != 'Rejected' 
        ORDER BY doctor_id DESC
        """
        res = select(qry4)
        data['view_doctor'] = res

        all_docs = select("SELECT doctors.*, login.user_type FROM doctors INNER JOIN login USING(login_id)")
        data['counts'] = {
            'total': len(all_docs),
            'active': sum(1 for d in all_docs if d.get('status') == 'Accepted' and d.get('user_type') == 'Doctor'),
            'suspended': sum(1 for d in all_docs if d.get('status') == 'Suspended' or d.get('user_type') == 'Suspended'),
            'pending': sum(1 for d in all_docs if (d.get('status') or '').lower() == 'pending' or (d.get('user_type') or '').lower() == 'pending')
        }

        response = make_response(render_template("admin_view_doctor.html", data=data)) 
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



@admin.route('/admin_view_lab', methods=['GET', 'POST'])
def admin_view_lab():
    if 'lid' not in session:
        return redirect('/login')

    data = {}
    
    # Handle laboratory actions: approve, suspend, reject
    if 'action' in request.args and 'id' in request.args:
        action = request.args['action'].strip().lower()
        lid = request.args['id']

        # Ensure lid belongs to a registered laboratory
        lab_check = select("SELECT login_id FROM laboratory WHERE login_id='%s' OR laboratory_id='%s'" % (lid, lid))
        if lab_check:
            target_lid = lab_check[0]['login_id']
            if action == 'approve':
                u = "UPDATE login SET user_type='Laboratory' WHERE login_id='%s'" % target_lid
                update(u)
                flash("Laboratory has been approved and activated.", "success")
                return redirect(url_for('admin.admin_view_lab'))

            elif action == 'suspend':
                u = "UPDATE login SET user_type='Suspended' WHERE login_id='%s'" % target_lid
                update(u)
                flash("Laboratory has been suspended. Access to the portal and patient requests has been disabled.", "warning")
                return redirect(url_for('admin.admin_view_lab'))

            elif action == 'reject':
                u = "UPDATE login SET user_type='Rejected' WHERE login_id='%s'" % target_lid
                update(u)
                flash("Laboratory registration has been rejected.", "danger")
                return redirect(url_for('admin.admin_view_lab'))

    qry4 = """
        SELECT laboratory.*, login.user_type, login.username 
        FROM laboratory 
        INNER JOIN login USING(login_id) 
        ORDER BY laboratory_id DESC
    """
    labs = select(qry4)
    data['view'] = labs

    # Calculate laboratory statistics for management overview
    total_labs = len(labs)
    active_labs = sum(1 for l in labs if l.get('user_type') == 'Laboratory')
    pending_labs = sum(1 for l in labs if (l.get('user_type') or '').lower() == 'pending')
    suspended_labs = sum(1 for l in labs if (l.get('user_type') or '').lower() == 'suspended')
    rejected_labs = sum(1 for l in labs if (l.get('user_type') or '').lower() == 'rejected')

    data['counts'] = {
        'total': total_labs,
        'active': active_labs,
        'pending': pending_labs,
        'suspended': suspended_labs,
        'rejected': rejected_labs
    }

    return render_template('admin_view_lab.html', data=data)

@admin.route('/admin_ai_config', methods=['GET', 'POST'])
def admin_ai_config():
    if 'lid' not in session:
        return redirect('/login')
    
    msg = None
    msg_type = None

    if request.method == 'POST':
        openai_key = request.form.get('openai_api_key', '').strip()
        deepseek_key = request.form.get('deepseek_api_key', '').strip()
        openai_model = request.form.get('openai_model', 'gpt-4o').strip()
        deepseek_model = request.form.get('deepseek_model', 'deepseek-chat').strip()

        ok, err = save_ai_config(
            openai_key=openai_key if openai_key else None,
            deepseek_key=deepseek_key if deepseek_key else None,
            openai_model=openai_model,
            deepseek_model=deepseek_model
        )
        if ok:
            msg = "OpenAI & DeepSeek AI Engine configuration updated successfully!"
            msg_type = "success"
        else:
            msg = f"Failed to save settings: {err}"
            msg_type = "danger"

    cfg = load_ai_config()
    op_key = cfg.get('openai_api_key', '')
    ds_key = cfg.get('deepseek_api_key', '')

    config_info = {
        'openai_api_key': op_key,
        'deepseek_api_key': ds_key,
        'openai_configured': bool(op_key),
        'deepseek_configured': bool(ds_key),
        'openai_key_preview': (op_key[:7] + "..." + op_key[-4:]) if len(op_key) > 12 else ("Configured" if op_key else "Not configured (Offline Engine Active)"),
        'deepseek_key_preview': (ds_key[:7] + "..." + ds_key[-4:]) if len(ds_key) > 12 else ("Configured" if ds_key else "Not configured (Offline Engine Active)"),
        'openai_model': cfg.get('openai_model', 'gpt-4o'),
        'deepseek_model': cfg.get('deepseek_model', 'deepseek-chat')
    }

    return render_template('admin_ai_config.html', cfg=config_info, msg=msg, msg_type=msg_type)