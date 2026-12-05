import os
# pyrefly: ignore[missing-import]
import google.generativeai as genai

# Google Gemini API Key (configurable via environment variable)
GOOGLE_API_KEY = os.environ.get('GEMINI_API_KEY', '')

_model = None

def get_model():
    global _model
    if _model is None:
        try:
            genai.configure(api_key=GOOGLE_API_KEY)
            _model = genai.GenerativeModel('gemini-1.5-flash')
        except Exception as e:
            print(f"Warning: Failed to initialize Gemini model: {e}")
            _model = None
    return _model

def generate_gemini_response(prompt):
    try:
        model = get_model()
        if model is None:
            return "AI service is currently unavailable. Please verify your GEMINI_API_KEY configuration."
        context_prompt = f"This conversation focuses on stroke awareness, prevention, symptoms, treatment, and rehabilitation. {prompt}"
        response = model.generate_content(context_prompt)
        return response.text
    except Exception as e:
        print(f"Gemini API Error: {e}")
        return f"Unable to generate AI response at this moment: {str(e)}"

if __name__ == "__main__":
    user_message = "What are the early signs of a stroke and how can it be prevented?"
    gemini_response = generate_gemini_response(user_message)
    print(gemini_response)

