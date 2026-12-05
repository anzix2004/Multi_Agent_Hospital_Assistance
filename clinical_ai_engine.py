"""
Multi-Agent Hospital Assistant Clinical Intelligence Engine
- Agent 1: Pre-Consultation Intake Agent (Gathers symptom history, onset, severity, timeline, allergies, meds)
- Agent 2: Clinical Summary & Diagnostic Findings Agent (Synthesizes clinical report, systemic review, AI findings)
"""

import os
import json
import re

INTAKE_QUESTIONS = [
    {
        "id": "chief_complaint",
        "question": "Welcome to Clinical AI Assistance. I am here to conduct your pre-consultation and collect some essential information. It could help your doctor to serve you better.\n\nTo begin - what brings you in to see the doctor today?",
        "suggestions": ["I am feeling weak and have a cough", "Severe headache and dizziness", "Chest tightness and fatigue", "Fever and sore throat", "Abdominal pain and nausea"]
    },
    {
        "id": "symptom_nature",
        "question": "Thank you for sharing that. Can you describe your primary symptom in more detail - for example, is it dry or are you bringing up phlegm, or describe the sensation?",
        "suggestions": ["It is a dry cough, been going on for a few days", "Productive cough with clear phlegm", "Sharp burning sensation", "Dull continuous ache", "Intermittent throbbing pain"]
    },
    {
        "id": "severity",
        "question": "On a scale of 1 to 10 (1 = minimal discomfort, 10 = worst imaginable), how would you rate the severity?",
        "suggestions": ["3 - Mild discomfort", "5 - Moderate and bothersome", "7 - Quite severe", "8 - Intense pain"]
    },
    {
        "id": "triggers_relief",
        "question": "Is there anything that makes the symptom worse, or anything that brings relief?",
        "suggestions": ["Worse when lying down", "Cold air triggers it, warm water helps", "Worse after physical exertion", "Nothing seems to relieve it", "Rest helps slightly"]
    },
    {
        "id": "associated_symptoms",
        "question": "Any other symptoms alongside that - such as runny nose, sore throat, fever, or body aches?",
        "suggestions": ["I have a runny nose, feeling tired", "Mild fever and sore throat", "Headache and body chills", "Loss of appetite", "No other symptoms"]
    },
    {
        "id": "duration",
        "question": "How long have you had these symptoms overall?",
        "suggestions": ["Just started today", "Past 2 to 3 days", "About 1 week", "More than 2 weeks"]
    },
    {
        "id": "red_flags",
        "question": "Do you have any difficulty breathing, shortness of breath, or chest pain?",
        "suggestions": ["No, nothing like that", "Slight shortness of breath on climbing stairs", "Mild chest heaviness", "Yes, having breathing difficulty"]
    },
    {
        "id": "medical_history",
        "question": "Understood. Do you have any pre-existing medical conditions, such as asthma, hypertension, diabetes, or heart disease?",
        "suggestions": ["No, none", "Hypertension (High BP)", "Type 2 Diabetes", "Asthma / Bronchial issue", "Thyroid disorder"]
    },
    {
        "id": "medications",
        "question": "Are you currently taking any medications or regular supplements?",
        "suggestions": ["No regular medications", "Blood pressure medicine (e.g. Amlodipine)", "Metformin for diabetes", "Over the counter pain relief", "Multivitamins only"]
    },
    {
        "id": "allergies",
        "question": "Any known allergies to medications (e.g. Penicillin, Sulfa) or other substances?",
        "suggestions": ["No allergies", "Penicillin allergy", "Sulfa drugs allergy", "Aspirin / NSAID allergy", "Seasonal dust allergies"]
    },
    {
        "id": "family_history",
        "question": "Any significant medical conditions in your family - such as heart disease, stroke, diabetes, or cancer?",
        "suggestions": ["No, nothing like that", "Family history of hypertension", "Family history of diabetes", "Heart disease in family"]
    },
    {
        "id": "social_history",
        "question": "Do you smoke, drink alcohol, or use any recreational substances?",
        "suggestions": ["No, non-smoker & no alcohol", "Occasional social drinker", "Former smoker", "Yes, smoke occasionally"]
    },
    {
        "id": "travel_contact",
        "question": "Any recent travel abroad, or known contact with anyone who has been unwell recently?",
        "suggestions": ["No, no travel or unwell contacts", "Colleague at work was sick with flu", "Recently traveled within state", "Yes, family member had viral fever"]
    }
]

def get_next_step(answers_count):
    if answers_count < len(INTAKE_QUESTIONS):
        q = INTAKE_QUESTIONS[answers_count]
        progress = int((answers_count / len(INTAKE_QUESTIONS)) * 100)
        return {
            "is_complete": False,
            "question_id": q["id"],
            "question": q["question"],
            "suggestions": q["suggestions"],
            "progress": progress
        }
    else:
        return {
            "is_complete": True,
            "question_id": "completed",
            "question": "Thank you. That is all the information I need. The multi-agent clinical synthesis is ready. Please click 'Generate Clinical Summary' to produce your structured report and send it to your doctor.",
            "suggestions": ["Generate Clinical Summary Now"],
            "progress": 100
        }

from multi_agent_decision import synthesize_multi_agent_decision

def synthesize_clinical_summary(patient_name, patient_age, patient_gender, conversation_data):
    """
    Synthesize structured clinical summary and multi-agent diagnostic findings
    powered by OpenAI Decision Agent and DeepSeek Medical Reasoning Agent.
    """
    return synthesize_multi_agent_decision(patient_name, patient_age, patient_gender, conversation_data)
    answers_map = {}
    for item in conversation_data:
        q_id = item.get("id")
        ans = item.get("answer", "").strip()
        if q_id and ans:
            answers_map[q_id] = ans

    chief_complaint = answers_map.get("chief_complaint", "General malaise / consultation requested")
    symptom_nature = answers_map.get("symptom_nature", "Unspecified nature")
    severity = answers_map.get("severity", "Moderate (unspecified scale)")
    triggers = answers_map.get("triggers_relief", "No specific triggers identified")
    associated = answers_map.get("associated_symptoms", "None reported")
    duration = answers_map.get("duration", "Recent onset (past few days)")
    red_flags = answers_map.get("red_flags", "No acute red-flag symptoms reported")
    med_hist = answers_map.get("medical_history", "No known pre-existing chronic conditions")
    meds = answers_map.get("medications", "No regular medications reported")
    allergies = answers_map.get("allergies", "No known drug allergies (NKDA)")
    family_hist = answers_map.get("family_history", "Non-contributory")
    social_hist = answers_map.get("social_history", "Non-smoker, no regular alcohol intake")

    # Determine pertinent positives and negatives
    positives = []
    negatives = []

    # Positives from chief complaint & associated
    if "cough" in (chief_complaint + " " + symptom_nature).lower():
        positives.append("Cough (predominantly dry/irritative)")
    if "weak" in (chief_complaint + " " + associated).lower() or "fatigue" in associated.lower() or "tired" in associated.lower():
        positives.append("General weakness & fatigue")
    if "runny nose" in associated.lower() or "nasal" in associated.lower():
        positives.append("Upper respiratory congestion / Rhinitis")
    if "fever" in associated.lower() or "chills" in associated.lower():
        positives.append("Febrile sensations reported")
    if "throat" in associated.lower():
        positives.append("Pharyngeal discomfort / Sore throat")
    if "headache" in associated.lower():
        positives.append("Cephalea / Headache")
    if not positives:
        positives.append(chief_complaint)

    # Negatives
    if "no" in red_flags.lower() or "nothing" in red_flags.lower():
        negatives.append("No acute dyspnea / shortness of breath")
        negatives.append("No cardiac chest pain or radiating tightness")
    else:
        positives.append(red_flags)

    if "no" in allergies.lower() or "none" in allergies.lower():
        negatives.append("No known drug allergies (NKDA)")
    if "no" in med_hist.lower() or "none" in med_hist.lower():
        negatives.append("No diagnosed asthma, hypertension, or diabetes")
    if "no" in social_hist.lower():
        negatives.append("No tobacco or illicit substance use")

    # Generate Multi-Agent Clinical Findings & Impressions
    findings = []
    risk_level = "Low to Moderate"

    # Rule-based clinical triage
    is_respiratory = any(k in (chief_complaint + " " + associated + " " + symptom_nature).lower() for k in ["cough", "throat", "phlegm", "runny nose", "chest", "breath"])
    is_severe = any(k in severity.lower() for k in ["7", "8", "9", "10", "severe", "intense"])

    if is_respiratory:
        findings.append("Primary Impression: Acute Upper Respiratory Tract Infection (URTI) / Post-viral bronchial reactivity.")
        findings.append("Differential Considerations: Acute viral bronchitis, allergic rhinitis with post-nasal drip, or early pharyngitis.")
    else:
        findings.append(f"Primary Impression: Symptomatic presentation of {chief_complaint}.")

    if is_severe:
        risk_level = "Moderate to High"
        findings.append("Acuity Note: Patient reports elevated discomfort rating. Early clinical evaluation and vital sign monitoring recommended.")
    else:
        findings.append("Acuity Note: Symptoms appear hemodynamically stable without immediate red-flag respiratory compromise.")

    findings.append("Recommended Clinical Actions: Chest auscultation, temperature and SpO2 measurement, hydration and rest counseling.")
    if allergies and "no" not in allergies.lower():
        findings.append(f"Safety Alert: Patient notes allergies ({allergies}). Avoid sensitizing drug classes.")

    summary_doc = {
        "patient_name": patient_name,
        "patient_age": patient_age or "Not specified",
        "patient_gender": patient_gender or "Not specified",
        "chief_complaint": chief_complaint,
        "hpc": {
            "presentation": f"Patient presents with {chief_complaint.lower()}. Describes symptom as: {symptom_nature}.",
            "onset_duration": duration,
            "severity_score": severity,
            "triggers_aggravators": triggers,
            "associated_symptoms": associated
        },
        "systemic_review": {
            "pertinent_positives": positives,
            "pertinent_negatives": negatives
        },
        "medical_history": med_hist,
        "current_medications": meds,
        "allergies": allergies,
        "family_history": family_hist,
        "social_history": social_hist,
        "ai_findings": findings,
        "risk_level": risk_level
    }

    return summary_doc
