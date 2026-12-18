from datetime import date, datetime, timedelta
import calendar as py_calendar

import json
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
from urllib.parse import urlparse

from flask import Flask, render_template, redirect, url_for, request, flash
from flask_login import (
    LoginManager, login_user, logout_user,
    login_required, current_user
)

from config import Config
from models import db, User, Task, Event, RestPeriod

app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Сначала войдите в аккаунт."


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


with app.app_context():
    db.create_all()


def get_record_model(record_type):
    models = {
        "task": Task,
        "event": Event,
        "rest": RestPeriod
    }
    return models.get(record_type)


def get_user_record(record_type, record_id):
    model = get_record_model(record_type)

    if model is None:
        return None

    record = db.session.get(model, record_id)

    if record is None or record.user_id != current_user.id:
        return None

    return record


def parse_date(value):
    return datetime.strptime(value, "%Y-%m-%d").date()


def parse_time(value):
    if not value:
        return None
    return datetime.strptime(value, "%H:%M").time()


def get_public_holidays(year):
    urls = [
        f"https://nagerholidays.com/api/v4/Holidays/RU/{year}",
        f"https://date.nager.at/api/v3/PublicHolidays/{year}/RU"
    ]

    for url in urls:
        try:
            request_api = Request(
                url,
                headers={
                    "User-Agent": "Ticklytics/1.0",
                    "Accept": "application/json"
                }
            )

            with urlopen(request_api, timeout=3) as response:
                data = response.read().decode("utf-8")
                holidays = json.loads(data)

            if not isinstance(holidays, list):
                continue

            result = []

            for holiday in holidays:
                holiday_date = holiday.get("date")
                holiday_name = holiday.get("name")

                if holiday_date and holiday_name:
                    result.append({
                        "date": holiday_date,
                        "name": holiday_name
                    })

            if result:
                print(f"Праздники получены: {url}")
                print(f"Количество праздников: {len(result)}")
                return result

        except Exception as error:
            print(f"Ошибка запроса {url}: {error}")

    print(f"Не удалось получить праздники за {year} год")
    return []


@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not username or not email or not password:
            flash("Заполните все обязательные поля.")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Пароль должен содержать минимум 8 символов.")
            return redirect(url_for("register"))

        existing_user = db.session.execute(
            db.select(User).filter_by(email=email)
        ).scalar_one_or_none()

        if existing_user:
            flash("Пользователь с такой почтой уже зарегистрирован.")
            return redirect(url_for("register"))

        user = User(username=username, email=email)
        user.set_password(password)

        db.session.add(user)
        db.session.commit()

        login_user(user)
        return redirect(url_for("dashboard"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = db.session.execute(
            db.select(User).filter_by(email=email)
        ).scalar_one_or_none()

        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("dashboard"))

        flash("Неверная почта или пароль.")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))


@app.route("/tasks")
@login_required
def all_tasks():
    period = request.args.get("period", "all")
    today = date.today()

    query = Task.query.filter_by(user_id=current_user.id)

    if period == "day":
        query = query.filter(Task.due_date == today)

    elif period == "week":
        week_start = today - timedelta(days=today.weekday())
        week_end = week_start + timedelta(days=6)

        query = query.filter(
            Task.due_date >= week_start,
            Task.due_date <= week_end
        )

    elif period == "month":
        query = query.filter(
            db.extract("year", Task.due_date) == today.year,
            db.extract("month", Task.due_date) == today.month
        )

    tasks = query.order_by(Task.due_date.asc()).all()

    # Статистика выполнения задач по выбранному периоду
    total_tasks = len(tasks)

    completed_tasks = sum(
        1 for task in tasks
        if task.status == "Выполнена"
    )

    pending_tasks = total_tasks - completed_tasks

    overdue_tasks = sum(
        1 for task in tasks
        if task.due_date < today
        and task.status != "Выполнена"
    )

    completion_percent = (
        round(completed_tasks / total_tasks * 100)
        if total_tasks > 0 else 0
    )

    return render_template(
        "tasks.html",
        tasks=tasks,
        period=period,
        today=today,
        total_tasks=total_tasks,
        completed_tasks=completed_tasks,
        pending_tasks=pending_tasks,
        overdue_tasks=overdue_tasks,
        completion_percent=completion_percent
    )


@app.route("/calendar")
@login_required
def calendar_page():
    today = date.today()

    # Месяц
    try:
        year = int(request.args.get("year", today.year))
        month = int(request.args.get("month", today.month))

        if month < 1 or month > 12:
            raise ValueError

        first_day = date(year, month, 1)

    except (ValueError, TypeError):
        first_day = date(today.year, today.month, 1)

    year = first_day.year
    month = first_day.month

    # Недели
    weeks = py_calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)

    calendar_start = weeks[0][0]
    calendar_end = weeks[-1][-1]

    # Записи пользователя
    tasks = Task.query.filter(
        Task.user_id == current_user.id,
        Task.due_date >= calendar_start,
        Task.due_date <= calendar_end
    ).all()

    events = Event.query.filter(
        Event.user_id == current_user.id,
        Event.date >= calendar_start,
        Event.date <= calendar_end
    ).all()

    rests = RestPeriod.query.filter(
        RestPeriod.user_id == current_user.id,
        RestPeriod.date >= calendar_start,
        RestPeriod.date <= calendar_end
    ).all()

    # Записи по датам
    days = {}

    for week in weeks:
        for day in week:
            days[day] = {
                "date": day,
                "is_current_month": day.month == month,
                "is_today": day == today,
                "records": [],
                "busy_percent": 0,
                "load_level": "low"
            }

    for event in events:
        days[event.date]["records"].append({
            "id": event.id,
            "title": event.title,
            "type": "event",
            "start": event.start_time.strftime("%H:%M"),
            "end": event.end_time.strftime("%H:%M"),
            "color": event.color,
            "location": event.location,
            "notes": event.notes
        })

    for task in tasks:
        record = {
            "id": task.id,
            "title": task.title,
            "type": "task",
            "start": None,
            "end": None,
            "status": task.status,
            "notes": task.notes
        }

        if task.start_time and task.end_time:
            record["start"] = task.start_time.strftime("%H:%M")
            record["end"] = task.end_time.strftime("%H:%M")

        days[task.due_date]["records"].append(record)

    for rest in rests:
        days[rest.date]["records"].append({
            "id": rest.id,
            "title": rest.title,
            "type": "rest",
            "start": rest.start_time.strftime("%H:%M"),
            "end": rest.end_time.strftime("%H:%M"),
            "notes": rest.notes
        })

    # Загруженность дня
    for day, data in days.items():
        intervals = []

        for record in data["records"]:
            if record["type"] not in ("event", "task"):
                continue

            if not record["start"] or not record["end"]:
                continue

            start_hour, start_minute = map(
                int, record["start"].split(":")
            )
            end_hour, end_minute = map(
                int, record["end"].split(":")
            )

            start = start_hour * 60 + start_minute
            end = end_hour * 60 + end_minute

            if end > start:
                intervals.append((start, end))

        intervals.sort()

        busy_minutes = 0

        if intervals:
            current_start, current_end = intervals[0]

            for start, end in intervals[1:]:
                if start <= current_end:
                    current_end = max(current_end, end)
                else:
                    busy_minutes += current_end - current_start
                    current_start, current_end = start, end

            busy_minutes += current_end - current_start

        # Учитываем 16 часов (остальные 8 на сон)
        percent = min(round(busy_minutes / 960 * 100), 100)

        data["busy_percent"] = percent

        if percent < 30:
            data["load_level"] = "low"
        elif percent < 60:
            data["load_level"] = "medium"
        elif percent < 85:
            data["load_level"] = "high"
        else:
            data["load_level"] = "very-high"

        data["records"].sort(
            key=lambda item: (
                item["start"] is None,
                item["start"] or ""
            )
        )

    selected_date = request.args.get("selected")

    try:
        selected_date = date.fromisoformat(selected_date)
        if selected_date not in days:
            selected_date = today if today in days else first_day
    except (ValueError, TypeError):
        selected_date = today if today in days else first_day

    selected_records = days[selected_date]["records"]

    all_holidays = get_public_holidays(year)

    # Праздник конкретной даты
    selected_holidays = [
        holiday for holiday in all_holidays
        if holiday["date"] == selected_date.isoformat()
    ]

    previous_month = first_day - timedelta(days=1)

    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)

    month_names = [
        "Январь", "Февраль", "Март", "Апрель",
        "Май", "Июнь", "Июль", "Август",
        "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"
    ]

    return render_template(
        "my_calendar.html",
        weeks=weeks,
        days=days,
        year=year,
        month=month,
        month_name=month_names[month - 1],
        previous_month=previous_month,
        next_month=next_month,
        selected_date=selected_date,
        selected_records=selected_records,
        selected_holidays=selected_holidays,
    )


@app.route("/dashboard")
@login_required
def dashboard():
    today = date.today()

    selected_date_str = request.args.get("day")

    try:
        selected_date = (
            date.fromisoformat(selected_date_str)
            if selected_date_str else today
        )
    except ValueError:
        selected_date = today

    tasks = db.session.execute(
        db.select(Task)
        .filter_by(user_id=current_user.id)
        .order_by(Task.due_date, Task.start_time)
    ).scalars().all()

    events = db.session.execute(
        db.select(Event)
        .filter_by(user_id=current_user.id)
        .order_by(Event.date, Event.start_time)
    ).scalars().all()

    rest_periods = db.session.execute(
        db.select(RestPeriod)
        .filter_by(user_id=current_user.id)
        .order_by(RestPeriod.date, RestPeriod.start_time)
    ).scalars().all()

    today_tasks = [
        task for task in tasks
        if task.due_date == selected_date
    ]

    today_events = [
        event for event in events
        if event.date == selected_date
    ]

    today_rest = [
        rest for rest in rest_periods
        if rest.date == selected_date
    ]

    # Расчёт загруженности выбранного дня
    intervals = []

    # Мероприятия
    for event in today_events:
        start = event.start_time.hour * 60 + event.start_time.minute
        end = event.end_time.hour * 60 + event.end_time.minute

        if end > start:
            intervals.append((start, end))

    # Задачи с назначенным временем
    for task in today_tasks:
        if task.start_time and task.end_time:
            start = task.start_time.hour * 60 + task.start_time.minute
            end = task.end_time.hour * 60 + task.end_time.minute

            if end > start:
                intervals.append((start, end))

    intervals.sort()

    busy_minutes = 0

    if intervals:
        current_start, current_end = intervals[0]

        for start, end in intervals[1:]:
            if start <= current_end:
                current_end = max(current_end, end)
            else:
                busy_minutes += current_end - current_start
                current_start, current_end = start, end

        busy_minutes += current_end - current_start

    # 16 часов = 100%
    today_load = min(round(busy_minutes / 960 * 100), 100)

    if today_load < 30:
        today_load_level = "low"
    elif today_load < 60:
        today_load_level = "medium"
    elif today_load < 85:
        today_load_level = "high"
    else:
        today_load_level = "very-high"

    today_total_tasks = len(today_tasks)

    today_completed_tasks = sum(
        1 for task in today_tasks
        if task.status == "Выполнена"
    )

    today_pending_tasks = (
            today_total_tasks - today_completed_tasks
    )

    today_completion = (
        round(today_completed_tasks / today_total_tasks * 100)
        if today_total_tasks > 0 else 0
    )

    # Ближайшие три дня
    upcoming_days = []

    for offset in range(1, 4):
        day = selected_date + timedelta(days=offset)

        day_tasks = [
            task for task in tasks
            if task.due_date == day
        ]

        day_events = [
            event for event in events
            if event.date == day
        ]

        day_rest = [
            rest for rest in rest_periods
            if rest.date == day
        ]

        upcoming_days.append({
            "date": day,
            "tasks": day_tasks,
            "events": day_events,
            "rest": day_rest
        })

    return render_template(
        "dashboard.html",
        today=today,
        selected_date=selected_date,
        timedelta=timedelta,

        tasks=tasks,
        events=events,
        rest_periods=rest_periods,

        today_tasks=today_tasks,
        today_events=today_events,
        today_rest=today_rest,

        today_total_tasks=today_total_tasks,
        today_completed_tasks=today_completed_tasks,
        today_pending_tasks=today_pending_tasks,
        today_completion=today_completion,
        today_load=today_load,
        today_load_level=today_load_level,

        upcoming_days=upcoming_days
    )


def redirect_after_add():
    if request.form.get("return_to") == "calendar":
        try:
            selected = parse_date(request.form.get("return_date", ""))
        except (ValueError, TypeError):
            selected = date.today()

        return redirect(url_for(
            "calendar_page",
            year=selected.year,
            month=selected.month,
            selected=selected.isoformat()
        ))

    return redirect(url_for("dashboard"))


@app.route("/add_task", methods=["POST"])
@login_required
def add_task():
    try:
        title = request.form.get("title", "").strip()
        due_date = parse_date(request.form.get("due_date", ""))

        start_value = request.form.get("start_time", "")
        end_value = request.form.get("end_time", "")

        start_time = parse_time(start_value)
        end_time = parse_time(end_value)

        if not title:
            raise ValueError

        if bool(start_time) != bool(end_time):
            raise ValueError

        if start_time and end_time <= start_time:
            raise ValueError

        duration_value = request.form.get("duration", "").strip()
        duration = int(duration_value) if duration_value else None

        if duration is not None and duration <= 0:
            raise ValueError

        task = Task(
            title=title,
            due_date=due_date,
            duration=duration,
            start_time=start_time,
            end_time=end_time,
            priority=request.form.get("priority") or None,
            notes=request.form.get("notes", "").strip() or None,
            user_id=current_user.id
        )

        db.session.add(task)
        db.session.commit()
        flash("Задача добавлена.")

    except (ValueError, TypeError):
        db.session.rollback()
        flash("Не удалось добавить задачу. Проверьте введённые данные.")

    return redirect_after_add()


@app.route("/add_event", methods=["POST"])
@login_required
def add_event():
    try:
        title = request.form.get("title", "").strip()
        date = parse_date(request.form.get("date", ""))

        start_time = parse_time(request.form.get("start_time", ""))
        end_time = parse_time(request.form.get("end_time", ""))

        if not title or not start_time or not end_time:
            raise ValueError

        if end_time <= start_time:
            raise ValueError

        event = Event(
            title=title,
            date=date,
            start_time=start_time,
            end_time=end_time,
            location=request.form.get("location", "").strip() or None,
            color=request.form.get("color") or "#E2E0E9",
            notes=request.form.get("notes", "").strip() or None,
            user_id=current_user.id
        )

        db.session.add(event)
        db.session.commit()
        flash("Мероприятие добавлено.")

    except (ValueError, TypeError):
        db.session.rollback()
        flash("Не удалось добавить мероприятие. Проверьте данные.")

    return redirect_after_add()


@app.route("/add_rest", methods=["POST"])
@login_required
def add_rest():
    try:
        title = request.form.get("title", "").strip()
        date = parse_date(request.form.get("date", ""))

        start_time = parse_time(request.form.get("start_time", ""))
        end_time = parse_time(request.form.get("end_time", ""))

        if not title or not start_time or not end_time:
            raise ValueError

        if end_time <= start_time:
            raise ValueError

        rest = RestPeriod(
            title=title,
            date=date,
            start_time=start_time,
            end_time=end_time,
            notes=request.form.get("notes", "").strip() or None,
            user_id=current_user.id
        )

        db.session.add(rest)
        db.session.commit()
        flash("Период отдыха добавлен.")

    except (ValueError, TypeError):
        db.session.rollback()
        flash("Не удалось добавить отдых. Проверьте данные.")

    return redirect_after_add()


@app.route("/toggle_task/<int:task_id>", methods=["POST"])
@login_required
def toggle_task(task_id):
    task = get_user_record("task", task_id)

    if task is None:
        flash("Задача не найдена.")
        return redirect(url_for("dashboard"))

    if task.status == "Выполнена":
        task.status = "Не выполнена"
    else:
        task.status = "Выполнена"

    db.session.commit()
    flash("Статус задачи изменён.")

    return redirect(get_return_url())


def get_return_url():
    referrer = request.referrer

    if referrer:
        parsed_url = urlparse(referrer)

        if parsed_url.netloc == request.host:
            return referrer

    return url_for("dashboard")


@app.route("/edit/<string:record_type>/<int:record_id>", methods=["GET", "POST"])
@login_required
def edit_record(record_type, record_id):
    record = get_user_record(record_type, record_id)

    if record is None:
        flash("Запись не найдена.")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        try:
            title = request.form.get("title", "").strip()

            if not title:
                raise ValueError

            record.title = title
            record.notes = request.form.get("notes", "").strip() or None

            if record_type == "task":
                record.due_date = parse_date(request.form.get("date", ""))

                start_time = parse_time(request.form.get("start_time", ""))
                end_time = parse_time(request.form.get("end_time", ""))

                if bool(start_time) != bool(end_time):
                    raise ValueError

                if start_time and end_time <= start_time:
                    raise ValueError

                duration_value = request.form.get("duration", "").strip()
                duration = int(duration_value) if duration_value else None

                if duration is not None and duration <= 0:
                    raise ValueError

                record.start_time = start_time
                record.end_time = end_time
                record.duration = duration
                record.priority = request.form.get("priority") or None
                record.status = request.form.get("status", "Не выполнена")

                if record.status not in ["Не выполнена", "Выполнена"]:
                    raise ValueError

            else:
                record.date = parse_date(request.form.get("date", ""))

                start_time = parse_time(request.form.get("start_time", ""))
                end_time = parse_time(request.form.get("end_time", ""))

                if not start_time or not end_time or end_time <= start_time:
                    raise ValueError

                record.start_time = start_time
                record.end_time = end_time

                if record_type == "event":
                    record.location = request.form.get("location", "").strip() or None
                    record.color = request.form.get("color") or "#E2E0E9"

            db.session.commit()
            flash("Изменения сохранены.")
            return redirect(get_return_url())

        except (ValueError, TypeError):
            db.session.rollback()
            flash("Проверьте введённые данные. Изменения не сохранены.")

    return render_template(
        "edit_record.html",
        record=record,
        record_type=record_type
    )


@app.route("/delete/<string:record_type>/<int:record_id>", methods=["POST"])
@login_required
def delete_record(record_type, record_id):
    record = get_user_record(record_type, record_id)

    if record is None:
        flash("Запись не найдена.")
        return redirect(url_for("dashboard"))

    db.session.delete(record)
    db.session.commit()

    flash("Запись удалена.")
    return redirect(get_return_url())


if __name__ == "__main__":
    app.run(debug=True)
