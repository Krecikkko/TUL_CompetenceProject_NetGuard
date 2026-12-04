# Security report

Tested on 4 December 2026. The backend was not part of the rollback of PR #14 and #15, and all results are the same as before.

**NFR06 is not met.** The API has no authentication, no authorization and no rate limit. Compose publishes it on localhost only,
so it is safe for a demonstration on one machine, but not on a shared network.

| Checked | Result | Test | Issue |
|---|---|---|---|
| Request without or with invalid credentials | **Fails:** 200 with all data | TC-027 | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19) |
| Roles for administrative operations | **Fails:** none exist. The API is read-only. | TC-028 | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19) |
| Django admin site (port 8000) | Refuses anonymous users and accounts without staff rights | TC-028 | |
| Invalid address or NUL character in a filter | **Fails:** 500 instead of 400 | TC-029 | [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20) |
| Unknown severity in a filter | **Fails:** 200 with an empty list instead of 400 | TC-029 | [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20) |
| 300 requests in 0.6 s | **Fails:** all answered | TC-029 | [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20) |
| 3 MB request body, 20 kB address | Refused (413, 414) | TC-029 | |
| Data volume of one request | **Fails:** `/api/flows/` returns the whole table and takes the API down at 1.3 million flows | TC-016 | [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21) |
| Corrupt or unsupported import files | Rejected with a reason, nothing published | TC-002 | |
| Passwords and keys in the repository or in logs | None found | TC-029 | |
| Published ports | Localhost only; PostgreSQL is not published | TC-029 | |

## Configuration to check before any use outside development

- `.env.example` sets `DJANGO_DEBUG=True`. Error responses then show stack traces and settings. Set it to `False`. The admin
  site then has no styles, because nothing else serves them.
- Replace the example passwords and the secret key.
- Kafka uses no encryption and no login. Do not publish its port beyond localhost.

All requests were small, limited in number and sent to the isolated test stack. No scanning or exploitation was done.
