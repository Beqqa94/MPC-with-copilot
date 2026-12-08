# Mergington High School Activities API

A FastAPI application for viewing extracurricular activities and managing student registrations with student and administrator accounts.

## Features

- View all available extracurricular activities
- Register and log in with a student account
- Sign up for and unregister from activities using the authenticated student identity
- Provision administrator accounts from server-side environment variables
- Persist account details and salted password hashes in SQLite
- Restrict participant email visibility to administrators

## Getting Started

1. Install the dependencies:

   ```
   pip install -r requirements.txt
   ```

2. Set administrator credentials in the server environment. Public registration only creates student accounts.

   ```
   export ADMIN_EMAIL=teacher@mergington.edu
   export ADMIN_PASSWORD='replace-with-a-strong-password'
   ```

   `ADMIN_PASSWORD` must contain at least 12 characters. Set both variables or neither. The configured administrator account is created or updated when the server starts.

3. Run the application:

   ```
   uvicorn app:app --app-dir src --reload
   ```

4. Open your browser and go to:
   - API documentation: http://localhost:8000/docs
   - Alternative documentation: http://localhost:8000/redoc

## API Endpoints

| Method | Endpoint | Description |
| ------ | -------- | ----------- |
| POST | `/auth/register` | Create a student account (`name`, `email`, `grade_level`, and `password`) |
| POST | `/auth/login` | Log in and receive an HTTP-only session cookie |
| GET | `/auth/me` | Get the authenticated account |
| POST | `/auth/logout` | Revoke the current session |
| GET | `/activities` | List activities and participant counts; participant emails are only included for administrators |
| POST | `/activities/{activity_name}/signup` | Sign up the authenticated student |
| DELETE | `/activities/{activity_name}/unregister` | Unregister yourself as a student; administrators may provide an `email` query parameter |

## Data Model

Student accounts store a name, email, grade level, role, a unique salt, and a password hash. Passwords are never stored in plaintext. Accounts are stored in `src/users.sqlite` by default.

Set `USER_DATABASE_PATH` to choose another SQLite file. Set `COOKIE_SECURE=true` when serving the application over HTTPS; leave it unset for local HTTP development.

Sessions expire after 12 hours and are held in memory, so restarting the server invalidates existing sessions. Activity and registration data remain in memory and reset on server restart.
