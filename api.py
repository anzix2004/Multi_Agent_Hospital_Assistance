import uuid
import json
from flask import * 
from Geminiapi import generate_gemini_response
from database import * 
from clinical_ai_engine import get_next_step, synthesize_clinical_summary
from multi_agent_decision import load_ai_config, save_ai_config
from lab_ocr_agent import safe_json_loads


api=Blueprint('api',__name__) 

@api.route('/user_home',methods=['get','post'])
def user_home():
    if 'lid' not in session and 'uid' not in session:
        return redirect('/login')

    uid = session.get('uid')
    if not uid and 'lid' in session:
        u = select("SELECT user_id FROM users WHERE login_id='%s'" % session['lid'])
        if u:
            session['uid'] = u[0]['user_id']
            uid = session['uid']

    user_info = select("""
        SELECT users.*, login.username 
        FROM users 
        INNER JOIN login USING(login_id) 
        WHERE user_id='%s'
    """ % uid)
    user_data = user_info[0] if user_info else {}

    # Patient Stats
    res_b = select("SELECT COUNT(*) AS c FROM bookings WHERE user_id='%s'" % uid)
    booking_count = res_b[0]['c'] if res_b else 0

    res_p = select("SELECT COUNT(*) AS c FROM prescriptions WHERE user_id='%s'" % uid)
    prescription_count = res_p[0]['c'] if res_p else 0

    res_l = select("SELECT COUNT(*) AS c FROM request WHERE user_id='%s'" % uid)
    lab_request_count = res_l[0]['c'] if res_l else 0

    res_cr = select("SELECT COUNT(*) AS c FROM clinical_reports WHERE user_id='%s'" % uid)
    ai_report_count = res_cr[0]['c'] if res_cr else 0

    # Recent Prescriptions
    recent_prescriptions = select("""
        SELECT p.*, d.first_name AS d_fname, d.last_name AS d_lname, d.qualification, d.path AS doc_photo
        FROM prescriptions p
        LEFT JOIN doctors d ON p.doctor_id = d.doctor_id
        WHERE p.user_id = '%s'
        ORDER BY p.prescription_id DESC
        LIMIT 4
    """ % uid)

    # Recent Bookings
    recent_bookings = select("""
        SELECT b.*, d.first_name AS d_fname, d.last_name AS d_lname, d.qualification, d.path AS doc_photo,
               ct.day, ct.start_time, ct.end_time
        FROM bookings b
        INNER JOIN consulting_times ct USING(consulting_id)
        INNER JOIN doctors d ON ct.doctor_id = d.doctor_id
        WHERE b.user_id = '%s'
        ORDER BY b.booking_id DESC
        LIMIT 4
    """ % uid)

    # Recent Lab Requests
    recent_lab_requests = select("""
        SELECT r.*, l.name AS lab_name, l.place AS lab_place
        FROM request r
        INNER JOIN laboratory l USING(laboratory_id)
        WHERE r.user_id = '%s'
        ORDER BY r.request_id DESC
        LIMIT 3
    """ % uid)

    stats = {
        'booking_count': booking_count,
        'prescription_count': prescription_count,
        'lab_request_count': lab_request_count,
        'ai_report_count': ai_report_count,
        'recent_prescriptions': recent_prescriptions,
        'recent_bookings': recent_bookings,
        'recent_lab_requests': recent_lab_requests
    }

    response = make_response(render_template("user_home.html", user=user_data, stats=stats))
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response
@api.route('/user_view_request', methods=['get', 'post'])
def user_view_request():
    if 'uid' not in session and 'lid' in session:
        u = select("SELECT user_id FROM users WHERE login_id='%s'" % session['lid'])
        if u:
            session['uid'] = u[0]['user_id']
    if 'uid' not in session:
        return redirect('/login')

    data = {}
    r = """
    SELECT request.*, 
           laboratory.name AS lab_name, laboratory.place AS lab_place,
           doctors.first_name AS doc_fname, doctors.last_name AS doc_lname, doctors.qualification AS doc_qual,
           doctors.doctor_id
    FROM request 
    INNER JOIN users USING(user_id)
    INNER JOIN laboratory USING(laboratory_id)
    LEFT JOIN doctors ON request.doctor_id = doctors.doctor_id
    WHERE request.user_id='%s'
    ORDER BY request.request_id DESC
    """ % (session['uid'])
    data['view'] = select(r)
    return render_template("user_view_request.html", data=data)


@api.route('/user_view_lab_analysis')
def user_view_lab_analysis():
    if 'uid' not in session and 'lid' in session:
        u = select("SELECT user_id FROM users WHERE login_id='%s'" % session['lid'])
        if u:
            session['uid'] = u[0]['user_id']
    if 'uid' not in session:
        return redirect('/login')

    req_id = request.args.get('request_id')
    if not req_id:
        return redirect('/user_view_request')

    r = select("""
        SELECT request.*, 
               laboratory.name AS lab_name, laboratory.place AS lab_place,
               doctors.first_name AS doc_fname, doctors.last_name AS doc_lname, doctors.qualification AS doc_qual,
               doctors.path AS doc_photo, doctors.doctor_id
        FROM request
        INNER JOIN laboratory USING(laboratory_id)
        LEFT JOIN doctors ON request.doctor_id = doctors.doctor_id
        WHERE request.request_id = '%s' AND request.user_id = '%s'
    """ % (req_id, session['uid']))

    if not r:
        flash("Lab report not found", "warning")
        return redirect('/user_view_request')

    report = r[0]
    analysis = safe_json_loads(report.get('ai_analysis'))

    return render_template("user_view_lab_analysis.html", report=report, analysis=analysis)

@api.route('/user_request_amount',methods=['get','post'])
def user_request_amount():
    data={}
    request_id = request.args.get('request_id') or request.form.get('booking_id')
    amount = request.args.get('amount', '500')
    if 'submit' in request.form and request_id:
        u="update request set status='paid' where request_id='%s'"%(request_id)
        update(u)
        flash("Diagnostic fee payment processed successfully!", "success")
        return redirect(url_for('api.user_view_request'))
    return render_template("user_request_amount.html", data=data, request_id=request_id, amount=amount)

@api.route('/userview_doctors', methods=['GET', 'POST'])
@api.route('/userview_doctor', methods=['GET', 'POST'])
def userview_doctors():
    data = {}

    rating_filter = request.form.get('rating')  # Get user input for rating filter

    # Fetch active, approved doctors with their average rating
    qry = """
    SELECT doctors.*, 
           IFNULL(ROUND(AVG(ratings.rate), 1), 'No Rating') AS avg_rating
    FROM doctors
    INNER JOIN login USING(login_id)
    LEFT JOIN ratings ON doctors.doctor_id = ratings.doctor_id
    WHERE doctors.status = 'Accepted' AND login.user_type = 'Doctor'
    GROUP BY doctors.doctor_id
    """

    # Apply rating filter if provided
    if rating_filter:
        qry += f" HAVING avg_rating >= {rating_filter}"

    data['view_doctor'] = select(qry)
    
    return render_template('userview_doctor.html', data=data)

  

@api.route('/send_complaint')
def send_complaint():
    data={}
    complaint=request.args['complaint']
    lid=request.args['logid']

    qry3="insert into complaints values(null,(select user_id from users where login_id='%s'),'%s','pending',now())"%(lid,complaint)
    res3=insert(qry3)

    if res3:
        data['status']='success'
        data['data']=res3
    else:
        data['status']='failed'
    data['method']='send'
    return str(data)



   

@api.route('/view_ufees')
def view_ufees():
    data={}
    did=request.args['docid']
    
    qry5="SELECT fee.amount, fee.date_time FROM fee INNER JOIN consulting_times ON fee.consulting_id = consulting_times.consulting_id WHERE consulting_times.doctor_id ='%s'"%(did)
    res5=select(qry5)
    print(res5)
    if res5:
        data['status']='success'
        data['data']=res5
    else:
        data['status']='failed'
    data['method']="view_fees"
    return str(data)
@api.route('/user_addrating',methods=['get','post'])
def user_addrating():
    data={}
    did = request.args.get('doctor_id') or request.form.get('doctor_id')
    doc_res = select("SELECT first_name, last_name FROM doctors WHERE doctor_id='%s'" % did) if did else []
    doctor_name = (doc_res[0]['first_name'] + ' ' + doc_res[0]['last_name']) if doc_res else "Doctor"

    if 'submit' in request.form:
        rate = request.form.get('rating', '5')
        review = request.form.get('review', '').replace("'", "''")
        if did and 'uid' in session:
            r = "insert into ratings values(null,'%s','%s','%s','%s',curdate())" % (session['uid'], did, rate, review)
            insert(r)
            flash("Rating submitted successfully! Thank you for your feedback.", "success")
            return redirect(url_for('api.userview_doctors'))
    return render_template('user_add_rating.html', data=data, doctor_id=did, doctor_name=doctor_name, user_id=session.get('uid'))



@api.route('/userviewconsulting_times',methods=['get','post'])
def userviewconsulting_times():
    data={}
    did = request.args.get('doctor_id')
    if not did and 'uid' in session:
        # Default to first available doctor or redirect
        first_doc = select("SELECT doctor_id FROM doctors LIMIT 1")
        did = first_doc[0]['doctor_id'] if first_doc else '1'
    qry7 = "SELECT * FROM consulting_times LEFT JOIN fee USING(consulting_id) WHERE doctor_id='%s'" % (did)
    data['view'] = select(qry7)
    return render_template('userviewconsulting_times.html', data=data)
@api.route('/make_payment',methods=['get','post'])
def make_payment():
    data={}
    booking_id = request.args.get('booking_id') or request.form.get('booking_id')
    amount = request.args.get('amount') or request.form.get('amount') or '500'
    if booking_id:
        u="update bookings set status='Paid' where booking_id='%s'"%(booking_id)
        update(u)
        update("update payments set status='Paid' where booking_id='%s'"%(booking_id))

    if request.method == 'POST':
        flash("Consultation fee payment confirmed successfully!", "success")
        return redirect(url_for('api.user_view_booking'))
        
    return render_template('make_payment.html', data=data, booking_id=booking_id, amount=amount)

import datetime
from flask import request

import datetime

import datetime

# Function to generate 15-minute slots between start_time and end_time, accounting for crossing midnight
def generate_time_slots(start_time, end_time):
    slots = []
    
    # Convert string input times into datetime objects in the "%H:%M" format (24-hour time)
    current_time = datetime.datetime.strptime(start_time, "%H:%M")
    end_time = datetime.datetime.strptime(end_time, "%H:%M")
    
    # If the end time is earlier than the start time, it means we are crossing midnight
    if end_time < current_time:
        end_time += datetime.timedelta(days=1)  # Add one day to the end time to handle midnight crossover
    
    # Generate slots in 15-minute increments
    while current_time < end_time:
        # Calculate next time slot (15-minute increment)
        next_time = current_time + datetime.timedelta(minutes=15)
        
        # Format the slots in 24-hour railway time format (HH:MM)
        slots.append(f"{current_time.strftime('%H:%M')} - {next_time.strftime('%H:%M')}")
        
        # Move to the next slot
        current_time = next_time
    
    return slots

# Example usage
start_time = "21:15"  # Start time in 24-hour format (railway time)
end_time = "00:15"    # End time in 24-hour format





@api.route('/booking_time')
def booking_time():
    data = {}
    cid = request.args.get('consulting_id')
    if not cid:
        c_res = select("SELECT consulting_id FROM consulting_times LIMIT 1")
        if c_res:
            cid = c_res[0]['consulting_id']
        else:
            flash("No consulting sessions available currently.", "info")
            return redirect(url_for('api.userview_doctors'))
    
    qry8 = "SELECT start_time, end_time FROM consulting_times WHERE consulting_id='%s'" % (cid)
    res8 = select(qry8)

    if res8:
        start_time = res8[0]['start_time']
        end_time = res8[0]['end_time']
        
        slots = generate_time_slots(start_time, end_time)
        
        available_slots = []
        for slot in slots:
            qry = "SELECT * FROM bookings WHERE consulting_id='%s' AND time='%s'" % (cid, slot)
            res = select(qry)
            
            if not res:  # If slot is free, add it
                available_slots.append(slot)
        
        if available_slots:
            data['status'] = 'success'
            data['available_slots'] = available_slots
        else:
            data['status'] = 'failed'
            data['message'] = 'No slots available'
    else:
        data['status'] = 'failed'
        data['message'] = 'Consulting session not found'
    
    return render_template('booking_time.html', data=data, consulting_id=cid)


@api.route('/ubook')
def ubook():
    data = {}
    cid = request.args.get('conid')
    lid = request.args.get('logid') or session.get('lid')
    
    if not cid:
        c_res = select("SELECT consulting_id FROM consulting_times LIMIT 1")
        cid = c_res[0]['consulting_id'] if c_res else None

    qry_user = "SELECT user_id FROM users WHERE login_id='%s'" % (lid)
    res_user = select(qry_user)
    
    if res_user:
        user_id = res_user[0]['user_id']
        
        qry_time_slots = "SELECT start_time, end_time FROM consulting_times WHERE consulting_id='%s'" % (cid)
        res_time_slots = select(qry_time_slots)
        
        if res_time_slots:
            start_time = res_time_slots[0]['start_time']
            end_time = res_time_slots[0]['end_time']
            
            slots = generate_time_slots(start_time, end_time)
            
            available_slots = []
            for slot in slots:
                qry_check = "SELECT * FROM bookings WHERE consulting_id='%s' AND time='%s' AND status IN ('pending', 'Accepted');" % (cid, slot)
                res_check = select(qry_check)
                
                if not res_check:
                    available_slots.append(slot)
            
            if available_slots:
                chosen_slot = available_slots[0]
                
                qry_booking = "INSERT INTO bookings (user_id, consulting_id, date_time, book_date, status, time) VALUES ('%s', '%s', NOW(), CURDATE(), 'pending', '%s')" % (user_id, cid, chosen_slot)
                res_booking = insert(qry_booking)
                
                
                if res_booking:
                    booking_id = res_booking  
                    
                    qry_payment = "INSERT INTO payments (booking_id, date_time, status) VALUES ('%s', NOW(), 'pending')" % (booking_id)
                    insert(qry_payment)
                    
                    data['status'] = 'success'
                    data['data'] = booking_id
                    data['slot'] = chosen_slot
                else:
                    data['status'] = 'failed'
                    data['message'] = 'Booking failed'
            else:
                data['status'] = 'failed'
                data['message'] = 'No available slots for today'
        else:
            data['status'] = 'failed'
            data['message'] = 'Consulting session not found'
    else:
        data['status'] = 'failed'
        data['message'] = 'User not found'
    
    return render_template('ubook.html', data=data)



# @api.route('/booking_time')
# def booking_time():
#     data={}
#     cid=request.args['conid']
#     qry8="select date_time from consulting_times where consulting_id='%s'"%(cid)
#     res8=select(qry8)
#     if res8:
#         data['status']='success'
#         data['data']=res8
#     else:
#         data['status']='failed'
#     data['method']="booking_time"
#     # print(data,'+++++++++++++')
#     return str(data)

# @api.route('/ubook')
# def ubook():
#     data={}
#     cid=request.args['conid']
#     lid=request.args['logid']
#     qry9="insert into bookings values(null,(select user_id from users where login_id='%s'),'%s',now(),curdate(),'pending')"%(lid,cid)
#     res9=insert(qry9)
#     qry11="insert into payments values(null,'%s',now(),'pending')"%(res9)
#     insert(qry11)
#     if res9:
#         data['status']='success'
#         data['data']=res9
#     else:
#         data['status']='failed'
#     data['method']="book"
#     return str(data)

@api.route('/ureply')
def ureply():
    data={}
    lid=request.args['logid']
    qry10="select * from complaints where user_id=(select user_id from users where login_id='%s')"%(lid)
    res10=select(qry10)
    print(res10,"////")
    if res10:
        data['status']='success'
        data['data']=res10
    else:
        data['status']='failed'
    data['method']="ureply"
    return str(data)

# @api.route('/send_rating')
# def send_rating():
#     data={}
#     review=request.args['review']
#     star=request.args['star_rating']
#     lid=request.args['logid']
#     did=request.args['docid']
#     qry12="insert into ratings values(null,(select user_id from users where login_id='%s'),'%s','%s','%s',now())"%(lid,did,star,review)
#     res12=insert(qry12)

#     if res12:
#         data['status']='success'
      
#     else:
#         data['status']='failed'
    
#     return str(data)






# # from flask import Flask, request, jsonify
# from predict import *  # Assuming predict.py has all the relevant functions defined
# import numpy as np
# from tensorflow.keras.models import load_model
# from sklearn.preprocessing import MinMaxScaler
# import os



# # Load the Pre-trained Model and Scaler
# def load_resources():
#     try:
#         model = load_model("stroke_prediction_lstm_2.h5", compile=False)  # Avoid re-compiling if not necessary
#         scaler = np.load("scaler.npy", allow_pickle=True).item()
#         print("Model and scaler loaded successfully!")
#         return model, scaler
#     except FileNotFoundError as e:
#         print(f"Error: {e}")
#         print("Ensure the model file 'stroke_prediction_lstm.h5' and scaler file 'scaler.npy' are in the same directory.")
#         exit()

# # Step 3: Preprocess User Input
# def preprocess_input(user_input, scaler):
#     # Map user input to the expected feature names
#     input_data = {
#         "age": user_input["age"],
#         "hypertension": user_input["hypertension"],
#         "heart_disease": user_input["heart_disease"],
#         "avg_glucose_level": user_input["avg_glucose_level"],
#         "bmi": user_input["bmi"],
#         "gender_Male": 1 if user_input["gender"] == "male" else 0,
#         "ever_married_Yes": 1 if user_input["ever_married"] == "yes" else 0,
#         "work_type_Private": 1 if user_input["work_type"] == "private" else 0,
#         "work_type_Self-employed": 1 if user_input["work_type"] == "self-employed" else 0,
#         "work_type_Govt_job": 1 if user_input["work_type"] == "govt_job" else 0,
#         "work_type_Children": 1 if user_input["work_type"] == "children" else 0,
#         "Residence_type_Urban": 1 if user_input["residence_type"] == "urban" else 0,
#         "smoking_status_smokes": 1 if user_input["smoking_status"] == "smokes" else 0,
#         "smoking_status_formerly smoked": 1 if user_input["smoking_status"] == "formerly smoked" else 0,
#         "smoking_status_never smoked": 1 if user_input["smoking_status"] == "never smoked" else 0,
#     }

#     # Align with training features
#     all_features = scaler.feature_names_in_
#     input_array = np.zeros(len(all_features))
#     for i, feature in enumerate(all_features):
#         if feature in input_data:
#             input_array[i] = input_data[feature]

#     # Scale the input
#     input_scaled = scaler.transform([input_array])
#     return input_scaled.reshape(1, 1, -1)  # Reshape for LSTM input
# from tensorflow.keras.activations import sigmoid
# # Step 4: Predict Stroke Risk
# def predict_stroke(input_data, model):
#     prediction = model.predict(input_data)
#     print(prediction,"[[[[[[[[[[]]]]]]]]]]"*100)
#     probability = sigmoid(prediction)  # Apply sigmoid if needed
#     print(f"Prediction Probability: {probability}") 

#     if probability > 0.2:
#         risk = "High risk of stroke"
#     else:
#         risk = "Low risk of stroke"
#     return risk# Convert to binary (0 or 1)

# # API route to make prediction
# @api.route('/api_prediction', methods=['GET'])
# def api_prediction():
#     data = {}
#     user_input = {}
#     import tensorflow as tf
#     # print("TensorFlow version:", tf._version_)

#     user_input['age'] = float(request.args['age'])
#     user_input['gender'] = request.args['gender'].lower()
#     user_input['hypertension'] = int(request.args['hyper'])
#     user_input['heart_disease'] = int(request.args['heart'])
#     user_input['ever_married'] = request.args['mrg'].lower()
#     user_input['work_type'] = request.args['wrk_type'].lower()
#     user_input['residence_type'] = request.args['residence'].lower()
#     user_input['avg_glucose_level'] = float(request.args['glucose'])
#     user_input['bmi'] = float(request.args['bmi'])
#     user_input['smoking_status'] = request.args['smoke'].lower()

#     # Now you can print or pass user_input to preprocessing or prediction
#     print(user_input,"PPPPPPPPPPPPPPPPPPPPPPPPPP")


#     # Load model and scaler
#     model, scaler = load_resources()

#     # Preprocess the input
#     preprocessed_input = preprocess_input(user_input, scaler)
#     print(preprocess_input,"PPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPP")

#     # Make prediction
#     result = predict_stroke(preprocessed_input, model)
    
#     print(result,"===================================")
#     data["prediction"] = result

#     # # Send response
#     # if result == 1:
       
#     #     print(data['prediction'])
#     # else:
#     #     data["prediction"] = "Low risk of stroke."


#     return jsonify(data)


# =====================OLD CODE============



# from flask import Flask, request, jsonify
# from predict import *  # Assuming predict.py has all the relevant functions defined
# import numpy as np
# from tensorflow.keras.models import load_model
# from sklearn.preprocessing import MinMaxScaler
# import os
# from tensorflow.keras.activations import sigmoid



# # Load the Pre-trained Model and Scaler
# def load_resources():
#     try:
#         model = load_model("stroke_prediction_lstm_2.h5", compile=False)  # Avoid re-compiling if not necessary
#         scaler = np.load("scaler.npy", allow_pickle=True).item()
#         print("Model and scaler loaded successfully!")
#         return model, scaler
#     except FileNotFoundError as e:
#         print(f"Error: {e}")
#         print("Ensure the model file 'stroke_prediction_lstm.h5' and scaler file 'scaler.npy' are in the same directory.")
#         exit()

# # Step 3: Preprocess User Input
# def preprocess_input(user_input, scaler):
#     # Map user input to the expected feature names
#     input_data = {
#         "age": user_input["age"],
#         "hypertension": user_input["hypertension"],
#         "heart_disease": user_input["heart_disease"],
#         "avg_glucose_level": user_input["avg_glucose_level"],
#         "bmi": user_input["bmi"],
#         "gender_Male": 1 if user_input["gender"] == "male" else 0,
#         "ever_married_Yes": 1 if user_input["ever_married"] == "yes" else 0,
#         "work_type_Private": 1 if user_input["work_type"] == "private" else 0,
#         "work_type_Self-employed": 1 if user_input["work_type"] == "self-employed" else 0,
#         "work_type_Govt_job": 1 if user_input["work_type"] == "govt_job" else 0,
#         "work_type_Children": 1 if user_input["work_type"] == "children" else 0,
#         "Residence_type_Urban": 1 if user_input["residence_type"] == "urban" else 0,
#         "smoking_status_smokes": 1 if user_input["smoking_status"] == "smokes" else 0,
#         "smoking_status_formerly smoked": 1 if user_input["smoking_status"] == "formerly smoked" else 0,
#         "smoking_status_never smoked": 1 if user_input["smoking_status"] == "never smoked" else 0,
#     }

#     # Align with training features
#     all_features = scaler.feature_names_in_
#     input_array = np.zeros(len(all_features))
#     for i, feature in enumerate(all_features):
#         if feature in input_data:
#             input_array[i] = input_data[feature]

#     # Scale the input
#     input_scaled = scaler.transform([input_array])
#     return input_scaled.reshape(1, 1, -1)  # Reshape for LSTM input

# # Step 4: Predict Stroke Risk
# def predict_stroke(input_data, model):
#     prediction = model.predict(input_data)
#     print(f"Raw Prediction: {prediction}")
    
#     # If your model outputs a probability, you can directly use it
#     probability = prediction[0][0]  # Access the probability value
#     print(f"Prediction Probability: {probability}")

#     # Check the probability and return risk
#     if probability > 1e-06  :  # Assuming the model outputs probability between 0 and 1
#         risk = "High risk of stroke"
#     else:
#         risk = "Low risk of stroke"
#     return risk

# # API route to make prediction
# @api.route('/api_prediction', methods=['GET'])
# def api_prediction():
#     data = {}
#     user_input = {}

#     # Capture user input from request arguments
#     user_input['age'] = float(request.args['age'])
#     user_input['gender'] = request.args['gender'].lower()
#     user_input['hypertension'] = int(request.args['hyper'])
#     user_input['heart_disease'] = int(request.args['heart'])
#     user_input['ever_married'] = request.args['mrg'].lower()
#     user_input['work_type'] = request.args['wrk_type'].lower()
#     user_input['residence_type'] = request.args['residence'].lower()
#     user_input['avg_glucose_level'] = float(request.args['glucose'])
#     user_input['bmi'] = float(request.args['bmi'])
#     user_input['smoking_status'] = request.args['smoke'].lower()

#     # Load model and scaler
#     model, scaler = load_resources()

#     # Preprocess the input
#     preprocessed_input = preprocess_input(user_input, scaler)

#     # Make prediction
#     result = predict_stroke(preprocessed_input, model)
    
#     print(f"Prediction result: {result}")
#     data["prediction"] = result  # Add result to response data

#     return jsonify(data)





# from flask import Flask, request, jsonify
# from predict import *  # Assuming predict.py has all the relevant functions defined
# import numpy as np
# from tensorflow.keras.models import load_model
# from sklearn.preprocessing import MinMaxScaler
# import os
# from tensorflow.keras.activations import sigmoid


# # Load the Pre-trained Model and Scaler
# def load_resources():
#     try:
#         model = load_model("stroke_prediction_lstm_2.h5", compile=False)  # Avoid re-compiling if not necessary
#         scaler = np.load("scaler.npy", allow_pickle=True).item()
#         print("Model and scaler loaded successfully!")
#         return model, scaler
#     except FileNotFoundError as e:
#         print(f"Error: {e}")
#         print("Ensure the model file 'stroke_prediction_lstm_2.h5' and scaler file 'scaler.npy' are in the same directory.")
#         exit()


# # Step 3: Preprocess User Input
# def preprocess_input(user_input, scaler):
#     # Map user input to the expected feature names
#     input_data = {
#         "age": user_input["age"],
#         "hypertension": user_input["hypertension"],
#         "heart_disease": user_input["heart_disease"],
#         "avg_glucose_level": user_input["avg_glucose_level"],
#         "bmi": user_input["bmi"],
#         "gender_Male": 1 if user_input["gender"] == "male" else 0,
#         "ever_married_Yes": 1 if user_input["ever_married"] == "yes" else 0,
#         "work_type_Private": 1 if user_input["work_type"] == "private" else 0,
#         "work_type_Self-employed": 1 if user_input["work_type"] == "self-employed" else 0,
#         "work_type_Govt_job": 1 if user_input["work_type"] == "govt_job" else 0,
#         "work_type_Children": 1 if user_input["work_type"] == "children" else 0,
#         "Residence_type_Urban": 1 if user_input["residence_type"] == "urban" else 0,
#         "smoking_status_smokes": 1 if user_input["smoking_status"] == "smokes" else 0,
#         "smoking_status_formerly smoked": 1 if user_input["smoking_status"] == "formerly smoked" else 0,
#         "smoking_status_never smoked": 1 if user_input["smoking_status"] == "never smoked" else 0,
#     }

#     # Align with training features
#     all_features = scaler.feature_names_in_
#     input_array = np.zeros(len(all_features))
#     for i, feature in enumerate(all_features):
#         if feature in input_data:
#             input_array[i] = input_data[feature]

#     # Scale the input
#     input_scaled = scaler.transform([input_array])
#     return input_scaled.reshape(1, 1, -1)  # Reshape for LSTM input


# # Step 4: Predict Stroke Risk
# def predict_stroke(input_data, model):
#     prediction = model.predict(input_data)
#     print(f"Raw Prediction: {prediction}")
    
#     # Assuming the model outputs a probability between 0 and 1
#     probability = prediction[0][0]  # Access the probability value
#     print(f"Prediction Probability: {probability}")

#     # Adjust the threshold for high risk (increase threshold if needed)
#     if probability >1e-10:  # Assuming anything greater than 0.5 indicates high risk
#         risk = "High risk of stroke"
#     else:
#         risk = "Low risk of stroke"
#     return risk


# # API route to make prediction
# @api.route('/api_prediction', methods=['GET'])
# def api_prediction():
#     data = {}
#     user_input = {}

#     # Capture user input from request arguments
#     user_input['age'] = float(request.args['age'])
#     user_input['gender'] = request.args['gender'].lower()
#     user_input['hypertension'] = int(request.args['hyper'])
#     user_input['heart_disease'] = int(request.args['heart'])
#     user_input['ever_married'] = request.args['mrg'].lower()
#     user_input['work_type'] = request.args['wrk_type'].lower()
#     user_input['residence_type'] = request.args['residence'].lower()
#     user_input['avg_glucose_level'] = float(request.args['glucose'])
#     user_input['bmi'] = float(request.args['bmi'])
#     user_input['smoking_status'] = request.args['smoke'].lower()

#     # Load model and scaler
#     model, scaler = load_resources()

#     # Preprocess the input
#     preprocessed_input = preprocess_input(user_input, scaler)

#     # Make prediction
#     result = predict_stroke(preprocessed_input, model)
    
#     print(f"Prediction result: {result}")
#     data["prediction"] = result  # Add result to response data

#     return jsonify(data)




from flask import Flask, request, jsonify
try:
    from tensorflow.keras.models import load_model
    import tensorflow as tf
except ImportError:
    load_model = None
    tf = None

from sklearn.preprocessing import MinMaxScaler
import pandas as pd
import numpy as np
import os

app = Flask(__name__)

# Load the Pre-trained Model and Scaler
_MODEL_CACHE = None
_SCALER_CACHE = None

def load_resources():
    global _MODEL_CACHE, _SCALER_CACHE
    if _MODEL_CACHE is not None and _SCALER_CACHE is not None:
        return _MODEL_CACHE, _SCALER_CACHE
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        model_path = os.path.join(current_dir, "stroke_prediction_lstm_2.h5")
        scaler_path = os.path.join(current_dir, "scaler.npy")
        _MODEL_CACHE = load_model(model_path, compile=False)
        _SCALER_CACHE = np.load(scaler_path, allow_pickle=True).item()
        print("Model and scaler loaded successfully!")
        return _MODEL_CACHE, _SCALER_CACHE
    except Exception as e:
        print(f"Error loading model/scaler: {e}")
        raise







# Preprocess user input
def preprocess_input(user_input, scaler):
    input_data = {
        "age": user_input.get("age", 0),
        "hypertension": user_input.get("hypertension", 0),
        "heart_disease": user_input.get("heart_disease", 0),
        "avg_glucose_level": user_input.get("avg_glucose_level", 0),
        "bmi": user_input.get("bmi", 0),
        "gender_Male": 1 if user_input.get("gender") == "male" else 0,
        "gender_Other": 1 if user_input.get("gender") == "other" else 0,  
        "ever_married_Yes": 1 if user_input.get("ever_married") == "yes" else 0,
        "work_type_Never_worked": 1 if user_input.get("work_type") == "never_worked" else 0,
        "work_type_Private": 1 if user_input.get("work_type") == "private" else 0,
        "work_type_Self-employed": 1 if user_input.get("work_type") == "self-employed" else 0,
        "work_type_children": 1 if user_input.get("work_type") == "children" else 0,
        "Residence_type_Urban": 1 if user_input.get("residence_type") == "urban" else 0,
        "smoking_status_formerly smoked": 1 if user_input.get("smoking_status") == "formerly smoked" else 0,
        "smoking_status_never smoked": 1 if user_input.get("smoking_status") == "never smoked" else 0,
        "smoking_status_smokes": 1 if user_input.get("smoking_status") == "smokes" else 0,
    }

    input_df = pd.DataFrame([input_data])

    try:
        input_df = input_df[scaler.feature_names_in_]
    except KeyError as e:
        print(f"Error: Missing columns in input data: {e}")
        return None  

    input_scaled = scaler.transform(input_df)

    input_reshaped = input_scaled.reshape(1, 1, -1)  

    return input_reshaped, user_input  # Return both scaled and original input


# Define the Prediction Function
def make_prediction(input_data, model):
    if tf is not None and hasattr(tf, 'function'):
        return model(input_data, training=False)
    elif hasattr(model, '__call__'):
        return model(input_data)
    else:
        raise RuntimeError("TensorFlow is required for this model prediction.")

# Predict Stroke Risk with Additional Conditions
def predict_stroke(input_data, model, threshold=0.5):
    input_scaled, user_input = input_data  # Extract scaled and original data

    raw_prediction = make_prediction(input_scaled, model)[0][0].numpy()

    # **Check if model output needs sigmoid**
    if raw_prediction < 0 or raw_prediction > 1:
        probability = 1 / (1 + np.exp(-raw_prediction))  # Apply sigmoid for logits
    else:
        probability = raw_prediction  # Already a probability

    # **Additional High-Risk Conditions**
    high_risk_conditions = (
        (user_input["age"] >= 65 and user_input["hypertension"] == 1) or
        (user_input["age"] >= 55 and user_input["heart_disease"] == 1) or
        (user_input["avg_glucose_level"] >= 180) or  # High glucose
        (user_input["bmi"] >= 35 and user_input["smoking_status"] == "smokes")  # Obesity + smoking
    )

    print(f"Raw Model Output: {raw_prediction}")
    print(f"Final Probability (after sigmoid if applied): {probability}")
    print(f"Threshold: {threshold}")

    if probability > threshold or high_risk_conditions:
        return "HIGH STROKE CONDITION"
    else:
        return "LOW STROKE CONDITION"


    
 

# API Route to Make Predictions
@api.route('/api_prediction', methods=['GET', 'POST'])
def api_prediction():
    if 'uid' not in session:
        if 'lid' in session:
            u = select("SELECT user_id FROM users WHERE login_id='%s'" % session['lid'])
            if u:
                session['uid'] = u[0]['user_id']
            else:
                return redirect('/login')
        else:
            return redirect('/login')
    data = {}
    
    if request.method == 'POST' or 'submit' in request.form:
        user_input = {
            'age': float(request.form['age']),
            'gender': request.form['gender'].lower(),
            'hypertension': int(request.form['hyper']),
            'heart_disease': int(request.form['heart']),
            'ever_married': request.form['mrg'].lower(),
            'work_type': request.form['wrk_type'].lower(),
            'residence_type': request.form['residence'].lower(),
            'avg_glucose_level': float(request.form['glucose']),
            'bmi': float(request.form['bmi']),
            'smoking_status': request.form['smoke'].lower(),
        }

        # Load model and scaler
        model, scaler = load_resources()

        # Preprocess input
        preprocessed_input = preprocess_input(user_input, scaler)
        print(f"Preprocessed Input: {preprocessed_input}")

        # Make prediction
        result = predict_stroke(preprocessed_input, model)
        print(f"Prediction Result: {result}")

        # Convert result to a meaningful string
        prediction_text = "High Stroke Risk" if result == 1 else "Low Stroke Risk"

        # Insert into prediction table
        qry = """
        INSERT INTO prediction 
        VALUES (null,'%s', '%s',curdate())
        """ % (
           session['uid'],prediction_text
        )
        
        insert(qry)  # Assuming `insert()` is a function to execute SQL queries

        # Pass the prediction result to the frontend
        data['prediction'] = prediction_text

    return render_template('medical_form.html', data=data)

@api.route('/prediction_history', methods=['GET'])
def prediction_history():
    if 'uid' not in session:
        if 'lid' in session:
            u = select("SELECT user_id FROM users WHERE login_id='%s'" % session['lid'])
            if u:
                session['uid'] = u[0]['user_id']
            else:
                return redirect('/login')
        else:
            return redirect('/login')
    # Fetch prediction history from the database
    qry = "SELECT result, date FROM prediction where user_id='%s' ORDER BY date DESC"%(session['uid'])
    history = select(qry)  # Fetch data

    return render_template('prediction_history.html', history=history)
@api.route('/user_view_laboratory', methods=['GET'])
def user_view_laboratory():
    if 'uid' not in session:
        return redirect('/login')
    data={}
    # Only active, approved laboratories should be available for patient requests
    qry = "SELECT laboratory.* FROM laboratory INNER JOIN login USING(login_id) WHERE login.user_type='Laboratory'"
    data['view_laboratories'] = select(qry)
    if 'action' in request.args:
        action=request.args['action']
        id=request.args.get('lab_id')
    else:
        action=None
    if action=='request' and id:
        # Auto-associate treating doctor if user has an active booking or report
        doc_q = select("""
            SELECT ct.doctor_id 
            FROM bookings b 
            INNER JOIN consulting_times ct USING(consulting_id) 
            WHERE b.user_id = '%s' AND b.status IN ('Accepted', 'Paid', 'pending') 
            ORDER BY b.booking_id DESC LIMIT 1
        """ % session['uid'])
        doc_id_val = f"'{doc_q[0]['doctor_id']}'" if doc_q else "NULL"
        
        r = "INSERT INTO request (laboratory_id, user_id, amount, file, date, status, doctor_id) VALUES ('%s', '%s', 'pending', 'pending', CURDATE(), 'pending', %s)" % (id, session['uid'], doc_id_val)
        insert(r)
        flash("Lab diagnostic request submitted successfully!", "success")
        return redirect(url_for('api.user_view_request'))
        
    return render_template('user_view_laboratory.html', data=data)


@api.route('/send_msg', methods=['GET', 'POST'])
def send_msg():
    if 'lid' not in session:
        if 'uid' in session:
            u = select("SELECT login_id FROM users WHERE user_id='%s'" % session['uid'])
            if u:
                session['lid'] = u[0]['login_id']
            else:
                return redirect('/login')
        else:
            return redirect('/login')

    did = request.args.get('doctor_id') or request.form.get('doctor_id')
    if not did:
        return redirect('/userview_doctors')

    # Get doctor details
    doc_rows = select("SELECT doctors.*, login.user_type FROM doctors INNER JOIN login USING(login_id) WHERE doctor_id='%s'" % did)
    if not doc_rows:
        return redirect('/userview_doctors')
    doctor = doc_rows[0]
    dlid = doctor['login_id']

    # Get patient details
    user_rows = select("SELECT users.* FROM users WHERE login_id='%s'" % session['lid'])
    patient = user_rows[0] if user_rows else {}

    # Handle sending a message
    if request.method == 'POST':
        msg = request.form.get('msg', '').strip()
        if msg:
            clean_msg = msg.replace("'", "''")
            insert("INSERT INTO chat VALUES(null, '%s', 'user', '%s', 'doctor', '%s', NOW())" % (session['lid'], dlid, clean_msg))

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.args.get('ajax') == '1':
            return jsonify({'status': 'success'})
        return redirect(url_for('api.send_msg', doctor_id=did))

    # Fetch conversation history
    f = """
    SELECT * FROM chat 
    WHERE (sender_id='%s' AND receiver_id='%s') 
       OR (sender_id='%s' AND receiver_id='%s') 
    ORDER BY date_time ASC
    """ % (session['lid'], dlid, dlid, session['lid'])
    chat_rows = select(f)

    # Format date_time for display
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

    data = {
        'view_chat': formatted_chat,
        'doctor': doctor,
        'patient': patient,
        'doctor_id': did
    }
    return render_template('send_msg.html', data=data)


@api.route('/api_get_chat', methods=['GET'])
def api_get_chat():
    lid = session.get('lid')
    if not lid and 'uid' in session:
        u = select("SELECT login_id FROM users WHERE user_id='%s'" % session['uid'])
        if u:
            lid = u[0]['login_id']
            session['lid'] = lid
    if not lid:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

    did = request.args.get('doctor_id') or request.form.get('doctor_id')
    if not did:
        return jsonify({'status': 'error', 'message': 'Missing doctor_id'}), 400

    doc_rows = select("SELECT login_id FROM doctors WHERE doctor_id='%s'" % did)
    if not doc_rows:
        return jsonify({'status': 'error', 'message': 'Doctor not found'}), 404
    dlid = doc_rows[0]['login_id']

    chat_rows = select("""
        SELECT * FROM chat 
        WHERE (sender_id='%s' AND receiver_id='%s') 
           OR (sender_id='%s' AND receiver_id='%s') 
        ORDER BY date_time ASC
    """ % (lid, dlid, dlid, lid))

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


@api.route('/user_messages', methods=['GET'])
def user_messages():
    if 'lid' not in session:
        return redirect('/login')

    # Fetch all doctors with conversation history
    conv_query = """
    SELECT 
        d.doctor_id,
        d.first_name,
        d.last_name,
        d.qualification,
        d.place,
        d.path AS doc_photo,
        MAX(c.date_time) AS last_message_time,
        (SELECT message FROM chat 
         WHERE (sender_id = d.login_id AND receiver_id = '%s') 
            OR (sender_id = '%s' AND receiver_id = d.login_id) 
         ORDER BY chat_id DESC LIMIT 1) AS last_message
    FROM doctors d
    INNER JOIN chat c ON (c.sender_id = d.login_id AND c.receiver_id = '%s') 
                      OR (c.sender_id = '%s' AND c.receiver_id = d.login_id)
    GROUP BY d.doctor_id, d.login_id, d.first_name, d.last_name, d.qualification, d.place, d.path
    ORDER BY last_message_time DESC
    """ % (session['lid'], session['lid'], session['lid'], session['lid'])
    
    conversations = select(conv_query)

    # Active practicing doctors
    all_active_docs = select("""
        SELECT DISTINCT d.doctor_id, d.first_name, d.last_name, d.qualification, d.place, d.path AS doc_photo
        FROM doctors d
        INNER JOIN login l USING(login_id)
        WHERE l.user_type = 'Doctor' AND d.status = 'Accepted'
        LIMIT 6
    """)

    return render_template('user_messages.html', conversations=conversations, active_doctors=all_active_docs)



@api.route('/user_view_booking',methods=['get','post'])
def user_view_booking():
    lid = session.get('lid')
    if not lid and 'uid' in session:
        u = select("SELECT login_id FROM users WHERE user_id='%s'" % session['uid'])
        if u:
            lid = u[0]['login_id']
            session['lid'] = lid
    if not lid:
        return redirect('/login')

    data={}
    
    qry15="""
SELECT 
    d.doctor_id,
    d.first_name,
    d.last_name,
    b.booking_id,
    b.status,
    b.book_date,
    b.date_time,
    COALESCE(f.amount, '500') AS amount,
    b.time
FROM 
    bookings b
JOIN 
    consulting_times ct ON b.consulting_id = ct.consulting_id
JOIN 
    doctors d ON ct.doctor_id = d.doctor_id
LEFT JOIN 
    fee f ON ct.consulting_id = f.consulting_id
WHERE 
    b.user_id = (SELECT user_id FROM users WHERE login_id='%s')
ORDER BY 
b.date_time DESC
""" % (lid)
    data['view_booking']=select(qry15)
    return render_template('user_view_booking.html',data=data)

@api.route('/cancel_booking/<int:booking_id>', methods=['GET', 'POST'])
def cancel_booking(booking_id):
    lid = session.get('lid')
    if not lid and 'uid' in session:
        u = select("SELECT login_id FROM users WHERE user_id='%s'" % session['uid'])
        if u:
            lid = u[0]['login_id']
            session['lid'] = lid
    if not lid:
        return redirect('/login')

    # Update the booking status to "Cancelled"
    qry_update = """
    UPDATE bookings 
    SET status = 'Cancelled', time = 'Cancelled' 
    WHERE booking_id = %s AND user_id = (SELECT user_id FROM users WHERE login_id='%s')
    """ % (booking_id, lid)
    
    update(qry_update)
    
    flash("Booking has been successfully cancelled.", "success")
    return redirect(url_for('api.user_view_booking'))

@api.route('/user_doctor_chat')
def user_doctor_chat():
    data={}
    sender_id=request.args['sender_id']
    receiver_id=request.args['receiver_id']
    details=request.args['details']


    a="insert into chat values(null,'%s','user',(select login_id from doctors where doctor_id='%s'),'doctor','%s',now())"%(sender_id,receiver_id,details)
    res=insert(a)
    if res:
        data['status']="success"
    else:
        data['status']="failed"
    data['method']="chat"

    return str(data)


@api.route('/doctor_chat_details')
def doctor_chat_details():
    data={}
    sender_id=request.args['sender_id']
    receiver_id=request.args['receiver_id']
    f="SELECT * FROM chat WHERE sender_id='%s' AND receiver_id=(select login_id from doctors where doctor_id='%s') UNION SELECT * FROM chat WHERE sender_id=(select login_id from doctors where doctor_id='%s') AND receiver_id='%s' ORDER BY date_time"%(sender_id,receiver_id,receiver_id,sender_id)
    rg=select(f)
    if rg:
        data['status']="success"
        data['data']=rg
    else:
        data['status']="failed"
    data['method']="chatdetail"
    return str(data)


@api.route('/user_send_complaint',methods=['get','post'])
def user_send_complaint():
    if 'uid' not in session:
        if 'lid' in session:
            u = select("SELECT user_id FROM users WHERE login_id='%s'" % session['lid'])
            if u:
                session['uid'] = u[0]['user_id']
            else:
                return redirect('/login')
        else:
            return redirect('/login')

    data={}
    if request.method == 'POST' or 'submit' in request.form:
        comp = (request.form.get('comp') or request.form.get('complaint') or '').strip()
        if comp:
            clean_comp = comp.replace("'", "''")
            i="insert into complaints values(null,'%s','%s','pending',curdate())"%(session['uid'],clean_comp)
            insert(i)
            flash("Complaint registered successfully", "success")
            return redirect(url_for('api.user_send_complaint'))
    r="select * from complaints where user_id='%s'"%(session['uid'])
    data['view']=select(r)
    return render_template('user_send_complaint.html',data=data)

@api.route('/user_update_profile', methods=['GET', 'POST']) 
def user_update_profile():
    if 'uid' not in session:
        if 'lid' in session:
            u = select("SELECT user_id FROM users WHERE login_id='%s'" % session['lid'])
            if u:
                session['uid'] = u[0]['user_id']
            else:
                return redirect('/login')
        else:
            return redirect('/login')

    data = {}
    
    # Fetch user details
    qry = "SELECT * FROM users WHERE user_id='%s'" % (session['uid'])
    data['up'] = select(qry)
    
    if 'submit' in request.form:
        first_name = request.form['fname']
        last_name = request.form['lname']
        house_name = request.form['hname']
        place = request.form['place']
        phone = request.form['phone']
        email = request.form['email']

        # Check if a new image is uploaded
        if 'image' in request.files and request.files['image'].filename:
            image = request.files['image']
            path = "static/images/" + str(uuid.uuid4()) + image.filename
            image.save(path)
        else:
            # Keep the existing image path if no new image is uploaded
            path = data['up'][0]['path']

        # Update user details
        qry2 = """UPDATE users 
                  SET first_name='%s', last_name='%s', house_name='%s', place='%s', 
                      phone='%s', email='%s', path='%s' 
                  WHERE user_id='%s'""" % (first_name, last_name, house_name, place, phone, email, path, session['uid'])
        res2 = update(qry2)
        
        flash("Profile updated successfully!", "success")
        return redirect(url_for('api.user_update_profile'))

    return render_template('user_update_profile.html', data=data)

@api.route('/user_chat_bot', methods=['GET', 'POST'])
@api.route('/chatbot', methods=['GET', 'POST'])
def user_chat_bot():
    if 'uid' not in session:
        return redirect('/login')
    # Fetch user details
    u_qry = "SELECT * FROM users WHERE user_id='%s'" % session['uid']
    user_res = select(u_qry)
    user_info = user_res[0] if user_res else {}

    # Fetch active doctors for selection
    d_qry = "SELECT doctor_id, first_name, last_name, qualification FROM doctors WHERE status='Accepted'"
    doctors = select(d_qry)

    return render_template('chatbot.html', user_info=user_info, doctors=doctors)

@api.route('/api/chat_intake', methods=['POST'])
def api_chat_intake():
    req = request.get_json() or {}
    step = req.get('step', 0)
    result = get_next_step(step)
    return jsonify(result)

@api.route('/api/generate_summary', methods=['POST'])
def api_generate_summary():
    if 'uid' not in session:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401
    req = request.get_json() or {}
    conversation = req.get('conversation', [])
    
    # Get user demographics
    u_qry = "SELECT * FROM users WHERE user_id='%s'" % session['uid']
    user_res = select(u_qry)
    user_info = user_res[0] if user_res else {}
    name = f"{user_info.get('first_name', 'Patient')} {user_info.get('last_name', '')}".strip()
    
    summary = synthesize_clinical_summary(name, "Adult", "Specified", conversation)
    return jsonify({'status': 'success', 'summary': summary})

@api.route('/api/ai_config', methods=['GET', 'POST'])
def api_ai_config():
    if request.method == 'POST':
        data = request.get_json() or {}
        ok, msg = save_ai_config(
            openai_key=data.get('openai_api_key'),
            deepseek_key=data.get('deepseek_api_key'),
            openai_model=data.get('openai_model'),
            deepseek_model=data.get('deepseek_model')
        )
        return jsonify({'status': 'success' if ok else 'error', 'message': msg})
    else:
        cfg = load_ai_config()
        op_key = cfg.get('openai_api_key', '')
        ds_key = cfg.get('deepseek_api_key', '')
        return jsonify({
            'openai_configured': bool(op_key),
            'deepseek_configured': bool(ds_key),
            'openai_key_preview': (op_key[:7] + "..." + op_key[-4:]) if len(op_key) > 12 else ("Configured" if op_key else "Not configured"),
            'deepseek_key_preview': (ds_key[:7] + "..." + ds_key[-4:]) if len(ds_key) > 12 else ("Configured" if ds_key else "Not configured"),
            'openai_model': cfg.get('openai_model', 'gpt-4o'),
            'deepseek_model': cfg.get('deepseek_model', 'deepseek-chat')
        })

@api.route('/api/submit_report_to_doctor', methods=['POST'])
def api_submit_report_to_doctor():
    uid = session.get('uid')
    if not uid and 'lid' in session:
        u = select("SELECT user_id FROM users WHERE login_id='%s'" % session['lid'])
        if u:
            uid = u[0]['user_id']
            session['uid'] = uid
    req = request.get_json() or {}
    if not uid:
        uid = req.get('user_id') or req.get('patient_id')
    if not uid:
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

    doctor_id = req.get('doctor_id') or 1
    report = req.get('report') or req
    chat_history = req.get('chat_history', [])

    is_emergency = report.get('is_emergency') or report.get('emergency_flag', False)
    chief_complaint = str(report.get('chief_complaint') or report.get('predicted_condition') or 'Unspecified').replace("'", "''")
    predicted_disease = str(report.get('predicted_disease') or report.get('predicted_condition') or chief_complaint).replace("'", "''")
    severity = 'EMERGENCY - CRITICAL' if is_emergency else str(report.get('severity') or report.get('risk_level', 'Moderate')).replace("'", "''")
    status = 'CRITICAL EMERGENCY' if is_emergency else 'Sent to Doctor'
    hpc = report.get('hpc', {})
    duration = str(hpc.get('onset_duration') if isinstance(hpc, dict) else (report.get('duration') or 'Recent')).replace("'", "''")
    symptoms = str(report.get('systemic_review') or report.get('symptoms', {})).replace("'", "''")
    chat_hist_str = json.dumps(chat_history).replace("'", "''")
    clinical_sum_str = json.dumps(report).replace("'", "''")
    ai_find_str = json.dumps(report.get('ai_findings', [])).replace("'", "''")

    insert_sql = """
    INSERT INTO clinical_reports 
    (user_id, doctor_id, chief_complaint, severity, duration, symptoms, chat_history, clinical_summary, ai_findings, status, created_at)
    VALUES ('%s', '%s', '%s', '%s', '%s', '%s', '%s', '%s', '%s', '%s', NOW())
    """ % (uid, doctor_id, chief_complaint, severity, duration, symptoms, chat_hist_str, clinical_sum_str, ai_find_str, status)
    
    report_id = insert(insert_sql)
    return jsonify({'status': 'success', 'report_id': report_id})

@api.route('/user_prescriptions')
def user_prescriptions():
    if 'uid' not in session:
        return redirect('/login')
    
    qry = """
    SELECT prescriptions.*, doctors.first_name AS doc_fname, doctors.last_name AS doc_lname, 
           doctors.qualification, doctors.email AS doc_email, doctors.phone AS doc_phone
    FROM prescriptions
    INNER JOIN doctors ON prescriptions.doctor_id = doctors.doctor_id
    WHERE prescriptions.user_id = '%s'
    ORDER BY prescriptions.created_at DESC
    """ % session['uid']
    prescriptions = select(qry)

    # Parse medicines JSON for each prescription
    for p in prescriptions:
        try:
            p['med_list'] = json.loads(p['medicines'])
        except Exception:
            p['med_list'] = []

    return render_template('user_prescriptions.html', prescriptions=prescriptions)

@api.route('/view_prescription', defaults={'presc_id': None})
@api.route('/view_prescription/<int:presc_id>')
def view_prescription(presc_id):
    if 'uid' not in session and 'did' not in session:
        return redirect('/login')
    
    if not presc_id:
        presc_id = request.args.get('id') or request.args.get('presc_id')
    if not presc_id:
        return redirect('/user_prescriptions')
    
    p_qry = "SELECT * FROM prescriptions WHERE prescription_id='%s'" % presc_id
    presc_res = select(p_qry)
    if not presc_res:
        flash("Prescription not found.", "danger")
        return redirect('/user_prescriptions')
    
    presc = presc_res[0]
    
    # Get doctor details
    d_qry = "SELECT * FROM doctors WHERE doctor_id='%s'" % presc['doctor_id']
    doc_res = select(d_qry)
    doctor = doc_res[0] if doc_res else {}

    # Get patient details
    u_qry = "SELECT * FROM users WHERE user_id='%s'" % presc['user_id']
    u_res = select(u_qry)
    patient = u_res[0] if u_res else {}

    # Get report details if present
    r_qry = "SELECT * FROM clinical_reports WHERE report_id='%s'" % presc['report_id']
    r_res = select(r_qry)
    report = r_res[0] if r_res else {}

    try:
        med_list = json.loads(presc['medicines'])
    except Exception:
        med_list = []

    return render_template('view_prescription.html', presc=presc, doctor=doctor, patient=patient, report=report, med_list=med_list)

