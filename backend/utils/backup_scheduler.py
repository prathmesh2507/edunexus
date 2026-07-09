from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger


scheduler = BackgroundScheduler(daemon=True)


def schedule_backup(app, frequency, time, job):
    scheduled_time = datetime.strptime(time, "%H:%M")
    trigger_options = {
        "hour": scheduled_time.hour,
        "minute": scheduled_time.minute,
        "timezone": "UTC",
    }
    if frequency == "weekly":
        trigger_options["day_of_week"] = "mon"
    elif frequency != "daily":
        raise ValueError("frequency must be daily or weekly")

    if app.config.get("TESTING"):
        return
    if not scheduler.running:
        scheduler.start()
    scheduler.add_job(
        job,
        CronTrigger(**trigger_options),
        args=[app],
        id="daily_database_backup",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )


def remove_backup_schedule():
    if scheduler.get_job("daily_database_backup"):
        scheduler.remove_job("daily_database_backup")
