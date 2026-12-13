"""Optional Celery background tasks (Stage 5).

Without CELERY_BROKER_URL (Render free / Termux) every job runs
synchronously inline through the same functions — nothing is skipped.
"""
