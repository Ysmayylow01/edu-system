from flask import Flask
from extensions import db, login_manager
import os, json

def create_app():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'edu-secret-key-2024')
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///edusystem.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['OPENROUTER_API_KEY'] = os.environ.get('OPENROUTER_API_KEY', '')

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'

    # Custom Jinja2 filters
    app.jinja_env.filters['fromjson'] = json.loads

    from routes.auth import auth_bp
    from routes.superadmin import superadmin_bp
    from routes.teacher import teacher_bp
    from routes.student import student_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(superadmin_bp, url_prefix='/superadmin')
    app.register_blueprint(teacher_bp, url_prefix='/teacher')
    app.register_blueprint(student_bp, url_prefix='/quiz')

    with app.app_context():
        db.create_all()
        from models.user import User
        if not User.query.filter_by(role='superadmin').first():
            from werkzeug.security import generate_password_hash
            admin = User(
                username='admin',
                email='admin@edu.tm',
                password=generate_password_hash('admin123'),
                role='superadmin',
                full_name='Super Admin'
            )
            db.session.add(admin)
            db.session.commit()
            print("Default admin: admin / admin123")

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True, port=5020)
