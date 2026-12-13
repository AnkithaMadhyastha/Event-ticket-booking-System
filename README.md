# Eventify – Event Ticket Booking System

Eventify is a full-stack event ticket booking application built using **FastAPI, React, SQLite, and Razorpay**. It allows users to discover upcoming events, search and filter events, book tickets, make test payments, and access digital tickets. Administrators can manage events, seats, and ticket verification.

## 1. Features

### User Authentication
- User registration and login.
- JWT-based authentication.
- Password hashing.
- Protected API endpoints.
- Role-based admin access.

### Event Management
- View upcoming events.
- Search events by name, venue, and category.
- Filter events by date range and ticket price.
- Admin-only event creation, editing, and deletion.
- Admin-only seat management.
- Unique event codes.

### Booking Management
- Book tickets by selecting the required quantity.
- Validate ticket quantity and seat availability.
- Prevent bookings for past events.
- View personal bookings.
- Cancel eligible bookings.
- Restore available seats after successful cancellation.
- Prevent duplicate cancellation.

### Payment and Digital Tickets
- Razorpay test-mode payment integration.
- Payment order creation and verification.
- Digital ticket generation.
- QR code generation.
- Admin ticket verification.
- Prevention of repeated ticket use.

### Frontend
- Responsive React single-page application.
- Registration and login interfaces.
- Upcoming events dashboard.
- Event search and category filtering.
- Booking and payment workflow.
- My Bookings and My Tickets sections.
- Admin dashboard for event and seat management.

## 2. Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, Vite, Tailwind CSS, Axios, Lucide React |
| Backend | Python, FastAPI, Pydantic |
| Database | SQLite, SQLAlchemy |
| Authentication | JWT, pwdlib password hashing |
| Payments | Razorpay |
| Digital Tickets | QR Code Generation |
| Testing | Pytest, FastAPI TestClient |

## 3. Project Structure

```text
Event-ticket-booking-System/
│
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── database.py
│   │   ├── dependencies.py
│   │   ├── main.py
│   │   ├── models.py
│   │   └── security.py
│   │
│   ├── tests/
│   │   ├── test_auth.py
│   │   ├── test_bookings.py
│   │   └── test_events.py
│   │
│   └── requirements.txt
│
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── services/
│   │   ├── App.jsx
│   │   ├── App.css
│   │   ├── index.css
│   │   └── main.jsx
│   ├── package.json
│   └── vite.config.js
│
├── .gitignore
└── README.md
```

## 4. Prerequisites

Install the following before running the project:

- Python 3.10 or later.
- Node.js and npm.
- Git.

## 5. Backend Setup

Clone the repository:

```bash
git clone https://github.com/AnkithaMadhyastha/Event-ticket-booking-System.git
cd Event-ticket-booking-System
```

Navigate to the backend:

```bash
cd backend
```

Create a virtual environment:

```bash
python -m venv venv
```

Activate the virtual environment.

**Windows PowerShell:**

```powershell
.\venv\Scripts\Activate.ps1
```

**Linux/macOS:**

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### Backend Environment Variables

Configure the following environment variables privately:

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Secret key used for JWT token signing |
| `RAZORPAY_KEY_ID` | Razorpay API key ID |
| `RAZORPAY_KEY_SECRET` | Razorpay API key secret |
| `SMTP_HOST` | SMTP server host |
| `SMTP_USER` | SMTP account username |
| `SMTP_PASSWORD` | SMTP account password |

Set a strong, randomly generated `SECRET_KEY`. Do not use the development fallback secret in a deployed environment.

Razorpay and SMTP credentials should be configured when using those integrations. Never commit API credentials, passwords, or `.env` files to Git.

The backend loads environment variables using `python-dotenv`.

### Run the Backend

From the `backend` directory:

```bash
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Backend API:

`http://localhost:8000`

Swagger API documentation:

`http://localhost:8000/docs`

The application uses SQLite. Database tables are created automatically when the backend starts.

## 6. Frontend Setup

Open another terminal and navigate to the frontend:

```bash
cd frontend
```

Install dependencies:

```bash
npm install
```

Create a `.env.local` file inside the `frontend` directory:

```env
VITE_API_URL=http://localhost:8000
```

The frontend uses this variable to communicate with the backend. If it is not configured, the API client defaults to `http://localhost:8000`.

### Run the Frontend

```bash
npm run dev
```

Vite will display the frontend URL, usually:

`http://localhost:5173`

## 7. API Endpoints

### Authentication

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/auth/register` | Register a new user |
| POST | `/api/auth/login` | Authenticate a user |
| GET | `/api/auth/me` | Get authenticated user details |

### Events

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/events` | Get events; upcoming events by default |
| GET | `/api/events/upcoming` | Get upcoming events |
| GET | `/api/events/search` | Search and filter events |
| GET | `/api/events/{event_id}` | Get event details |
| POST | `/api/events` | Create an event (Admin) |
| PUT | `/api/events/{event_id}` | Update an event (Admin) |
| DELETE | `/api/events/{event_id}` | Delete an event (Admin) |
| POST | `/api/events/{event_id}/add-seats` | Add event seats (Admin) |

### Bookings

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/events/{event_id}/book` | Book event tickets |
| POST | `/api/bookings` | Create a booking |
| GET | `/api/bookings/me` | Get current user's bookings |
| POST | `/api/bookings/{booking_id}/cancel` | Cancel an eligible booking |

### Payments and Tickets

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/payments/{payment_id}/create-order` | Create a Razorpay order |
| POST | `/api/payments/verify` | Verify payment |
| POST | `/api/payments/{payment_id}/success` | Process payment success |
| POST | `/api/payments/{payment_id}/failure` | Process payment failure |
| GET | `/api/tickets/my` | Get current user's tickets |
| POST | `/api/tickets/verify` | Verify a ticket (Admin) |

For complete request formats, parameters, response schemas, and authentication details, refer to Swagger documentation at `/docs`.

## 8. Roles and Access

Newly registered users receive regular user privileges by default.

Administrative operations require an account with admin privileges.

There is no public admin-registration endpoint or default admin account. Admin access must be granted through a trusted and controlled process.

## 9. Testing

The backend automated tests are written using Pytest and FastAPI TestClient.

Run the tests from the `backend` directory:

```bash
python -m pytest -q
```

### Backend Test Results

**Latest verified result: 83 tests passed.**

The tests cover:

- User registration and authentication.
- Duplicate registration and invalid login.
- Protected endpoints and authorization.
- Event creation and management.
- Event search and filtering.
- Seat management.
- Booking validation.
- Ticket quantity and seat availability.
- Past-event booking restrictions.
- Booking cancellation restrictions.

Some dependency deprecation warnings were observed during testing. They did not cause test failures.

### Frontend Checks

Run from the `frontend` directory:

```bash
npm run lint
```

Build the production frontend:

```bash
npm run build
```

Latest verified development results:

- Lint: 0 errors and 1 React warning.
- Production build: successful.

## 10. Application Screenshots

The following screenshots demonstrate the main features and workflows of the Eventify application.

### Home Page and Event Discovery

![Eventify Home Page](screenshots/home.png)

![Upcoming Events](screenshots/upcoming-events.png)

![About Eventify](screenshots/about.png)

### User Authentication

![Login Page](screenshots/login.png)

### Booking and Tickets

![Booking and Ticket Availability](screenshots/booking.png)

![My Bookings](screenshots/my-bookings.png)

![My Tickets and QR Code](screenshots/my-tickets.png)

### Admin Dashboard

![Admin Event Management](screenshots/admin-manage-events.png)

![Admin Event Creation and Verification](screenshots/admin-create-verify.png)

### Payment Workflow

![Payment Details](screenshots/payment-details.png)

![Payment Confirmation](screenshots/payment-confirmation.png)

![Successful Razorpay Test Payment](screenshots/razorpay-success.png)

## 11. My AI Usage

AI tools were used as development assistants during this project.

### How AI Tools Were Used

- Understanding and organizing the assessment requirements.
- Planning backend and frontend development phases.
- Getting implementation guidance for FastAPI routes, SQLAlchemy models, authentication, and validation.
- Troubleshooting errors and understanding test failures.
- Designing and reviewing Pytest test cases.
- Getting guidance on React components and backend API integration.
- Debugging frontend and backend integration issues.
- Reviewing documentation and identifying missing requirements.

### My Contribution and Reflection

I worked through the implementation by executing commands, integrating changes, testing the application, reviewing outputs, and resolving issues.

I used AI assistance to understand unfamiliar concepts, improve implementation, and troubleshoot problems. I also tested the suggested changes and checked the application functionality.

This project helped me improve my understanding of:

- Full-stack application development.
- REST API development using FastAPI.
- JWT authentication and authorization.
- Database operations using SQLAlchemy.
- React frontend development.
- Payment integration.
- Automated testing and debugging.

I understand that AI-generated suggestions must be reviewed and tested. I am responsible for the final project and for explaining its implementation and design decisions.

## 12. Security Notes

- Never commit `.env` or `.env.local` files.
- Never expose JWT signing keys or payment credentials.
- Use a strong private JWT signing key.
- Use Razorpay test credentials during development.
- Configure production credentials securely before deployment.
- Grant administrative privileges only to trusted accounts.

## 13. Project Status

The backend API, React frontend, authentication, event management, booking workflow, payment integration, QR ticket functionality, and backend automated tests have been implemented and tested during development.

Final documentation, screenshots, assessment prompt records, repository preparation, and deployment are handled as separate preparation steps.
