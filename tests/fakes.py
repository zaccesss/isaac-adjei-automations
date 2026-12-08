# a stand-in for the Supabase client that writes nothing and remembers every statement, so a test
# can assert exactly which rows a code path would have touched and with which filters.


from datetime import datetime, timedelta, timezone


def days_from_now(days: int) -> str:
    """An ISO date this many days after today (before it when negative), so no test ages out."""
    return (datetime.now(timezone.utc).date() + timedelta(days=days)).isoformat()


def seen_days_ago(days: int) -> str:
    """A last_scraped_at stamp from this many days ago."""
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


class Result:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, client, table):
        self._client = client
        self.table = table
        self.op = "select"
        self.payload = None
        self.columns = ""
        self.filters = []
        self._negate = False
        self._window = None
        self._order = None

    # statement kinds
    def select(self, columns="*"):
        self.op, self.columns = "select", columns
        return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
        return self

    def delete(self):
        self.op = "delete"
        return self

    # filters
    def _add(self, kind, column, value):
        self.filters.append((("not." if self._negate else "") + kind, column, value))
        self._negate = False
        return self

    def eq(self, column, value):
        return self._add("eq", column, value)

    def neq(self, column, value):
        return self._add("neq", column, value)

    def is_(self, column, value):
        return self._add("is", column, value)

    def in_(self, column, values):
        return self._add("in", column, list(values))

    def lt(self, column, value):
        return self._add("lt", column, value)

    def gte(self, column, value):
        return self._add("gte", column, value)

    def gt(self, column, value):
        return self._add("gt", column, value)

    def lte(self, column, value):
        return self._add("lte", column, value)

    def or_(self, expression):
        return self._add("or", "", expression)

    @property
    def not_(self):
        self._negate = True
        return self

    def range(self, start, end):
        self._window = (start, end)
        return self

    def order(self, column, desc=False):
        self._order = (column, desc)
        return self

    def has(self, kind, column, value=None):
        return any(f[0] == kind and f[1] == column and (value is None or f[2] == value) for f in self.filters)

    def execute(self):
        self._client.statements.append(self)
        return self._client.answer(self)


class FakeClient:
    """rows answers selects on applications (paged the way PostgREST pages). update_data is what an
    update returns (the rows it matched); insert_error is raised by the next insert when set;
    missing_columns makes a select naming one of them fail the way PostgREST does."""

    def __init__(self, rows=None, places=None):
        self.rows = rows or []
        self.places = places or []
        self.statements = []
        self.update_data = [{"id": "matched"}]
        self.insert_error = None
        self.missing_columns = ()
        self._inserted = 0

    def table(self, name):
        return FakeQuery(self, name)

    def answer(self, q):
        if q.op == "select":
            for column in self.missing_columns:
                if column in q.columns.split(",") or q.has("is", column):
                    raise Exception(f"{{'code': '42703', 'message': 'column applications.{column} does not exist'}}")
            rows = self.places if q.table == "location_geocodes" else self.rows
            start, end = q._window or (0, len(rows) - 1)
            return Result(rows[start:min(end + 1, start + 1000)])
        if q.op == "insert":
            if self.insert_error:
                error, self.insert_error = self.insert_error, None
                raise error
            self._inserted += 1
            return Result([{**q.payload, "id": f"new-{self._inserted}"}])
        if q.op == "update":
            return Result(list(self.update_data))
        return Result([])

    def of(self, op, table="applications"):
        return [s for s in self.statements if s.op == op and s.table == table]

    @property
    def writes(self):
        return [s for s in self.statements if s.op != "select"]


def stored(company="Acme", role="Software Intern", url="https://acme.example/jobs/1", **extra):
    """One row as the pre-load reads it; a scraped, unverified, filled-in row unless told otherwise."""
    row = {
        "id": extra.pop("id", "row-1"), "company": company, "role": role, "url": url, "status": "scraped",
        "source": "Greenhouse", "archived": False, "verified_at": None, "employer_url": None,
        "duplicate_of": None, "category": "Software Engineering", "cv_required": "Yes",
        "cover_letter_required": "No", "sponsors_visa": "false", "salary_range": "£25,000",
        "work_mode": "Hybrid", "deadline": days_from_now(120), "opening_date": "2026-10-01",
        "last_scraped_at": None, "advert_open": None, "event_date": None,
    }
    row.update(extra)
    return row


# ─── a stand-in that behaves like the table ─────────────────────────────────
# FakeClient above answers every update with one fixed row, so a test built on it can only say
# that a filter was sent. This one keeps the rows, evaluates every filter the way the database
# does (a null never satisfies a comparison) and applies each write, so a test can run a whole
# scrape or several in a row and then look at what the table holds.


def _compare(kind, stored, wanted):
    if kind == "in":
        return stored in wanted
    if stored is None:
        return False
    if kind == "eq":
        return stored == wanted
    if kind == "neq":
        return stored != wanted
    a, b = str(stored), str(wanted)
    return {"lt": a < b, "lte": a <= b, "gt": a > b, "gte": a >= b}[kind]


def _is(stored, wanted):
    word = str(wanted).lower()
    if word in ("null", "none"):
        return stored is None
    return stored is (word == "true")


def _matches(row, flt):
    kind, column, value = flt
    negate = kind.startswith("not.")
    kind = kind[4:] if negate else kind
    if kind == "or":
        # the one shape the scraper sends: "column.op.value,column.op.value"
        result = False
        for part in value.split(","):
            col, op, operand = part.split(".", 2)
            result = result or _matches(row, (op, col, operand))
    elif kind == "is":
        result = _is(row.get(column), value)
    else:
        if row.get(column) is None and kind != "in":
            # a comparison with null is unknown, which no filter passes, negated or not
            return False
        result = _compare(kind, row.get(column), value)
    return (not result) if negate else result


class StatefulClient(FakeClient):
    """rows is the applications table. Selects, inserts, updates and deletes all act on it and
    links are unique, as they are in the real table."""

    def __init__(self, rows=None, places=None):
        super().__init__([dict(r) for r in (rows or [])], places)

    def _hits(self, q):
        return [r for r in self.rows if all(_matches(r, f) for f in q.filters)]

    def _unique(self, url, but=None):
        if url and any(r.get("url") == url and r is not but for r in self.rows):
            raise Exception("{'code': '23505', 'message': 'duplicate key value violates unique constraint'}")

    def answer(self, q):
        if q.table != "applications":
            return super().answer(q)
        if q.op == "select":
            for column in self.missing_columns:
                if column in q.columns.split(","):
                    raise Exception(f"{{'code': '42703', 'message': 'column applications.{column} does not exist'}}")
            hits = self._hits(q)
            if q._order:
                hits.sort(key=lambda r: str(r.get(q._order[0]) or ""), reverse=q._order[1])
            start, end = q._window or (0, len(hits) - 1)
            hits = hits[start:end + 1]
            if q.columns.strip() == "*":
                return Result([dict(r) for r in hits])
            return Result([{c: r.get(c) for c in q.columns.split(",")} for r in hits])
        if q.op == "insert":
            if self.insert_error:
                error, self.insert_error = self.insert_error, None
                raise error
            self._unique(q.payload.get("url"))
            self._inserted += 1
            row = {"archived": False, "verified_at": None, "duplicate_of": None, "advert_open": None,
                   "employer_url": None, **q.payload, "id": f"new-{self._inserted}"}
            self.rows.append(row)
            return Result([dict(row)])
        hits = self._hits(q)
        if q.op == "update":
            for row in hits:
                if "url" in q.payload:
                    self._unique(q.payload["url"], but=row)
                row.update(q.payload)
            return Result([dict(r) for r in hits])
        if q.op == "delete":
            self.rows = [r for r in self.rows if not any(r is h for h in hits)]
            return Result([dict(r) for r in hits])
        return Result([])

    def row(self, row_id):
        return next(r for r in self.rows if r.get("id") == row_id)

    def by_url(self, url):
        return next((r for r in self.rows if r.get("url") == url), None)

    @property
    def shown(self):
        """What the dashboard lists: rows that are not archived and are not a second listing."""
        return [r for r in self.rows if not r.get("archived") and not r.get("duplicate_of")]
