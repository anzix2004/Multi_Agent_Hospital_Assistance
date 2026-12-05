# Multi-Agent Hospital Assistance (Brain Genie)

A Flask-based multi-agent clinical assistance, patient consultation, and laboratory diagnostic platform with role-based portals for **Patients**, **Doctors**, **Laboratories**, and **Hospital Administrators**.

## Key Features

- **Patient Portal**: Registration with OTP verification, multi-agent clinical intake chatbot, doctor directory & slot booking, digital prescription viewer, lab test requisitions, and messaging.
- **Doctor Workstation**: Clinical report review, interactive prescription issuer, OCR-analyzed lab report inbox, consultation schedule & fee management, and patient chat.
- **Laboratory Module**: Test requisition management, lab report file upload, automated multimodal OCR biomarker extraction, reference range evaluation, and physician dispatch.
- **Admin Portal**: KPI analytics dashboard, doctor and laboratory license verification/approval/suspension, patient registry, grievance handling, and multi-agent AI configuration.

## Local Setup

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment**:
   Copy `.env.example` to `.env` and `ai_config.example.json` to `ai_config.json`, then fill in your database, email, and AI API credentials:
   ```bash
   cp .env.example .env
   cp ai_config.example.json ai_config.json
   ```

3. **Database**:
   Ensure MySQL is running on `localhost:3306` with the `stroke` database configured (or customize `DB_*` variables in `.env`).

4. **Run the application**:
   ```bash
   python main.py
   ```
   The app will start on `http://localhost:5009`.
