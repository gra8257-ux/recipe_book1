from config import app, db, UPLOAD_FOLDER, ALLOWED_EXTENSIONS
from models import User, Recipe, CATEGORIES
from flask import render_template, request, redirect, url_for, flash, abort
from flask_login import login_user, login_required, logout_user, current_user
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename
from uuid import uuid4
# Главная страница
@app.route("/")
def index():
    category = request.args.get('category')
    search = request.args.get('search', '').strip()

    # Получаем номер страницы
    page = request.args.get('page', 1, type=int)

    query = db.select(Recipe).where(
        Recipe.status == "Опубликован"
    )

    if category:
        query = query.where(Recipe.category == category)

    if search:
        query = query.where(Recipe.title.ilike(f"%{search}%"))

    # Разбиваем рецепты на страницы по 27 штук
    pagination = db.paginate(
        query,
        page=page,
        per_page=18,
        error_out=False
    )

    recipes = pagination.items

    return render_template(
        "home.html",
        recipes=recipes,
        categories=CATEGORIES,
        search=search,
        category=category,
        pagination=pagination
    )


# Страница просмотра отдельного рецепта
@app.route("/recipe/<int:recipe_id>")
def recipe_detail(recipe_id):
    recipe = db.get_or_404(Recipe, recipe_id)
    return render_template("recipe.html", recipe=recipe)


# Страница входа
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = db.session.scalars(
            db.select(User).where(User.username == username)
        ).first()

        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("index"))

        flash("Неверный логин или пароль.", "error")
        return redirect(url_for("login"))

    return render_template("login.html")


# Выход из аккаунта
@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))


# Профиль
@app.route("/profile")
@login_required
def profile():
    user = db.session.get(User, current_user.id)

    recipes = db.session.scalars(
        db.select(Recipe).where(Recipe.user_id == user.id)
    ).all()

    return render_template(
        "profile.html",
        user=user,
        recipes=recipes
    )
# Удаление собственного рецепта
@app.route("/delete_recipe/<int:recipe_id>", methods=["POST"])
@login_required
def delete_recipe(recipe_id):

    # Находим рецепт, который принадлежит текущему пользователю
    recipe = db.session.scalar(
        db.select(Recipe).where(
            Recipe.id == recipe_id,
            Recipe.user_id == current_user.id
        )
    )

    # Если рецепт не найден или принадлежит другому пользователю
    if recipe is None:
        abort(404)

    # Удаляем рецепт из базы данных
    db.session.delete(recipe)
    db.session.commit()

    flash("Рецепт успешно удалён.", "success")

    return redirect(url_for("profile"))

# Страница регистрации
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        # Проверка: занят ли логин И почта
        existing_user = db.session.scalars(
            db.select(User).where(
                or_(User.username == username, User.email == email)
            )
        ).first()

        if existing_user:
            flash("Ошибка: это имя пользователя или почта уже заняты.", "error")
            return redirect(url_for("register"))

        new_user = User(
            username=username,
            email=email
        )

        new_user.set_password(password)

        try:
            db.session.add(new_user)
            db.session.commit()

            flash("Пользователь успешно создан!", "success")

        except IntegrityError:
            db.session.rollback()
            flash("Ошибка при сохранении. Попробуйте еще раз.", "error")

        return redirect(url_for("register"))

    return render_template("register.html")


# Удаление аккаунта (позже сделать только для администратора)
@app.route("/delete/<int:user_id>", methods=["POST"])
def delete_user(user_id):
    user = db.get_or_404(User, user_id)

    db.session.delete(user)
    db.session.commit()

    flash(f"Пользователь '{user.username}' успешно удален.", "success")

    return redirect(url_for("register"))


# Добавление рецептов с фотографиями
@app.route("/add_recipe", methods=["GET", "POST"])
@login_required
def add_recipe():
    if request.method == "POST":

        title = request.form.get("title", "").strip()
        category = request.form.get("category")
        time = request.form.get("time", "").strip()
        portions = request.form.get("portions", "").strip()
        calories = request.form.get("calories", "").strip()
        ingredients = request.form.get("ingredients", "").splitlines()
        steps = request.form.get("steps", "").splitlines()

        # Получаем фотографию из формы
        image_file = request.files.get("image")

        # Проверяем заполнение текстовых полей
        if not all([title, category, time, portions, calories]) \
                or not ingredients or not steps:
            return "Заполните все поля (включая категорию)", 400

        # Проверяем, выбрана ли фотография
        if not image_file or image_file.filename == "":
            return "Выберите фотографию рецепта", 400

        # Проверяем формат фотографии
        if "." not in image_file.filename:
            return "Неверный формат файла", 400

        extension = image_file.filename.rsplit(".", 1)[-1].lower()

        if extension not in ALLOWED_EXTENSIONS:
            return "Разрешены только JPG, JPEG, PNG и WEBP", 400

        # Создаём уникальное имя файла
        filename = secure_filename(f"{uuid4().hex}.{extension}")

        # Сохраняем фотографию в папку uploads
        image_path = UPLOAD_FOLDER / filename
        image_file.save(image_path)

        # Создаём новый рецепт
        new_recipe = Recipe(
            title=title,
            category=category,
            time=time,
            portions=portions,
            calories=calories,
            ingredients=ingredients,
            steps=steps,
            image=f"uploads/{filename}",
            user_id=current_user.id,
            status="На рассмотрении"  # 👈 Отправляем в админку на проверку
        )

        try:
            db.session.add(new_recipe)
            db.session.commit()

        except Exception:
            db.session.rollback()
            image_path.unlink(missing_ok=True)
            raise

        return redirect(url_for("index"))

    categories = [
        "Горячее", "Холодное", "Супы", "Закуски",
        "Выпечка", "Десерты", "Напитки", "Соусы"
    ]

    # 👇 ВОТ ГЛАВНОЕ ИСПРАВЛЕНИЕ: Передаем categories в шаблон! 👇
    return render_template("add_recipe.html", categories=categories)


# АДМИН-ПАНЕЛЬ
@app.route('/admin')
@login_required
def admin_panel():
    # Проверяем, админ ли это
    if not current_user.is_admin:
        abort(403)  # Если не админ - доступ запрещен

    # Получаем всех пользователей
    users = db.session.scalars(db.select(User)).all()

    # Получаем рецепты, которые еще не одобрены
    pending_recipes = db.session.scalars(
        db.select(Recipe).where(Recipe.status == "На рассмотрении")
    ).all()

    return render_template('admin.html', users=users, recipes=pending_recipes)


# ОДОБРЕНИЕ РЕЦЕПТА
@app.route('/admin/approve_recipe/<int:recipe_id>', methods=['POST'])
@login_required
def approve_recipe(recipe_id):
    if not current_user.is_admin:
        abort(403)

    recipe = db.get_or_404(Recipe, recipe_id)
    recipe.status = "Опубликован"  # Меняем статус
    db.session.commit()
    flash("Рецепт одобрен и опубликован!", "success")
    return redirect(url_for('admin_panel'))
