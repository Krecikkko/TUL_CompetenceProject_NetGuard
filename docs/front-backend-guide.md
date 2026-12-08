# Django Backend Guide for Frontend Developers

## 1. Start the backend

Follow the startup instructions in `README.md`, then seed the database with test data:

```bash
docker compose exec backend python manage.py seed_test_data
```

The API is available at:

```text
http://localhost:8000/api/
```

## 2. Use the API

The frontend is available at `http://localhost:3000/`. Sign in with an existing
Django user account before using the data API. All API endpoints below require
an authenticated session except `/health/`, which remains public for service
health checks. Login and logout use CSRF-protected POST requests.

The Django administration interface at `/admin/` requires an active staff
account. Create the initial administrator with
`docker compose exec backend python manage.py createsuperuser`.

The listed data endpoints use **GET**:

| Endpoint | Purpose |
|---|---|
| `/health/` | Check that the API is running |
| `/flows/` | List flows |
| `/flows/{id}/` | Get a flow |
| `/flows/{id}/windows/` | Get a flow’s time windows |
| `/windows/` | List time windows |
| `/windows/{id}/` | Get a time window |
| `/windows/{id}/statistics/` | Get window statistics |
| `/windows/{id}/flows/` | Get flows for a window |
| `/windows/{id}/detection/` | Get detection information for a window |
| `/detections/` | List detections |
| `/detections/{id}/` | Get a detection |
| `/detections/{id}/window/` | Get the window for a detection |

For example:

```text
http://localhost:8000/api/flows/
http://localhost:8000/api/windows/1/statistics/
http://localhost:8000/api/detections/1/
```

## 3. Filter detections

Add query parameters to `/api/detections/`. Supported filters are:

- `start_timestamp_us` and `end_timestamp_us` — ISO-formatted date/time values
- `type`
- `severity` (LOW / MEDIUM / HIGH / CRITICAL)
- `source_ip`
- `destination_ip`

Example:

```text
http://localhost:8000/api/detections/?severity=HIGH&source_ip=192.168.1.3
```

You can combine filters. Invalid or reversed date/time ranges, malformed IP
addresses, unsupported severities, and unknown filters return `400`.

Collection responses keep their existing `{ "count", "results" }` shape and
remain unpaginated for frontend compatibility. Login is limited to five
attempts per minute per client IP; authenticated API requests are limited to
120 per minute per user.

## 4. Check response data

Inspect the API responses in your browser before building the frontend. Check the returned field names, value types, and date/time formats, and handle them accordingly in your frontend.
