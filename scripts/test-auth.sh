# Login helpers for the test scripts (sourced, not executed).
#
# The REST API needs a logged-in session (SessionAuthentication + IsAuthenticated),
# so the scripts sign in once through the frontend proxy and reuse the cookie.
#
# Account: set NETGUARD_TEST_USER and NETGUARD_TEST_PASSWORD to use an existing
# account (nothing is written to the database). Without NETGUARD_TEST_PASSWORD a
# dedicated account (default name "netguard-test") is created, or has its
# password reset, with a random password via `manage.py shell`.
#
# Needs: DC (docker compose command array), FRONTEND_URL, a writable directory
# passed to test_login. Exports NETGUARD_SESSION (the session id) after login.

TEST_USER="${NETGUARD_TEST_USER:-netguard-test}"
TEST_PASSWORD="${NETGUARD_TEST_PASSWORD:-}"
TEST_COOKIES=""

ensure_test_user() {
  [[ -n "$TEST_PASSWORD" ]] && return 0
  TEST_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  "${DC[@]}" exec -T -e NG_USER="$TEST_USER" -e NG_PASSWORD="$TEST_PASSWORD" backend \
    python manage.py shell -c '
import os
from django.contrib.auth import get_user_model
user, _ = get_user_model().objects.get_or_create(username=os.environ["NG_USER"])
user.set_password(os.environ["NG_PASSWORD"])
user.is_active = True
user.save()' >/dev/null
}

# test_login <dir>: sign in as the test account; keeps the cookie jar in <dir>.
test_login() {
  TEST_COOKIES="$1/cookies.txt"
  ensure_test_user || return 1
  local csrf body
  csrf="$(curl -fsS -c "$TEST_COOKIES" -b "$TEST_COOKIES" "$FRONTEND_URL/api/auth/csrf/" \
    | python3 -c 'import json, sys; print(json.load(sys.stdin)["csrfToken"])')" || return 1
  body="$(NG_USER="$TEST_USER" NG_PASSWORD="$TEST_PASSWORD" python3 -c \
    'import json, os; print(json.dumps({"username": os.environ["NG_USER"], "password": os.environ["NG_PASSWORD"]}))')"
  curl -fsS -c "$TEST_COOKIES" -b "$TEST_COOKIES" -H "Content-Type: application/json" \
    -H "X-CSRFToken: $csrf" -H "Referer: $FRONTEND_URL/login" \
    --data "$body" "$FRONTEND_URL/api/auth/login/" >/dev/null || return 1
  NETGUARD_SESSION="$(awk '$6 == "sessionid" {print $7}' "$TEST_COOKIES")"
  [[ -n "$NETGUARD_SESSION" ]] || return 1
  export NETGUARD_SESSION
}

# api_get <url> [curl args...]: authenticated GET.
api_get() { curl -fsS -b "$TEST_COOKIES" "$@"; }

# render_page <path>: visible text of a frontend page, rendered by headless Chrome
# (Puppeteer) with the test session cookie set.
RENDER_IMAGE="${RENDER_IMAGE:-zenika/alpine-chrome:124-with-puppeteer}"
render_page() {
  docker run --rm --network host -v "$(pwd)/scripts/render-page.js:/usr/src/app/render-page.js:ro" \
    "$RENDER_IMAGE" node render-page.js "$FRONTEND_URL$1" "$NETGUARD_SESSION" 2>/dev/null \
    | sed 's/<[^>]*>/ /g' | tr -s ' \n' ' '
}
