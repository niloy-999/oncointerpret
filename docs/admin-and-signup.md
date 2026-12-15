# Sign-up, approval and the admin panel

## How access works
1. A visitor opens **Request access** (`/signup`) and sends name, work email, organization, reason and a password (12+ characters).
2. The account is created as **Pending** and cannot sign in. Signing in with the right password shows "awaiting approval".
3. An administrator opens **Admin → Approvals**, chooses a role (analyst, reviewer, viewer or admin) and approves or rejects.
4. On approval the user gets a **private workspace** (their own project). They see only their own cases, uploads, analyses and reports.
5. Administrators can later **suspend** (tokens stop working immediately), **reactivate** or change the role.

The demo accounts (`analyst@`, `reviewer@`, `viewer@example.org`) keep working and share only the synthetic demo project. Self-registered users never get it.

## Admin panel (`/admin`, administrators only)
| Tab | What it shows |
|---|---|
| Overview | Pending requests, active users, sign-ins and failed sign-ins (24 h), uploads and analyses (7 d), latest activity |
| Approvals | Each request with organization and stated reason; approve with a role, or reject |
| Users | Search and filter; role, status, cases, analyses, last activity; click a user for their recent activity; create a user directly |
| Activity | Append-only audit log filtered by user or action (sign-ins, uploads, analyses, reports, reviews, approvals) |
| Jobs | Analysis runs and their status |

The audit log never stores genomic content or file names.

**Privacy note:** administrators can open every user's cases. Tell users this, and give the admin role only to people who need it.

## Settings (environment variables)
| Variable | Default | Meaning |
|---|---|---|
| `ONCO_SIGNUP_ENABLED` | `true` | `false` closes self-registration (the form is hidden and the endpoint refuses) |
| `ONCO_SIGNUP_RATE_PER_HOUR` | `5` | Sign-up requests per IP address per hour |
| `ONCO_ADMIN_EMAIL`, `ONCO_ADMIN_PASSWORD` | – | The first administrator, created on first start |
| `ONCO_RESET_ADMIN_PASSWORD` | – | Set to `1` for one deploy to reset the administrator password to `ONCO_ADMIN_PASSWORD`, then remove it |

## Handing over to a company
1. Admin → Users → **Create a user directly** with role `admin` for the company's administrator.
2. Sign in as that user and check the panel works.
3. Suspend your own administrator account from the company account (you cannot suspend yourself).

## Known limits
- No email is sent: administrators see requests in the panel and users learn the result by trying to sign in.
- No email verification and no "forgot password"; an administrator can create a new account.
- The rate limiter is per API process.
