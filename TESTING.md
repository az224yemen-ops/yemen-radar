# Test suites

This repository contains two independent FastAPI applications. Their `app`
packages and HTTP contracts are different, so run their tests from their own
project roots and in separate Python processes. Do not invoke pytest at the
repository root with both test directories as arguments.

## Main repository application

From the repository root, run:

```powershell
python -m pytest -q tests
```

The root `pytest.ini` limits collection to the root `tests/` directory. A
matching discovery count from `unittest` is not evidence that `unittest discover`
executes the same tests with the same fixtures and lifecycle, so do not use it
as a substitute for the pytest command above.

## Embedded YOSIN Ar application

Use an environment separate from the main project's environment. From
`yemen-radar-yosin-ar/yemen-radar`, create/use a venv outside the repository,
install that project's own requirements, and run:

```powershell
python -m venv "$env:TEMP\yemen-radar-embedded-tests"
& "$env:TEMP\yemen-radar-embedded-tests\Scripts\python.exe" -m pip install -r requirements.txt
& "$env:TEMP\yemen-radar-embedded-tests\Scripts\python.exe" -m pytest -q tests
```

The embedded application's `pytest.ini` keeps its discovery inside its own
`tests/` tree. Its `test_smoke.py` asserts the embedded application's older
routes and response formats; those are not contracts for the main application.
Keep any stale embedded expectations visible as failures in that suite rather
than suppressing them or counting them as main-application failures.

Each suite initializes its own test database and imports its own `app` package.
Never collect both suites into one pytest/unittest process: Python caches the
first imported `app` package in `sys.modules`, making later imports ambiguous.
