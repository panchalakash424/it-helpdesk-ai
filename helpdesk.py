import os
import sqlite3
from datetime import datetime, timedelta, timezone
from flask import Flask, render_template, request, jsonify
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "helpdesk.db")
API_KEY = os.environ.get("GEMINI_API_KEY", "YOUR_GEMINI_API_KEY_HERE")

app = Flask(__name__, template_folder=os.path.join(BASE_DIR, "templates"))


class TicketTriage(BaseModel):
    category: str = Field(
        description="Must be one of: Network, Hardware, Software, Access & Identity, Email & Collaboration"
    )
    priority: str = Field(
        description="Must be one of: Critical, High, Medium, Low"
    )
    sla_hours: int = Field(
        description="Recommended SLA resolution time in hours (e.g., 2, 4, 8, 24)"
    )
    summary: str = Field(
        description="Concise 1-line technical summary of the incident"
    )
    resolution_steps: list[str] = Field(
        description="3 to 5 clear, actionable Level-1 troubleshooting steps"
    )


def local_itil_triage(description: str) -> TicketTriage:
    """Built-in ITIL rule-based NLP triage engine when cloud API is unavailable."""
    text = description.lower()

    if any(k in text for k in ["vpn", "wifi", "wi-fi", "network", "internet", "dns", "ip ", "error 789", "lan", "disconnect"]):
        return TicketTriage(
            category="Network",
            priority="High" if any(u in text for u in ["down", "all", "disconnect", "critical", "789"]) else "Medium",
            sla_hours=4,
            summary=f"Network / Connectivity Incident: {description[:65].strip()}",
            resolution_steps=[
                "Verify physical Ethernet connection or Wi-Fi signal strength and confirm active internet access.",
                "Flush local DNS cache via Command Prompt (ipconfig /flushdns) and renew IP lease (ipconfig /renew).",
                "Restart the VPN client service and verify L2TP/IKEv2 firewall ports (UDP 500, 4500) are unblocked.",
                "Test connectivity against internal gateway; escalate to L2 Network Operations if packet loss persists."
            ]
        )
    elif any(k in text for k in ["battery", "laptop", "screen", "keyboard", "mouse", "printer", "monitor", "overheat", "swollen", "power", "boot"]):
        is_crit = any(u in text for u in ["swollen", "smoke", "won't turn on", "dead", "fire", "burning"])
        return TicketTriage(
            category="Hardware",
            priority="Critical" if is_crit else "High",
            sla_hours=2 if is_crit else 8,
            summary=f"Hardware Malfunction: {description[:65].strip()}",
            resolution_steps=[
                "Power down the device immediately if physical battery swelling or overheating is observed.",
                "Disconnect all external peripherals, docking stations, and AC adapters; perform a 30-second hard power drain.",
                "Run built-in UEFI/BIOS hardware diagnostics on startup to isolate component failure.",
                "Log asset serial number and dispatch replacement loaner unit via Desktop Support."
            ]
        )
    elif any(k in text for k in ["password", "locked", "login", "mfa", "2fa", "access", "permission", "active directory", "sso", "account"]):
        return TicketTriage(
            category="Access & Identity",
            priority="High",
            sla_hours=4,
            summary=f"IAM / Authentication Issue: {description[:65].strip()}",
            resolution_steps=[
                "Verify user identity against HR directory before initiating credential reset.",
                "Check Active Directory / Entra ID account status for lockout flags or expired password policies.",
                "Unlock account, trigger temporary password reset, and resynchronize MFA authenticator token.",
                "Have user sign out of all cached browser sessions and test SSO login in an incognito window."
            ]
        )
    elif any(k in text for k in ["outlook", "email", "teams", "mail", "calendar", "inbox", "attachment", "smtp"]):
        return TicketTriage(
            category="Email & Collaboration",
            priority="Medium",
            sla_hours=8,
            summary=f"Messaging & Collaboration Issue: {description[:65].strip()}",
            resolution_steps=[
                "Check Microsoft 365 / Exchange Online service health status and verify user mailbox quota.",
                "Test webmail access (OWA) to isolate local desktop client profile corruption from server-side issues.",
                "Launch Outlook in Safe Mode (outlook.exe /safe) and disable conflicting third-party add-ins.",
                "Recreate local OST cache profile if synchronization errors continue."
            ]
        )
    else:
        return TicketTriage(
            category="Software",
            priority="Low",
            sla_hours=24,
            summary=f"Application / Software Support: {description[:65].strip()}",
            resolution_steps=[
                "Capture exact application version, OS build number, and full error message screenshot.",
                "Restart the application and clear temporary user cache files in %LOCALAPPDATA%.",
                "Verify required runtime dependencies, proxy/SSL certificates, and user permissions.",
                "Reinstall or repair the application package via Company Portal / Software Center."
            ]
        )


def default_team_for_category(category: str) -> str:
    mapping = {
        "Network": "L2 Network Ops",
        "Hardware": "Desktop Engineering",
        "Access & Identity": "IAM & Security",
        "Email & Collaboration": "Messaging & M365 Ops",
        "Software": "L1 Service Desk",
    }
    return mapping.get(category, "L1 Service Desk")


def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                requester_name TEXT NOT NULL,
                phone_number TEXT DEFAULT '',
                company_name TEXT DEFAULT 'General Corp',
                state TEXT DEFAULT 'Maharashtra',
                city TEXT DEFAULT 'Mumbai',
                issue_description TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                sla_hours INTEGER NOT NULL,
                sla_deadline_iso TEXT,
                assigned_team TEXT DEFAULT 'L1 Service Desk',
                work_notes TEXT DEFAULT '',
                summary TEXT NOT NULL,
                resolution_steps TEXT NOT NULL,
                status TEXT DEFAULT 'Open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        existing_cols = [row[1] for row in conn.execute("PRAGMA table_info(tickets)").fetchall()]
        migrations = [
            ("phone_number", "TEXT DEFAULT ''"),
            ("company_name", "TEXT DEFAULT 'General Corp'"),
            ("state", "TEXT DEFAULT 'Maharashtra'"),
            ("city", "TEXT DEFAULT 'Mumbai'"),
            ("sla_deadline_iso", "TEXT"),
            ("assigned_team", "TEXT DEFAULT 'L1 Service Desk'"),
            ("work_notes", "TEXT DEFAULT ''"),
        ]
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE tickets ADD COLUMN {col_name} {col_def}")


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/tickets", methods=["GET"])
def get_tickets():
    with sqlite3.connect(DB_NAME) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM tickets ORDER BY id DESC"
        ).fetchall()

    tickets = []
    for row in rows:
        item = dict(row)
        raw_ts = item.get("created_at") or ""
        if "T" not in raw_ts and raw_ts:
            item["created_at_iso"] = raw_ts.replace(" ", "T") + "Z"
        else:
            item["created_at_iso"] = raw_ts

        if not item.get("sla_deadline_iso") and item["created_at_iso"]:
            try:
                dt = datetime.fromisoformat(item["created_at_iso"].replace("Z", "+00:00"))
                deadline = dt + timedelta(hours=int(item.get("sla_hours") or 8))
                item["sla_deadline_iso"] = deadline.strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception:
                item["sla_deadline_iso"] = ""

        tickets.append(item)

    return jsonify(tickets)


@app.route("/api/tickets", methods=["POST"])
def create_ticket():
    data = request.get_json()
    requester = data.get("requester_name", "Anonymous User").strip() or "Anonymous User"
    phone_number = data.get("phone_number", "").strip()
    company_name = data.get("company_name", "General Corp").strip() or "General Corp"
    state = data.get("state", "Maharashtra").strip() or "Maharashtra"
    city = data.get("city", "Mumbai").strip() or "Mumbai"
    manual_priority = data.get("priority", "Auto").strip()
    is_demo_10s = bool(data.get("demo_10s", False))
    description = data.get("issue_description", "").strip()

    if not description:
        return jsonify({"error": "Issue description is required."}), 400

    try:
        try:
            client = genai.Client(api_key=API_KEY)
            prompt = f"Analyze and triage this IT support ticket:\n\n{description}"

            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=(
                        "You are an ITIL-certified Senior Service Desk Triage Engineer. "
                        "Classify incoming incidents accurately, assign realistic SLA targets, "
                        "and provide practical step-by-step troubleshooting instructions."
                    ),
                    response_mime_type="application/json",
                    response_schema=TicketTriage,
                    temperature=0.2,
                ),
            )
            triage = TicketTriage.model_validate_json(response.text)
        except Exception:
            triage = local_itil_triage(description)

        final_priority = triage.priority if manual_priority == "Auto" else manual_priority
        sla_map = {"Critical": 2, "High": 4, "Medium": 8, "Low": 24}
        final_sla = triage.sla_hours if manual_priority == "Auto" else sla_map.get(final_priority, 8)
        assigned_team = default_team_for_category(triage.category)

        now_utc = datetime.now(timezone.utc)
        utc_now_str = now_utc.strftime("%Y-%m-%d %H:%M:%S")
        if is_demo_10s:
            deadline_dt = now_utc + timedelta(seconds=10)
        else:
            deadline_dt = now_utc + timedelta(hours=final_sla)
        deadline_iso = deadline_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        steps_formatted = "\n".join(
            f"{i + 1}. {step}" for i, step in enumerate(triage.resolution_steps)
        )

        with sqlite3.connect(DB_NAME) as conn:
            cursor = conn.execute(
                """
                INSERT INTO tickets 
                (requester_name, phone_number, company_name, state, city, issue_description, category, priority, sla_hours, sla_deadline_iso, assigned_team, work_notes, summary, resolution_steps, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    requester,
                    phone_number,
                    company_name,
                    state,
                    city,
                    description,
                    triage.category,
                    final_priority,
                    final_sla,
                    deadline_iso,
                    assigned_team,
                    "",
                    triage.summary,
                    steps_formatted,
                    utc_now_str,
                ),
            )
            ticket_id = cursor.lastrowid

        return jsonify({"id": ticket_id, "message": "Ticket triaged and logged."}), 201

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/tickets/<int:ticket_id>/status", methods=["PATCH"])
def update_status(ticket_id):
    data = request.get_json()
    new_status = data.get("status", "Resolved")

    with sqlite3.connect(DB_NAME) as conn:
        conn.execute(
            "UPDATE tickets SET status = ? WHERE id = ?",
            (new_status, ticket_id),
        )
    return jsonify({"message": f"Ticket #{ticket_id} updated to {new_status}."})


@app.route("/api/tickets/<int:ticket_id>/priority", methods=["PATCH"])
def update_priority(ticket_id):
    data = request.get_json()
    new_priority = data.get("priority", "Medium")
    sla_map = {"Critical": 2, "High": 4, "Medium": 8, "Low": 24}
    new_sla = sla_map.get(new_priority, 8)
    new_deadline = (datetime.now(timezone.utc) + timedelta(hours=new_sla)).strftime("%Y-%m-%dT%H:%M:%SZ")

    with sqlite3.connect(DB_NAME) as conn:
        conn.execute(
            "UPDATE tickets SET priority = ?, sla_hours = ?, sla_deadline_iso = ? WHERE id = ?",
            (new_priority, new_sla, new_deadline, ticket_id),
        )
    return jsonify({"message": f"Ticket #{ticket_id} priority updated to {new_priority}."})


@app.route("/api/tickets/<int:ticket_id>/details", methods=["PATCH"])
def update_ticket_details(ticket_id):
    data = request.get_json()
    assigned_team = data.get("assigned_team")
    work_notes = data.get("work_notes")

    with sqlite3.connect(DB_NAME) as conn:
        if assigned_team is not None:
            conn.execute(
                "UPDATE tickets SET assigned_team = ? WHERE id = ?",
                (assigned_team, ticket_id),
            )
        if work_notes is not None:
            conn.execute(
                "UPDATE tickets SET work_notes = ? WHERE id = ?",
                (work_notes, ticket_id),
            )
    return jsonify({"message": f"Ticket #{ticket_id} details updated."})


@app.route("/api/tickets/<int:ticket_id>", methods=["DELETE"])
def delete_ticket(ticket_id):
    with sqlite3.connect(DB_NAME) as conn:
        conn.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
    return jsonify({"message": f"Ticket #{ticket_id} deleted."})


init_db()

if __name__ == "__main__":
    app.run(debug=True, port=5000)