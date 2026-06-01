from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from functools import wraps
from extensions import db
from models.user import User, Quiz, QuizResult, Topic, Question, QuizLink
from sqlalchemy import func

superadmin_bp = Blueprint('superadmin', __name__)

def superadmin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'superadmin':
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated


@superadmin_bp.route('/dashboard')
@login_required
@superadmin_required
def dashboard():
    search = request.args.get('q', '').strip()
    status_filter = request.args.get('status', '')

    t_q = User.query.filter_by(role='teacher')
    if search:
        t_q = t_q.filter(
            (User.full_name.ilike(f'%{search}%')) |
            (User.username.ilike(f'%{search}%')) |
            (User.email.ilike(f'%{search}%'))
        )
    if status_filter == 'active':
        t_q = t_q.filter_by(is_active=True)
    elif status_filter == 'inactive':
        t_q = t_q.filter_by(is_active=False)

    teachers = t_q.all()

    # ── Global stats ──────────────────────────────────────────────────────────
    total_teachers      = User.query.filter_by(role='teacher').count()
    active_teachers     = User.query.filter_by(role='teacher', is_active=True).count()
    total_quizzes       = Quiz.query.count()
    active_quizzes      = Quiz.query.filter_by(is_active=True).count()
    total_topics        = Topic.query.count()
    total_questions     = Question.query.count()
    mcq_questions       = Question.query.filter_by(question_type='mcq').count()
    open_questions      = Question.query.filter_by(question_type='open').count()
    total_results       = QuizResult.query.count()
    ungraded_results    = QuizResult.query.filter_by(is_graded=False).count()
    total_links         = QuizLink.query.count()

    scores = db.session.query(func.avg(QuizResult.percentage)).scalar()
    avg_score = round(scores, 1) if scores else 0

    pass_count = QuizResult.query.filter(QuizResult.percentage >= 60).count()
    pass_rate = round(pass_count / total_results * 100, 1) if total_results else 0

    # ── Per-teacher stats ─────────────────────────────────────────────────────
    teacher_stats = []
    for t in teachers:
        quiz_ids = [q.id for q in Quiz.query.filter_by(teacher_id=t.id).all()]
        t_results = QuizResult.query.filter(QuizResult.quiz_id.in_(quiz_ids)).count() if quiz_ids else 0
        t_ungraded = QuizResult.query.filter(
            QuizResult.quiz_id.in_(quiz_ids),
            QuizResult.is_graded == False
        ).count() if quiz_ids else 0
        t_avg = db.session.query(func.avg(QuizResult.percentage)).filter(
            QuizResult.quiz_id.in_(quiz_ids)
        ).scalar() if quiz_ids else None

        teacher_stats.append({
            'teacher': t,
            'quiz_count': len(quiz_ids),
            'topic_count': Topic.query.filter_by(teacher_id=t.id).count(),
            'result_count': t_results,
            'ungraded': t_ungraded,
            'avg_score': round(t_avg, 1) if t_avg else None,
        })

    # Sort by result_count desc
    teacher_stats.sort(key=lambda x: x['result_count'], reverse=True)

    # ── Recent results (last 20) ──────────────────────────────────────────────
    recent_results = QuizResult.query.order_by(QuizResult.submitted_at.desc()).limit(15).all()

    stats = {
        'teachers': total_teachers,
        'active_teachers': active_teachers,
        'quizzes': total_quizzes,
        'active_quizzes': active_quizzes,
        'topics': total_topics,
        'questions': total_questions,
        'mcq_questions': mcq_questions,
        'open_questions': open_questions,
        'results': total_results,
        'ungraded': ungraded_results,
        'avg_score': avg_score,
        'pass_rate': pass_rate,
        'links': total_links,
    }

    return render_template('superadmin/dashboard.html',
        teachers=teachers,
        teacher_stats=teacher_stats,
        stats=stats,
        recent_results=recent_results,
        search=search,
        status_filter=status_filter)


@superadmin_bp.route('/teachers/create', methods=['GET', 'POST'])
@login_required
@superadmin_required
def create_teacher():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        full_name = request.form.get('full_name', '').strip()
        password = request.form.get('password', '')

        if User.query.filter_by(username=username).first():
            flash('Bu ulanyjy ady eýýäm bar!', 'error')
            return render_template('superadmin/create_teacher.html')
        if User.query.filter_by(email=email).first():
            flash('Bu email eýýäm bar!', 'error')
            return render_template('superadmin/create_teacher.html')

        teacher = User(
            username=username, email=email, full_name=full_name,
            password=generate_password_hash(password), role='teacher'
        )
        db.session.add(teacher)
        db.session.commit()
        flash(f'Mugallym "{full_name}" üstünlikli döredildi!', 'success')
        return redirect(url_for('superadmin.dashboard'))

    return render_template('superadmin/create_teacher.html')


@superadmin_bp.route('/teachers/<int:teacher_id>/delete', methods=['POST'])
@login_required
@superadmin_required
def delete_teacher(teacher_id):
    teacher = User.query.get_or_404(teacher_id)
    if teacher.role == 'superadmin':
        flash('SuperAdmin pozup bolmaýar!', 'error')
        return redirect(url_for('superadmin.dashboard'))
    db.session.delete(teacher)
    db.session.commit()
    flash('Mugallym pozuldy.', 'success')
    return redirect(url_for('superadmin.dashboard'))


@superadmin_bp.route('/teachers/<int:teacher_id>/toggle', methods=['POST'])
@login_required
@superadmin_required
def toggle_teacher(teacher_id):
    teacher = User.query.get_or_404(teacher_id)
    teacher.is_active = not teacher.is_active
    db.session.commit()
    status = 'işjeňleşdirildi' if teacher.is_active else 'petiklendi'
    flash(f'Mugallym {status}.', 'success')
    return redirect(url_for('superadmin.dashboard'))


@superadmin_bp.route('/quizzes')
@login_required
@superadmin_required
def all_quizzes():
    search = request.args.get('q', '').strip()
    teacher_filter = request.args.get('teacher_id', '')
    status_filter = request.args.get('status', '')

    quiz_q = Quiz.query
    if search:
        quiz_q = quiz_q.filter(Quiz.title.ilike(f'%{search}%'))
    if teacher_filter:
        quiz_q = quiz_q.filter_by(teacher_id=int(teacher_filter))
    if status_filter == 'active':
        quiz_q = quiz_q.filter_by(is_active=True)
    elif status_filter == 'inactive':
        quiz_q = quiz_q.filter_by(is_active=False)

    quizzes = quiz_q.order_by(Quiz.created_at.desc()).all()
    teachers = User.query.filter_by(role='teacher').all()
    return render_template('superadmin/quizzes.html',
        quizzes=quizzes, teachers=teachers,
        search=search, teacher_filter=teacher_filter, status_filter=status_filter)


@superadmin_bp.route('/results')
@login_required
@superadmin_required
def all_results():
    search = request.args.get('q', '').strip()
    sort = request.args.get('sort', 'date')

    res_q = QuizResult.query
    if search:
        res_q = res_q.filter(
            (QuizResult.student_name.ilike(f'%{search}%')) |
            (QuizResult.student_id_num.ilike(f'%{search}%'))
        )
    if sort == 'score_desc':
        res_q = res_q.order_by(QuizResult.percentage.desc())
    elif sort == 'score_asc':
        res_q = res_q.order_by(QuizResult.percentage.asc())
    else:
        res_q = res_q.order_by(QuizResult.submitted_at.desc())

    results = res_q.limit(200).all()
    return render_template('superadmin/results.html',
        results=results, search=search, sort=sort)
