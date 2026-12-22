# Security Policy

## Supported Versions

Only the latest code on the `main` branch receives security fixes.

| Component | Version | Supported |
|---|---|---|
| `web` (Next.js) | 2.x | Yes |
| `api` (FastAPI) | 2.x | Yes |
| Older versions | < 2.0 | No |

## Reporting a Vulnerability

**Please do not open a public issue, pull request or discussion for a security problem.**

Report it privately through GitHub instead:

1. Go to the [Security tab](https://github.com/hell0-fri3nd/crabfarm/security) of this repository.
2. Click **Report a vulnerability**.
3. Describe the problem, the affected component (`api`, `web`, `arduino`, `nginx` or the Docker setup), the steps to reproduce it, and its impact.

Only the maintainer can see the report.

## What to Expect

- An acknowledgement within **7 days**.
- An assessment, and a fix or a mitigation plan, as soon as practical. The time depends on severity.
- Updates in the private advisory while it is open.
- Credit in the published advisory once a fix is out, unless you ask to stay anonymous.

## Scope

In scope:

- Authentication and sessions: sign-in, PIN, JWT handling and the httpOnly cookies in the Next.js BFF.
- Authorization: role checks between admins and staff.
- The REST API, the SSE streams and the live-detection WebSocket.
- Device control over MQTT, such as sending commands to the feeder.
- The AI assistant, including prompt injection that leads to actions without the user's confirmation.

Out of scope:

- Problems that need physical access to the ESP8266/ESP32 devices or the farm network.
- Missing hardening on a local development setup, such as the self-signed certificate.
- Denial of service through traffic floods.
- Issues in third-party dependencies that are already public. Report those upstream.

## Deployment Notes

If you run CrabFarm yourself:

- Never commit `.env`. Start from `.env.example` and set strong values for `SECRET_KEY`, `JWT_SECRET_KEY`, `DB_PASSWORD` and `RABBITMQ_PASSWORD`.
- Change the seeded Admin account's password and PIN after the first sign-in.
- Keep PostgreSQL, RabbitMQ (including MQTT on port 1883) and the management UI off the public internet. Only nginx should be exposed.
- Replace the self-signed certificate with a real one in production.
