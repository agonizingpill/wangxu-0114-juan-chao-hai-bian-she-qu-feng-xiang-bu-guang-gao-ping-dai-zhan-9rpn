# Operator accounts

The local fixture exposes three accounts. Use `admin-demo`, `operator-demo` or `viewer-demo` as the fixture password for its matching role.

| Role | General responsibility |
|---|---|
| admin | Review changes that may affect release or operating policy |
| operator | Record, review and exercise domain operations |
| viewer | Read the queries permitted for the account |

The domain operation list carries the exact permissions. Operators register frames, record mount outcomes, and read the recheck list; admins register frame stock and sign displays, which borrows a cleared frame. The local CLI accepts a role because access to the executable and database is already controlled by the local operating account. Remote callers authenticate through the HTTP session endpoint. Fixture credentials can be replaced through environment variables listed in `.env.example`.
