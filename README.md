# ⚡ CarpoolAI — Smart Ride Matching App

AI-powered carpool matching that pairs you with **mutual friends** heading the same way, at the same time.

---

## Quick Start (VS Code)

Open the project folder in VS Code, then open the terminal (`Ctrl + ``):

```bash
# 1. Create virtual environment (one-time only)
python -m venv venv

# 2. Activate it
#    Windows (PowerShell):
venv\Scripts\activate
#    Windows (CMD):
venv\Scripts\activate.bat
#    Mac / Linux:
source venv/bin/activate

# 3. Install dependencies (one-time only)
pip install -r requirements.txt

# 4. Run the app
python app.py
```

Then open **http://localhost:5000** in your browser.

> **Tip:** After the first setup, you only need steps 2 and 4 to start the app again.
> You'll know the venv is active when you see `(venv)` in your terminal prompt.

**Demo accounts** (click "Load Demo Data" on login page first):
| Username | Password | Has Car? |
|----------|----------|----------|
| alice    | pass     | Yes (3 seats) |
| bob      | pass     | No |
| charlie  | pass     | No |
| diana    | pass     | Yes (2 seats) |
| eve      | pass     | No |

---

## Architecture Overview

### Frontend (what the user sees)
| Technology | Purpose | Why? |
|------------|---------|------|
| **HTML5** | Page structure | Universal, no build step needed |
| **CSS3** | Styling & layout | Custom properties, Grid, Flexbox |
| **JavaScript** | Interactivity | Tab switching, form handling, API calls |
| **Leaflet.js** | Maps | Free, uses OpenStreetMap tiles |
| **Photon API** | Address autocomplete | Free geocoder, like Google Maps input |

### Backend (server logic)
| Technology | Purpose | Why? |
|------------|---------|------|
| **Python 3** | Server language | Easy to read, huge ecosystem |
| **Flask** | Web framework | Lightweight, minimal setup |
| **SQLAlchemy** | Database ORM | Define tables as Python classes |
| **SQLite** | Database | Zero setup, file-based, no server |
| **Flask-Login** | Auth sessions | Handles login/logout/sessions |
| **Werkzeug** | Password hashing | Secure bcrypt-style hashing |
| **geopy** | Distance calculations | Geodesic (curved earth) distances |
| **requests** | HTTP calls | Calls OSRM routing API |

### External APIs (all FREE, no API keys)
| API | Purpose | URL |
|-----|---------|-----|
| **Photon** | Address search & geocoding | photon.komoot.io |
| **OSRM** | Route optimization & directions | router.project-osrm.org |
| **OpenStreetMap** | Map tiles | via CartoDB dark theme |

---

## How the AI Matching Works

The matching engine (`matcher.py`) uses a **multi-stage pipeline**:

### Stage 1: Mutual Friends Filter
Only considers users who are **mutual friends** on the app. No strangers.

### Stage 2: Date & Time Match
Both trip requests must be on the **same date** and within each other's **flexibility window** (e.g., ±30 minutes).

### Stage 3: Destination Proximity (35% weight)
Calculates the **haversine distance** between destinations using geopy. Must be within 8km. Closer = higher score.

### Stage 4: Origin Proximity (25% weight)
Scores how close starting locations are. Within 15km radius. Closer origins mean less detour for the driver.

### Stage 5: Car Matching
Pairs riders (no car) with drivers (has car). Checks **seat availability** vs number of riders.

### Stage 6: Route Optimization
Uses **OSRM Trip API** to find the most efficient pickup order (solves the traveling salesman problem). Returns the optimized route with distance and duration.

### Scoring Formula
```
Total Score = (0.25 × Time Score) + (0.35 × Destination Score) 
            + (0.25 × Origin Score) + (0.15 × Social Score)
```

---

## Project Structure

```
carpool-app/
├── app.py              # Flask server — all routes (pages + API)
├── models.py           # Database tables (User, Trip, Match, etc.)
├── matcher.py          # AI matching engine (the brain)
├── requirements.txt    # Python dependencies
├── start.sh            # One-command startup script
├── templates/          # HTML pages (Jinja2 templates)
│   ├── base.html       #   Layout with navbar
│   ├── index.html      #   Landing page
│   ├── login.html      #   Login form
│   ├── register.html   #   Registration form
│   └── dashboard.html  #   Main app (tabbed interface)
└── static/             # Frontend assets
    ├── css/
    │   └── style.css   #   All styling (dark theme, responsive)
    └── js/
        ├── app.js      #   Shared utilities
        └── dashboard.js #  Dashboard logic (maps, autocomplete, etc.)
```

---

## Features

- **Trip Requests**: Set date, time, flexibility, start/destination, car availability, seats
- **Address Autocomplete**: Type an address and get dropdown suggestions (like Google Maps) — powered by Photon/OpenStreetMap
- **Interactive Maps**: See your trip on a dark-themed map with colored markers
- **AI Matching**: Automatic matching when you create a trip, plus manual "Run AI" button
- **Route Optimization**: Efficient multi-stop pickup routes via OSRM
- **Friend System**: Add friends, accept/reject requests, search by username
- **Notifications**: Real-time alerts for matches, friend requests
- **Match Management**: Accept/decline proposed carpools, view route details

---

## Requirements

- **Python 3.8+** (comes pre-installed on most systems)
- **pip** (Python package manager)
- **Internet connection** (for Photon geocoding, OSRM routing, and map tiles)
- Any modern web browser

No Docker, no Node.js, no build tools needed.
