# AI-Powered IT Service Desk & Helpdesk Portal

An ITIL-aligned IT Service Desk and ticketing web application built with **Python (Flask)**, **Google Gemini API**, **Pydantic**, and **SQLite**. It automates Level-1 incident triage, assigns SLA targets, routes tickets to support queues, and provides an offline rule-based fallback engine when cloud AI is unavailable.

## Key Features

- **Automated AI Ticket Triage:** Uses `gemini-2.5-flash` with Pydantic structured outputs to classify tickets into ITIL categories (`Network`, `Hardware`, `Software`, `Access & Identity`, `Email & Collaboration`), set priority levels (`Critical`, `High`, `Medium`, `Low`), calculate SLA hours, and generate actionable troubleshooting steps.
- **Offline ITIL Fallback Engine:** Automatically falls back to a built-in keyword and rule-based NLP engine if the Gemini API key is missing or unreachable.
- **SLA & Queue Management:** Tracks live SLA deadlines, assigns tickets to specialized support teams (L1 Service Desk, L2 Network Ops, Desktop Engineering, IAM & Security, Messaging & M365 Ops), and logs work notes.
- **Full Ticket Lifecycle CRUD:** Create, filter, update status/priority, add work notes, and delete incidents via REST API endpoints backed by SQLite.

## Tech Stack

- **Backend:** Python 3, Flask
- **AI & Validation:** Google GenAI SDK (`google-genai`), Pydantic
- **Database:** SQLite3 (auto-initialized on startup)
- **Frontend:** HTML5, CSS3, Vanilla JavaScript

## Project Structure

```text
it-helpdesk-ai/
├── helpdesk.py          # Flask application, REST API, Gemini triage & SQLite logic
├── templates/
│   └── index.html       # Service Desk web interface
├── requirements.txt     # Python dependencies
├── .gitignore           # Excludes local SQLite database and environment files
└── README.md            # Project documentation
