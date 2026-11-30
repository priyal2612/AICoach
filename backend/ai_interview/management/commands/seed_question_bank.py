"""Seeds a small, reviewed MCQ bank (Python, SQL, JavaScript, backend developer). Safe to re-run."""

from django.core.management.base import BaseCommand

from ai_interview.models import QuestionBankItem

# (topic, difficulty, question, options, correct_index, explanation)
BANK = [
    ("python", "easy", "What does len([1, [2, 3], 4]) return?", ["3", "4", "2", "An error"], 0,
     "The list has three elements; the inner list counts as one."),
    ("python", "easy", "Which of these is immutable?", ["list", "dict", "tuple", "set"], 2,
     "Tuples can't be changed after creation; lists, dicts and sets can."),
    ("python", "medium", "What is printed by: x = [1, 2]; y = x; y.append(3); print(x)?",
     ["[1, 2]", "[1, 2, 3]", "[3]", "An error"], 1, "y and x name the same list object, so appending via y changes x."),
    ("python", "medium", "What does a generator expression return?",
     ["A list", "A lazy iterator", "A tuple", "A set"], 1,
     "Generator expressions produce values one at a time, on demand."),
    ("python", "hard", "Why can a mutable default argument (def f(a=[])) cause bugs?",
     ["It is re-created on every call", "It is shared across calls", "It is always None", "Python forbids it"], 1,
     "Defaults are evaluated once at definition time, so the same list is reused by every call."),
    ("python", "hard", "Which statement about the GIL in CPython is true?",
     ["It makes all code thread-safe", "It lets only one thread run Python bytecode at a time",
      "It prevents multiprocessing", "It only affects I/O"], 1,
     "The GIL serialises bytecode execution; I/O-bound threads still help, CPU-bound ones don't."),
    ("sql", "easy", "Which clause filters rows after GROUP BY?", ["WHERE", "HAVING", "ORDER BY", "LIMIT"], 1,
     "HAVING filters groups; WHERE filters rows before grouping."),
    ("sql", "easy", "Which join returns only rows with matches in both tables?",
     ["LEFT JOIN", "FULL OUTER JOIN", "INNER JOIN", "CROSS JOIN"], 2, "INNER JOIN keeps only matching pairs."),
    ("sql", "medium", "COUNT(column) differs from COUNT(*) because it...",
     ["Counts distinct values", "Ignores NULLs in that column", "Is faster", "Counts tables"], 1,
     "COUNT(column) skips NULL values; COUNT(*) counts every row."),
    ("sql", "medium", "What does an index mainly speed up?", ["Inserts", "Lookups and range scans", "Deletes of all rows",
                                                               "Schema changes"], 1,
     "Indexes speed reads that filter or sort on the indexed columns, at some cost to writes."),
    ("sql", "hard", "Which window function gives a running total of sales by date?",
     ["SUM(sales) OVER (ORDER BY date)", "SUM(sales) GROUP BY date", "RANK() OVER (date)", "COUNT(*) OVER ()"], 0,
     "SUM with OVER (ORDER BY ...) accumulates in order without collapsing rows."),
    ("sql", "hard", "Which isolation level prevents non-repeatable reads but may allow phantom reads (per the SQL "
     "standard)?", ["READ UNCOMMITTED", "READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"], 2,
     "REPEATABLE READ keeps rows you read stable; new matching rows (phantoms) may still appear."),
    ("javascript", "easy", "What does typeof null return?", ["'null'", "'object'", "'undefined'", "'number'"], 1,
     "A long-standing quirk: typeof null is 'object'."),
    ("javascript", "easy", "Which keyword declares a block-scoped variable that can be reassigned?",
     ["var", "let", "const", "static"], 1, "let is block-scoped and reassignable; const can't be reassigned."),
    ("javascript", "medium", "What does Promise.all do if one promise rejects?",
     ["Waits for the others, then resolves", "Rejects immediately with that reason", "Ignores it", "Retries it"], 1,
     "Promise.all rejects as soon as any input rejects."),
    ("javascript", "medium", "What is printed: console.log([1, 2, 3].map(n => n * 2).filter(n => n > 2))?",
     ["[2, 4, 6]", "[4, 6]", "[6]", "[]"], 1, "map gives [2, 4, 6]; filter keeps values above 2."),
    ("javascript", "hard", "In the event loop, which runs first after the current task?",
     ["setTimeout callbacks", "Microtasks (promise callbacks)", "requestAnimationFrame", "I/O callbacks"], 1,
     "The microtask queue is drained before the next macrotask such as a timer."),
    ("javascript", "hard", "What does Object.freeze(obj) NOT prevent?",
     ["Adding properties", "Changing top-level properties", "Changing properties of nested objects",
      "Deleting properties"], 2, "freeze is shallow: nested objects stay mutable."),
    ("backend developer", "easy", "Which HTTP status means the resource was created?", ["200", "201", "204", "302"], 1,
     "201 Created is returned when a request created a new resource."),
    ("backend developer", "easy", "Which HTTP method is idempotent by definition?", ["POST", "PUT", "PATCH",
                                                                                    "CONNECT"], 1,
     "PUT replaces a resource; repeating it has the same effect."),
    ("backend developer", "medium", "Why use an Idempotency-Key on a payment request?",
     ["To encrypt it", "So a retried request is not executed twice", "To speed it up", "To log it"], 1,
     "The server stores the first result and returns it for retries with the same key."),
    ("backend developer", "medium", "What does a database transaction guarantee with atomicity?",
     ["All statements succeed or none do", "Faster queries", "No locks are taken", "Data is encrypted"], 0,
     "Atomicity means partial changes are never left behind."),
    ("backend developer", "hard", "What problem does the transactional outbox pattern solve?",
     ["Slow queries", "Publishing an event only if the database change committed", "Password storage",
      "Load balancing"], 1, "The event row commits with the change; a relay publishes it afterwards."),
    ("backend developer", "hard", "Which cache strategy writes to the cache and the database at the same time?",
     ["Cache-aside", "Write-through", "Write-behind", "Read-through"], 1,
     "Write-through updates both synchronously, keeping the cache consistent at the cost of write latency."),
]


class Command(BaseCommand):
    help = "Seed a small reviewed MCQ question bank."

    def handle(self, *args, **options):
        for topic, level, question, choices, correct, why in BANK:
            QuestionBankItem.objects.get_or_create(question=question, defaults={
                "topic": topic, "difficulty": level, "options": choices, "correct_index": correct,
                "explanation": why, "reviewed": True, "source": "seed"})
        self.stdout.write(f"question bank: {QuestionBankItem.objects.count()} items")
